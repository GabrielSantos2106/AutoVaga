"""Controlador thread-safe do agendador e dos ciclos do AutoVaga para a interface web.

Permite iniciar, pausar, recarregar configurações em tempo real e disparar ciclos
manuais sem concorrência simultânea na caixa de entrada e sem derrubar a interface
caso o projeto tenha acabado de ser clonado sem credenciais ou currículo PDF.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from config.settings import AppSettings
from main import CurriculumBotOrchestrator
from src.database import DatabaseManager, EnvioStatus
from src.imap_smtp import ImapGmailReader
from src.job_extractor import extract_jobs_from_rfc2822

logger = logging.getLogger("autovaga.web.controller")


class CycleAlreadyRunningError(RuntimeError):
    """Lançada quando já existe um ciclo de verificação em execução."""


def get_resume_metadata(resume_path: Path) -> dict[str, Any]:
    """Retorna metadados seguros sobre o arquivo de currículo em PDF."""
    if not resume_path.exists() or not resume_path.is_file():
        return {
            "exists": False,
            "valid_pdf": False,
            "filename": resume_path.name,
            "size_kb": 0.0,
            "updated_at": None,
            "path": str(resume_path),
        }

    try:
        stat = resume_path.stat()
        with resume_path.open("rb") as fh:
            header = fh.read(5)
        is_valid = resume_path.suffix.lower() == ".pdf" and stat.st_size > 0 and header == b"%PDF-"
        updated_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds")
        return {
            "exists": True,
            "valid_pdf": is_valid,
            "filename": resume_path.name,
            "size_kb": round(stat.st_size / 1024, 1),
            "updated_at": updated_iso,
            "path": str(resume_path),
        }
    except OSError:
        return {
            "exists": False,
            "valid_pdf": False,
            "filename": resume_path.name,
            "size_kb": 0.0,
            "updated_at": None,
            "path": str(resume_path),
        }


def check_readiness(settings: AppSettings) -> dict[str, Any]:
    """Avalia se o ambiente possui e-mail, autenticação e currículo PDF prontos."""
    has_email = bool(settings.gmail_email or settings.own_email)
    has_auth = bool(settings.use_app_password or settings.token_path.exists())
    resume_info = get_resume_metadata(settings.resume_pdf_path)
    has_resume = bool(resume_info["exists"] and resume_info["valid_pdf"])

    missing: list[str] = []
    if not has_email:
        missing.append("E-mail do Gmail")
    if not has_auth:
        missing.append("Senha de App do Gmail (Cofre do SO)")
    if not has_resume:
        missing.append(f"Currículo em PDF válido ({settings.resume_pdf_path.name})")

    return {
        "is_ready": has_email and has_auth and has_resume,
        "has_email": has_email,
        "has_auth": has_auth,
        "has_resume": has_resume,
        "auth_mode": "app_password_imap_smtp" if settings.use_app_password else "oauth2_gmail_api",
        "missing_items": missing,
        "resume_info": resume_info,
    }


class BotDaemonController:
    """Gerencia o ciclo de vida do bot em segundo plano dentro do servidor FastAPI."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        auto_start: bool = True,
    ) -> None:
        self._state_lock = threading.Lock()
        self._cycle_lock = threading.Lock()
        self._shutdown_event = threading.Event()
        self._scheduler_stop_event = threading.Event()
        self._scheduler_thread: threading.Thread | None = None

        self.settings: AppSettings = settings or AppSettings.from_env(override=True)
        self.auto_start = auto_start

        self._scheduler_running: bool = False
        self._cycle_in_progress: bool = False
        self._last_cycle_at: str | None = None
        self._next_cycle_at: str | None = None
        self._last_cycle_result: dict[str, int] | None = None
        self._last_error: str | None = None
        self._next_run_monotonic: float = 0.0

        db = DatabaseManager(db_path=self.settings.database_path)
        db.init_db()

    def startup(self) -> None:
        """Inicializa o agendador automaticamente se o ambiente já estiver configurado."""
        readiness = check_readiness(self.settings)
        if not self.auto_start:
            logger.info("Auto-start desativado; painel web pronto em modo manual.")
            return

        if readiness["is_ready"]:
            try:
                self.start_scheduler(run_initial_cycle=True)
            except Exception as exc:
                logger.warning("Não foi possível auto-iniciar agendador: %s", exc)
        else:
            logger.info(
                "AutoVaga aberto em modo Onboarding (faltando: %s).",
                ", ".join(readiness["missing_items"]),
            )

    def reload_settings(self) -> AppSettings:
        """Recarrega as configurações do `.env` e do cofre `keyring` em tempo real."""
        new_settings = AppSettings.from_env(override=True)
        db = DatabaseManager(db_path=new_settings.database_path)
        db.init_db()
        with self._state_lock:
            self.settings = new_settings
            if self._scheduler_running:
                interval_sec = max(60, new_settings.check_interval_minutes * 60)
                now_mono = time.monotonic()
                if self._next_run_monotonic - now_mono > interval_sec:
                    self._next_run_monotonic = now_mono + interval_sec
                    self._next_cycle_at = (
                        datetime.now().astimezone() + timedelta(seconds=interval_sec)
                    ).isoformat(timespec="seconds")
        logger.info(
            "Configurações recarregadas (conta='%s', intervalo=%d min).",
            new_settings.gmail_email or new_settings.own_email,
            new_settings.check_interval_minutes,
        )
        return new_settings

    def start_scheduler(self, run_initial_cycle: bool = False) -> dict[str, Any]:
        """Inicia ou retoma o agendador periódico em background."""
        settings = self.reload_settings()
        readiness = check_readiness(settings)
        if not readiness["is_ready"]:
            missing_str = ", ".join(readiness["missing_items"])
            raise RuntimeError(
                f"Configuração incompleta para iniciar o bot. Configure primeiro: {missing_str}."
            )

        with self._state_lock:
            if self._scheduler_running and self._scheduler_thread and self._scheduler_thread.is_alive():
                return self.get_state()

            self._scheduler_stop_event.clear()
            self._scheduler_running = True
            self._last_error = None
            interval_sec = max(60, settings.check_interval_minutes * 60)

            if run_initial_cycle:
                # Pequeno atraso de 1s para não atrasar o retorno do startup HTTP
                self._next_run_monotonic = time.monotonic() + 1.0
                self._next_cycle_at = (
                    datetime.now().astimezone() + timedelta(seconds=1)
                ).isoformat(timespec="seconds")
            else:
                self._next_run_monotonic = time.monotonic() + interval_sec
                self._next_cycle_at = (
                    datetime.now().astimezone() + timedelta(seconds=interval_sec)
                ).isoformat(timespec="seconds")

            self._scheduler_thread = threading.Thread(
                target=self._scheduler_loop,
                name="AutoVagaScheduler",
                daemon=True,
            )
            self._scheduler_thread.start()

        logger.info(
            "Agendador AutoVaga iniciado (intervalo=%d min).",
            settings.check_interval_minutes,
        )
        return self.get_state()

    def pause_scheduler(self) -> dict[str, Any]:
        """Pausa o agendador periódico mantendo o servidor web ativo."""
        self._scheduler_stop_event.set()
        thread_to_join: threading.Thread | None = None
        with self._state_lock:
            self._scheduler_running = False
            self._next_cycle_at = None
            thread_to_join = self._scheduler_thread
            self._scheduler_thread = None

        if thread_to_join is not None and thread_to_join.is_alive() and thread_to_join is not threading.current_thread():
            thread_to_join.join(timeout=2.0)

        logger.info("Agendador AutoVaga pausado pelo usuário.")
        return self.get_state()

    def run_cycle_now(self, dry_run: bool = False) -> dict[str, Any]:
        """Dispara um ciclo de verificação imediato protegido por lock exclusivo."""
        settings = self.reload_settings()
        readiness = check_readiness(settings)
        if not readiness["has_email"] or not readiness["has_auth"]:
            raise RuntimeError("Configure o e-mail e a Senha de App do Gmail antes de executar um ciclo.")
        if not dry_run and not readiness["has_resume"]:
            raise RuntimeError("Envie seu currículo em PDF na aba Configurações antes de rodar fora do modo simulação.")

        acquired = self._cycle_lock.acquire(blocking=False)
        if not acquired:
            raise CycleAlreadyRunningError("Já existe um ciclo de verificação em andamento.")

        with self._state_lock:
            self._cycle_in_progress = True
            self._last_error = None

        try:
            orchestrator = CurriculumBotOrchestrator(
                settings=settings,
                dry_run=dry_run,
                stop_event=self._shutdown_event,
            )
            orchestrator.db.init_db()
            summary = orchestrator.run_cycle()

            # Se novos alertas foram sinalizados, já extrai seus links diretos via BODY.PEEK[]
            if not dry_run and summary.get("sinalizados", 0) > 0 and settings.use_app_password:
                self._auto_extract_recent_flagged(
                    settings=settings,
                    db=orchestrator.db,
                    limit=min(5, int(summary["sinalizados"])),
                )

            now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
            with self._state_lock:
                self._last_cycle_at = now_iso
                self._last_cycle_result = summary
                if self._scheduler_running:
                    interval_sec = max(60, self.settings.check_interval_minutes * 60)
                    self._next_run_monotonic = time.monotonic() + interval_sec
                    self._next_cycle_at = (
                        datetime.now().astimezone() + timedelta(seconds=interval_sec)
                    ).isoformat(timespec="seconds")
            return {
                "dry_run": dry_run,
                "executed_at": now_iso,
                "summary": summary,
            }
        except Exception as exc:
            logger.exception("Falha ao executar ciclo do AutoVaga: %s", exc)
            with self._state_lock:
                self._last_error = str(exc)
            raise
        finally:
            with self._state_lock:
                self._cycle_in_progress = False
            self._cycle_lock.release()

    def _scheduler_loop(self) -> None:
        """Loop interno do agendador periódico."""
        while not self._scheduler_stop_event.is_set() and not self._shutdown_event.is_set():
            now_mono = time.monotonic()
            with self._state_lock:
                due = self._scheduler_running and now_mono >= self._next_run_monotonic

            if due:
                try:
                    self.run_cycle_now(dry_run=False)
                except CycleAlreadyRunningError:
                    logger.debug("Ciclo agendado pulado pois já há um ciclo em execução.")
                except Exception as exc:
                    logger.error("Erro no ciclo agendado: %s", exc)
                    with self._state_lock:
                        interval_sec = max(60, self.settings.check_interval_minutes * 60)
                        self._next_run_monotonic = time.monotonic() + interval_sec
                        self._next_cycle_at = (
                            datetime.now().astimezone() + timedelta(seconds=interval_sec)
                        ).isoformat(timespec="seconds")

            self._scheduler_stop_event.wait(timeout=1.0)

    @staticmethod
    def _auto_extract_recent_flagged(
        settings: AppSettings,
        db: DatabaseManager,
        limit: int = 5,
    ) -> None:
        """Extrai automaticamente links diretos dos alertas recém-sinalizados sem marcar como lidos."""
        recent_flagged = db.list_recent(status=EnvioStatus.SINALIZADO, limit=limit)
        if not recent_flagged:
            return
        reader = ImapGmailReader(
            email_address=settings.gmail_email,
            app_password=settings.gmail_app_password,
            max_results=settings.max_results,
        )
        total_saved = 0
        try:
            for item in recent_flagged:
                try:
                    raw = reader.fetch_raw_by_gmail_id(item.message_id)
                    parsed = extract_jobs_from_rfc2822(
                        item.message_id,
                        raw,
                        keywords_interest=settings.keywords_interest,
                        only_relevant=True,
                    )
                    direct = [j.to_dict() for j in parsed.jobs if j.is_direct_job]
                    total_saved += db.save_extracted_jobs(
                        message_id=item.message_id,
                        jobs=direct,
                        remetente=parsed.sender,
                        assunto_email=parsed.subject,
                    )
                except Exception as exc:
                    logger.debug("Falha ao auto-extrair vaga de '%s': %s", item.message_id, exc)
        finally:
            reader.close()
        if total_saved > 0:
            logger.info("Auto-extração pós-ciclo salvou %d nova(s) vaga(s) direta(s).", total_saved)

    def shutdown(self) -> None:
        """Encerra graciosamente threads em segundo plano ao fechar o servidor."""
        self._shutdown_event.set()
        self.pause_scheduler()

    def get_state(self) -> dict[str, Any]:
        """Retorna snapshot serializável do estado atual do motor."""
        with self._state_lock:
            settings = self.settings
            return {
                "scheduler_running": self._scheduler_running,
                "cycle_in_progress": self._cycle_in_progress,
                "last_cycle_at": self._last_cycle_at,
                "next_cycle_at": self._next_cycle_at,
                "last_cycle_result": self._last_cycle_result,
                "last_error": self._last_error,
                "interval_minutes": settings.check_interval_minutes,
                "gmail_email": settings.gmail_email or settings.own_email,
                "flag_label": settings.flag_label,
                "readiness": check_readiness(settings),
            }
