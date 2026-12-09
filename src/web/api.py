"""API REST FastAPI e servidor de arquivos estáticos do AutoVaga Dashboard.

Expõe endpoints seguros para monitoramento em tempo real, controle do agendador,
extração e triagem de vagas, envio direto de currículo, logs e configuração
multi-usuário (com Senha de App armazenada exclusivamente no cofre `keyring`).
"""

from __future__ import annotations

import hashlib
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config.settings import (
    AppSettings,
    save_env_updates,
    store_password_in_keyring,
)
from main import setup_logging
from src.auth import AuthError, AuthNetworkError
from src.database import DatabaseError, DatabaseManager, EnvioStatus, VagaExtraidaStatus
from src.imap_smtp import (
    ImapGmailReader,
    SmtpGmailSender,
    normalize_app_password,
    verify_app_password_credentials,
)
from src.job_extractor import extract_jobs_from_rfc2822
from src.sender import AttachmentError, SenderError
from src.web.bot_controller import (
    BotDaemonController,
    CycleAlreadyRunningError,
    get_resume_metadata,
)

logger = logging.getLogger("autovaga.web.api")

STATIC_DIR: Path = Path(__file__).resolve().parent / "static"
MAX_UPLOAD_PDF_BYTES = 15 * 1024 * 1024  # 15 MB
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_SECRET_SCRUB_RE = re.compile(r"(GMAIL_APP_PASSWORD\s*=\s*)(\S+)", flags=re.IGNORECASE)


# ---------------------------------------------------------------------------
# Modelos Pydantic de Entrada
# ---------------------------------------------------------------------------


class RunCyclePayload(BaseModel):
    dry_run: bool = False


class UpdateEmailStatusPayload(BaseModel):
    status: str = Field(..., min_length=3, max_length=20)


class UpdateJobStatusPayload(BaseModel):
    status: str = Field(..., min_length=3, max_length=20)


class ExtractBatchPayload(BaseModel):
    limit: int = Field(default=5, ge=1, le=15)


class DirectApplyPayload(BaseModel):
    destinatario: str = Field(..., min_length=5, max_length=200)
    assunto: str = Field(..., min_length=3, max_length=200)
    mensagem: str | None = Field(default=None, max_length=5000)


class SettingsUpdatePayload(BaseModel):
    gmail_email: str | None = Field(default=None, max_length=200)
    gmail_app_password: str | None = Field(default=None, max_length=64)
    verify_password_on_save: bool = True
    sender_name: str | None = Field(default=None, max_length=120)
    check_interval_minutes: int | None = Field(default=None, ge=1, le=1440)
    max_results: int | None = Field(default=None, ge=1, le=100)
    flag_label: str | None = Field(default=None, max_length=100)
    keywords_interest: str | None = Field(default=None, max_length=4000)
    keywords_negative: str | None = Field(default=None, max_length=4000)
    reply_subject_prefix: str | None = Field(default=None, max_length=40)
    reply_body_text: str | None = Field(default=None, max_length=5000)


class TestAuthPayload(BaseModel):
    gmail_email: str | None = Field(default=None, max_length=200)
    gmail_app_password: str | None = Field(default=None, max_length=64)


# ---------------------------------------------------------------------------
# Helpers Internos
# ---------------------------------------------------------------------------


_LOG_TAIL_MAX_BYTES = 65536  # Lê apenas os últimos 64 KB do arquivo de log (O(1))


def _read_tail_logs(log_path: Path, lines: int = 80, level: str | None = None) -> list[str]:
    """Lê com segurança apenas os últimos bytes do log (O(1), sem carregar arquivos grandes)."""
    if not log_path.exists() or not log_path.is_file():
        return []
    try:
        size = log_path.stat().st_size
        with log_path.open("rb") as fh:
            if size > _LOG_TAIL_MAX_BYTES:
                fh.seek(size - _LOG_TAIL_MAX_BYTES)
                chunk = fh.read()
                # Descarta eventual primeira linha parcial após o seek
                nl = chunk.find(b"\n")
                if nl != -1:
                    chunk = chunk[nl + 1 :]
            else:
                chunk = fh.read()
        raw_lines = chunk.decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []

    filtered = raw_lines
    if level and level.strip().upper() in {"INFO", "WARNING", "ERROR", "DEBUG", "CRITICAL"}:
        token = f"| {level.strip().upper()}"
        filtered = [ln for ln in raw_lines if token in ln]

    safe_n = max(10, min(300, lines))
    tail = filtered[-safe_n:]
    return [_SECRET_SCRUB_RE.sub(r"\1[REDACTED]", ln) for ln in tail]


def _get_db(controller: BotDaemonController) -> DatabaseManager:
    db = DatabaseManager(db_path=controller.settings.database_path)
    db.init_db()
    return db


# ---------------------------------------------------------------------------
# Factory FastAPI
# ---------------------------------------------------------------------------


def create_app(auto_start_bot: bool = True) -> FastAPI:
    """Cria e configura a aplicação FastAPI completa do AutoVaga."""
    initial_settings = AppSettings.from_env(override=True)
    setup_logging(initial_settings)
    controller = BotDaemonController(settings=initial_settings, auto_start=auto_start_bot)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        controller.startup()
        try:
            yield
        finally:
            controller.shutdown()

    app = FastAPI(
        title="AutoVaga — Painel Operacional",
        description="Interface web local e API REST para triagem e envio automatizado de currículos.",
        version="2.0.0",
        lifespan=lifespan,
    )
    app.state.controller = controller
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # Middleware de Cabeçalhos de Segurança + Proteção Anti-CSRF
    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and request.method.upper() in _MUTATING_METHODS:
            client_hdr = request.headers.get("X-AutoVaga-Client", "").strip().lower()
            if client_hdr != "web":
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": "Requisição bloqueada pela proteção anti-CSRF (cabeçalho X-AutoVaga-Client ausente)."
                    },
                )

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_dashboard():
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="Interface web não encontrada.")
        return FileResponse(index_path)

    # -----------------------------------------------------------------------
    # Status & Controle do Motor
    # -----------------------------------------------------------------------

    @app.get("/api/status")
    async def api_status() -> dict[str, Any]:
        db = _get_db(controller)
        return {
            "bot": controller.get_state(),
            "emails_counts": db.count_by_status(),
            "jobs_counts": db.count_extracted_jobs_by_status(),
        }

    @app.post("/api/bot/start")
    async def api_bot_start() -> dict[str, Any]:
        try:
            state = controller.start_scheduler(run_initial_cycle=False)
            return {"ok": True, "bot": state}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/bot/pause")
    async def api_bot_pause() -> dict[str, Any]:
        state = controller.pause_scheduler()
        return {"ok": True, "bot": state}

    @app.post("/api/bot/run-now")
    async def api_bot_run_now(payload: RunCyclePayload) -> dict[str, Any]:
        try:
            result = await run_in_threadpool(controller.run_cycle_now, payload.dry_run)
            db = _get_db(controller)
            return {
                "ok": True,
                "result": result,
                "bot": controller.get_state(),
                "emails_counts": db.count_by_status(),
            }
        except CycleAlreadyRunningError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Erro ao executar ciclo: {exc}") from exc

    # -----------------------------------------------------------------------
    # Histórico de E-mails (`envios`) & Extração IMAP
    # -----------------------------------------------------------------------

    @app.get("/api/emails")
    async def api_list_emails(
        status: str = Query(default="RELEVANTES"),
        q: str = Query(default=""),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> dict[str, Any]:
        db = _get_db(controller)
        normalized = status.strip().upper()
        try:
            if normalized in {"RELEVANTES", "TODOS", "ALL"}:
                records = db.list_recent(status=None, limit=min(500, limit * 3))
                if normalized == "RELEVANTES":
                    records = [r for r in records if r.status != EnvioStatus.IGNORADO.value]
            else:
                records = db.list_recent(status=normalized, limit=min(500, limit * 2))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        term = q.strip().lower()
        if term:
            records = [
                r
                for r in records
                if term in r.remetente.lower() or term in (r.assunto or "").lower()
            ]

        sliced = records[:limit]
        extracted_map = db.count_extracted_by_message_ids([r.message_id for r in sliced])

        return {
            "total": len(sliced),
            "items": [
                {
                    "id": r.id,
                    "message_id": r.message_id,
                    "remetente": r.remetente,
                    "assunto": r.assunto or "(Sem assunto)",
                    "status": r.status,
                    "enviado_em": r.enviado_em,
                    "extracted_count": extracted_map.get(r.message_id, 0),
                }
                for r in sliced
            ],
        }

    @app.patch("/api/emails/{message_id}/status")
    async def api_update_email_status(
        message_id: str,
        payload: UpdateEmailStatusPayload,
    ) -> dict[str, Any]:
        db = _get_db(controller)
        try:
            updated = db.update_status(message_id, payload.status)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not updated:
            raise HTTPException(status_code=404, detail="Registro de e-mail não encontrado.")
        return {"ok": True, "message_id": message_id, "status": payload.status.strip().upper()}

    def _extract_ids_sync(target_ids: list[str]) -> dict[str, Any]:
        settings = controller.reload_settings()
        if not settings.use_app_password:
            raise RuntimeError("A extração via IMAP exige Senha de App configurada no cofre.")
        db = _get_db(controller)
        reader = ImapGmailReader(
            email_address=settings.gmail_email,
            app_password=settings.gmail_app_password,
            max_results=settings.max_results,
        )
        results: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        total_new_saved = 0
        try:
            for tid in target_ids:
                try:
                    raw_bytes = reader.fetch_raw_by_gmail_id(tid)
                    parsed = extract_jobs_from_rfc2822(
                        tid,
                        raw_bytes,
                        keywords_interest=settings.keywords_interest,
                        only_relevant=True,
                    )
                    parsed_dict = parsed.to_dict()
                    direct_jobs = [j for j in parsed_dict["jobs"] if j.get("is_direct_job")]
                    saved_now = db.save_extracted_jobs(
                        message_id=tid,
                        jobs=direct_jobs,
                        remetente=parsed.sender,
                        assunto_email=parsed.subject,
                    )
                    total_new_saved += saved_now
                    parsed_dict["jobs"] = direct_jobs
                    parsed_dict["jobs_count"] = len(direct_jobs)
                    parsed_dict["saved_new_count"] = saved_now
                    results.append(parsed_dict)
                except Exception as exc:
                    errors.append({"message_id": tid, "erro": str(exc)})
        finally:
            reader.close()

        return {
            "emails_processados": len(results),
            "novas_vagas_salvas": total_new_saved,
            "resultados": results,
            "erros": errors,
        }

    @app.post("/api/emails/{message_id}/extract")
    async def api_extract_single_email(message_id: str) -> dict[str, Any]:
        try:
            data = await run_in_threadpool(_extract_ids_sync, [message_id])
            return {"ok": True, **data}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Erro ao extrair vagas do e-mail: {exc}") from exc

    @app.post("/api/emails/extract-batch")
    async def api_extract_batch_emails(payload: ExtractBatchPayload) -> dict[str, Any]:
        db = _get_db(controller)
        pending = db.list_recent(status=EnvioStatus.SINALIZADO, limit=payload.limit)
        if not pending:
            return {
                "ok": True,
                "emails_processados": 0,
                "novas_vagas_salvas": 0,
                "resultados": [],
                "erros": [],
            }
        try:
            data = await run_in_threadpool(_extract_ids_sync, [r.message_id for r in pending])
            return {"ok": True, **data}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Erro na extração em lote: {exc}") from exc

    # -----------------------------------------------------------------------
    # Fila de Vagas Extraídas (`vagas_extraidas`)
    # -----------------------------------------------------------------------

    @app.get("/api/jobs")
    async def api_list_jobs(
        status: str = Query(default="PENDENTE"),
        plataforma: str = Query(default=""),
        q: str = Query(default=""),
        limit: int = Query(default=100, ge=1, le=300),
    ) -> dict[str, Any]:
        db = _get_db(controller)
        try:
            records = db.list_extracted_jobs(
                status_vaga=status,
                plataforma=plataforma or None,
                search=q or None,
                limit=limit,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "total": len(records),
            "counts": db.count_extracted_jobs_by_status(),
            "items": [
                {
                    "id": j.id,
                    "message_id": j.message_id,
                    "titulo": j.titulo,
                    "url": j.url,
                    "plataforma": j.plataforma,
                    "vaga_direta": j.vaga_direta,
                    "remetente": j.remetente,
                    "assunto_email": j.assunto_email,
                    "status_vaga": j.status_vaga,
                    "extraido_em": j.extraido_em,
                }
                for j in records
            ],
        }

    @app.patch("/api/jobs/{job_id}/status")
    async def api_update_job_status(job_id: int, payload: UpdateJobStatusPayload) -> dict[str, Any]:
        db = _get_db(controller)
        try:
            updated = db.update_extracted_job_status(job_id, payload.status)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not updated:
            raise HTTPException(status_code=404, detail="Vaga extraída não encontrada.")
        return {"ok": True, "job_id": job_id, "status": payload.status.strip().upper()}

    # -----------------------------------------------------------------------
    # Envio Direto de Currículo (SMTP)
    # -----------------------------------------------------------------------

    def _send_direct_sync(payload: DirectApplyPayload) -> dict[str, Any]:
        settings = controller.reload_settings()
        if not settings.use_app_password:
            raise RuntimeError("O envio direto via SMTP exige Senha de App configurada na aba Configurações.")

        destinatario = payload.destinatario.strip().lower()
        assunto = payload.assunto.strip()
        custom_body = payload.mensagem.strip() if payload.mensagem else None

        db = _get_db(controller)
        dedup_hash = hashlib.sha256(f"{destinatario}|{assunto.lower()}".encode("utf-8")).hexdigest()[:16]
        synthetic_msg_id = f"manual-{dedup_hash}"

        if db.is_message_processed(synthetic_msg_id):
            return {
                "enviado": False,
                "duplicado": True,
                "detail": (
                    f"Envio bloqueado por idempotência: já consta envio anterior para "
                    f"'{destinatario}' com o assunto '{assunto}'."
                ),
            }

        sender = SmtpGmailSender(
            email_address=settings.gmail_email,
            app_password=settings.gmail_app_password,
            resume_pdf_path=settings.resume_pdf_path,
            reply_body_text=settings.reply_body_text,
            sender_name=settings.sender_name,
            subject_prefix=settings.reply_subject_prefix,
        )
        result = sender.send_direct_application(
            recipient_email=destinatario,
            subject=assunto,
            custom_body=custom_body,
        )
        db.register_envio(
            message_id=synthetic_msg_id,
            thread_id=None,
            remetente=result.recipient,
            assunto=result.subject,
            status=EnvioStatus.ENVIADO,
        )
        return {
            "enviado": True,
            "duplicado": False,
            "destinatario": result.recipient,
            "assunto": result.subject,
            "curriculo_anexado": settings.resume_pdf_path.name,
            "message_id": synthetic_msg_id,
        }

    @app.post("/api/apply-direct")
    async def api_apply_direct(payload: DirectApplyPayload) -> dict[str, Any]:
        try:
            res = await run_in_threadpool(_send_direct_sync, payload)
            if res.get("duplicado"):
                raise HTTPException(status_code=409, detail=res["detail"])
            return {"ok": True, **res}
        except HTTPException:
            raise
        except (AttachmentError, SenderError, RuntimeError, ValueError, DatabaseError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -----------------------------------------------------------------------
    # Logs ao Vivo
    # -----------------------------------------------------------------------

    @app.get("/api/logs")
    async def api_logs(
        lines: int = Query(default=100, ge=10, le=300),
        level: str = Query(default=""),
    ) -> dict[str, Any]:
        settings = controller.settings
        entries = _read_tail_logs(settings.log_file_path, lines=lines, level=level or None)
        return {
            "file": settings.log_file_path.name,
            "count": len(entries),
            "lines": entries,
        }

    # -----------------------------------------------------------------------
    # Configurações, Credenciais (Keyring) e Upload de Currículo PDF
    # -----------------------------------------------------------------------

    @app.get("/api/settings")
    async def api_get_settings() -> dict[str, Any]:
        settings = controller.reload_settings()
        return {
            "gmail_email": settings.gmail_email or settings.own_email,
            "has_app_password": bool(settings.use_app_password),
            "sender_name": settings.sender_name,
            "check_interval_minutes": settings.check_interval_minutes,
            "max_results": settings.max_results,
            "flag_label": settings.flag_label,
            "keywords_interest": ", ".join(settings.keywords_interest),
            "keywords_negative": ", ".join(settings.keywords_negative),
            "reply_subject_prefix": settings.reply_subject_prefix,
            "reply_body_text": settings.reply_body_text,
            "resume": get_resume_metadata(settings.resume_pdf_path),
        }

    @app.put("/api/settings")
    async def api_update_settings(payload: SettingsUpdatePayload) -> dict[str, Any]:
        current = controller.reload_settings()
        env_updates: dict[str, str] = {}

        target_email = (
            payload.gmail_email.strip().lower()
            if payload.gmail_email is not None
            else (current.gmail_email or current.own_email)
        )

        if payload.gmail_email is not None:
            if target_email and "@" not in target_email:
                raise HTTPException(status_code=400, detail="Informe um endereço de e-mail Gmail válido.")
            env_updates["GMAIL_EMAIL"] = target_email
            env_updates["OWN_EMAIL"] = target_email

        if payload.sender_name is not None:
            env_updates["SENDER_NAME"] = payload.sender_name.strip()
        if payload.check_interval_minutes is not None:
            env_updates["CHECK_INTERVAL_MINUTES"] = str(payload.check_interval_minutes)
        if payload.max_results is not None:
            env_updates["GMAIL_MAX_RESULTS"] = str(payload.max_results)
        if payload.flag_label is not None and payload.flag_label.strip():
            env_updates["GMAIL_FLAG_LABEL"] = payload.flag_label.strip()
        if payload.keywords_interest is not None:
            env_updates["KEYWORDS_INTEREST"] = payload.keywords_interest.strip()
        if payload.keywords_negative is not None:
            env_updates["KEYWORDS_NEGATIVE"] = payload.keywords_negative.strip()
        if payload.reply_subject_prefix is not None and payload.reply_subject_prefix.strip():
            env_updates["REPLY_SUBJECT_PREFIX"] = payload.reply_subject_prefix.strip()
        if payload.reply_body_text is not None:
            env_updates["REPLY_BODY_TEXT"] = payload.reply_body_text

        password_saved = False
        if payload.gmail_app_password is not None and payload.gmail_app_password.strip():
            clean_pwd = normalize_app_password(payload.gmail_app_password)
            if not target_email or "@" not in target_email:
                raise HTTPException(
                    status_code=400,
                    detail="Informe o e-mail do Gmail junto com a Senha de App.",
                )
            if len(clean_pwd) < 16:
                raise HTTPException(
                    status_code=400,
                    detail="A Senha de App do Google deve conter 16 caracteres (sem espaços).",
                )
            if payload.verify_password_on_save:
                try:
                    await run_in_threadpool(verify_app_password_credentials, target_email, clean_pwd)
                except (AuthError, AuthNetworkError) as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            try:
                store_password_in_keyring(target_email, clean_pwd)
                password_saved = True
            except Exception as exc:
                raise HTTPException(
                    status_code=500,
                    detail=f"Não foi possível gravar a senha no cofre do sistema: {exc}",
                ) from exc

        if env_updates:
            save_env_updates(env_updates)

        controller.reload_settings()
        return {
            "ok": True,
            "password_saved_in_keyring": password_saved,
            "bot": controller.get_state(),
        }

    @app.post("/api/settings/test-auth")
    async def api_test_auth(payload: TestAuthPayload) -> dict[str, Any]:
        settings = controller.reload_settings()
        email_to_test = (
            payload.gmail_email.strip().lower()
            if payload.gmail_email and payload.gmail_email.strip()
            else (settings.gmail_email or settings.own_email)
        )
        pwd_to_test = (
            normalize_app_password(payload.gmail_app_password)
            if payload.gmail_app_password and payload.gmail_app_password.strip()
            else settings.gmail_app_password
        )
        if not email_to_test or not pwd_to_test:
            raise HTTPException(
                status_code=400,
                detail="Informe e-mail e Senha de App (ou salve-os antes) para testar a conexão IMAP.",
            )
        try:
            await run_in_threadpool(verify_app_password_credentials, email_to_test, pwd_to_test)
            return {"ok": True, "message": f"Conexão IMAP validada com sucesso para '{email_to_test}'!"}
        except (AuthError, AuthNetworkError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/settings/resume")
    async def api_upload_resume(file: UploadFile = File(...)) -> dict[str, Any]:
        filename = (file.filename or "").strip()
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Envie um arquivo com extensão '.pdf'.")

        chunks: list[bytes] = []
        total_size = 0
        while True:
            chunk = await file.read(256 * 1024)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_UPLOAD_PDF_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail="Arquivo PDF excede o limite máximo de 15 MB.",
                )
            chunks.append(chunk)

        pdf_bytes = b"".join(chunks)
        if not pdf_bytes:
            raise HTTPException(status_code=400, detail="O arquivo PDF enviado está vazio.")
        if not pdf_bytes.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail="Arquivo inválido: assinatura binária '%PDF-' não encontrada.",
            )

        settings = controller.reload_settings()
        target_path = settings.resume_pdf_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target_path.with_suffix(".pdf.tmp")
        try:
            tmp_path.write_bytes(pdf_bytes)
            tmp_path.replace(target_path)
        except OSError as exc:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"Falha ao salvar currículo PDF: {exc}") from exc

        controller.reload_settings()
        logger.info("Currículo PDF atualizado via interface web (%d bytes).", len(pdf_bytes))
        return {
            "ok": True,
            "resume": get_resume_metadata(target_path),
            "bot": controller.get_state(),
        }

    return app
