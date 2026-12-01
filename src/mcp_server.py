"""Servidor MCP (Model Context Protocol) via Stdio para o AutoVaga.

Implementação leve em Python puro (JSON-RPC 2.0 sobre `stdin`/`stdout`, zero
dependências extras) que expõe ferramentas diretas ao Antigravity para:
- Consultar estatísticas e logs em tempo real;
- Listar vagas sinalizadas (LinkedIn, Indeed, Glassdoor, Gupy...);
- Extrair os links diretos das vagas de dentro dos alertas HTML via IMAP;
- Disparar ciclos imediatos de checagem;
- Enviar candidaturas diretas com o `curriculo.pdf` anexado via SMTP;
- Atualizar o status de vagas para `APLICADO` ou `DESCARTADO`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _configure_mcp_logging() -> None:
    """Direciona logs exclusivamente para arquivo (nunca `stdout`, reservado ao JSON-RPC)."""
    log_path = PROJECT_ROOT / "logs" / "mcp_server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    handler = RotatingFileHandler(
        filename=log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(handler)


_configure_mcp_logging()

from config.settings import AppSettings  # noqa: E402
from main import CurriculumBotOrchestrator  # noqa: E402
from src.database import DatabaseManager, EnvioStatus  # noqa: E402
from src.imap_smtp import ImapGmailReader, SmtpGmailSender  # noqa: E402
from src.job_extractor import extract_jobs_from_rfc2822  # noqa: E402

logger = logging.getLogger("autovaga_mcp")

SERVER_NAME = "autovaga"
SERVER_VERSION = "1.0.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "autovaga_resumo",
        "description": (
            "Retorna o painel geral em tempo real do AutoVaga: contagens no SQLite por status "
            "(ENVIADO, SINALIZADO, APLICADO, DESCARTADO, IGNORADO, ERRO), configurações ativas "
            "e as últimas linhas do log de execução."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ultimas_linhas_log": {
                    "type": "integer",
                    "description": "Quantidade de linhas finais do arquivo automacao.log (padrão: 15).",
                    "default": 15,
                }
            },
        },
    },
    {
        "name": "autovaga_listar_vagas",
        "description": (
            "Lista e-mails registrados no histórico SQLite do AutoVaga. Por padrão lista as "
            "oportunidades pendentes com status SINALIZADO (alertas de LinkedIn, Indeed, Glassdoor, etc.)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Status para filtrar: SINALIZADO, ENVIADO, APLICADO, DESCARTADO, ERRO, IGNORADO ou RELEVANTES (todos exceto IGNORADO).",
                    "default": "SINALIZADO",
                },
                "plataforma": {
                    "type": "string",
                    "description": "Filtro opcional por texto no remetente/assunto (ex: 'linkedin', 'indeed', 'glassdoor').",
                },
                "limite": {
                    "type": "integer",
                    "description": "Quantidade máxima de itens retornados (padrão: 20).",
                    "default": 20,
                },
            },
        },
    },
    {
        "name": "autovaga_extrair_vagas_email",
        "description": (
            "Abre via IMAP (sem marcar como lido) um e-mail sinalizado específico — ou vários em lote — "
            "e extrai os títulos e links diretos de cada vaga contida no HTML (ex: links /jobs/view/ do LinkedIn)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "message_id": {
                    "type": "string",
                    "description": "ID da mensagem (obtido em autovaga_listar_vagas). Omita se usar extrair_todos_sinalizados=true.",
                },
                "extrair_todos_sinalizados": {
                    "type": "boolean",
                    "description": "Se true, extrai em lote os links das últimas mensagens com status SINALIZADO.",
                    "default": False,
                },
                "limite": {
                    "type": "integer",
                    "description": "Limite de e-mails ao extrair em lote (padrão: 5, máx: 15).",
                    "default": 5,
                },
            },
        },
    },
    {
        "name": "autovaga_rodar_ciclo",
        "description": (
            "Executa imediatamente um ciclo de verificação de novas mensagens não lidas no Gmail, "
            "sem precisar aguardar o intervalo de 15 minutos do agendador."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "dry_run": {
                    "type": "boolean",
                    "description": "Se true, apenas simula sem enviar e-mails nem gravar no banco.",
                    "default": False,
                }
            },
        },
    },
    {
        "name": "autovaga_enviar_curriculo",
        "description": (
            "Envia diretamente o currículo em PDF (assets/curriculo.pdf) via Gmail SMTP para o e-mail "
            "de um recrutador ou empresa e registra o envio no SQLite para evitar duplicidade."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "destinatario": {
                    "type": "string",
                    "description": "Endereço de e-mail do recrutador ou RH (ex: rh@empresa.com.br).",
                },
                "assunto": {
                    "type": "string",
                    "description": "Assunto do e-mail (ex: 'Candidatura — Suporte de TI / Cloud — Gabriel Gonçalves').",
                },
                "mensagem": {
                    "type": "string",
                    "description": "Corpo personalizado opcional. Se omitido, utiliza o texto padrão configurado no .env.",
                },
            },
            "required": ["destinatario", "assunto"],
        },
    },
    {
        "name": "autovaga_atualizar_status",
        "description": (
            "Atualiza o status de uma mensagem/vaga no SQLite (por exemplo, marcando como APLICADO "
            "após se candidatar ou DESCARTADO quando a vaga não for compatível)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "message_id": {
                    "type": "string",
                    "description": "O message_id do registro no histórico.",
                },
                "novo_status": {
                    "type": "string",
                    "enum": ["APLICADO", "DESCARTADO", "SINALIZADO", "IGNORADO"],
                    "description": "Novo status a atribuir ao registro.",
                },
            },
            "required": ["message_id", "novo_status"],
        },
    },
]


def _tail_log(log_path: Path, lines_count: int) -> list[str]:
    """Lê as últimas N linhas do arquivo de log de forma segura."""
    if not log_path.exists():
        return []
    try:
        all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return all_lines[-max(1, min(100, lines_count)) :]
    except OSError:
        return []


def _execute_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Despacha e executa a ferramenta MCP solicitada."""
    settings = AppSettings.from_env()
    db = DatabaseManager(db_path=settings.database_path)
    db.init_db()

    if name == "autovaga_resumo":
        n_lines = int(arguments.get("ultimas_linhas_log", 15) or 15)
        counts = db.count_by_status()
        return {
            "conta_gmail": settings.gmail_email or settings.own_email,
            "modo_autenticacao": "app_password_imap_smtp" if settings.use_app_password else "oauth2_gmail_api",
            "curriculo_pdf": str(settings.resume_pdf_path),
            "curriculo_pdf_existe": settings.resume_pdf_path.exists(),
            "label_vagas": settings.flag_label,
            "intervalo_minutos": settings.check_interval_minutes,
            "contagem_historico": counts,
            "ultimos_logs": _tail_log(settings.log_file_path, n_lines),
        }

    if name == "autovaga_listar_vagas":
        raw_status = str(arguments.get("status", "SINALIZADO") or "SINALIZADO").strip().upper()
        plataforma_filter = str(arguments.get("plataforma", "") or "").strip().lower()
        limite = max(1, min(200, int(arguments.get("limite", 20) or 20)))

        if raw_status in {"RELEVANTES", "TODOS", "ALL"}:
            records = db.list_recent(status=None, limit=limite * 3)
            if raw_status == "RELEVANTES":
                records = [r for r in records if r.status != EnvioStatus.IGNORADO.value]
        else:
            records = db.list_recent(status=raw_status, limit=limite * 2)

        if plataforma_filter:
            records = [
                r
                for r in records
                if plataforma_filter in r.remetente.lower()
                or plataforma_filter in (r.assunto or "").lower()
            ]

        sliced = records[:limite]
        return {
            "filtro_status": raw_status,
            "filtro_plataforma": plataforma_filter or None,
            "quantidade": len(sliced),
            "itens": [
                {
                    "id": r.id,
                    "message_id": r.message_id,
                    "remetente": r.remetente,
                    "assunto": r.assunto,
                    "status": r.status,
                    "registrado_em": r.enviado_em,
                }
                for r in sliced
            ],
        }

    if name == "autovaga_extrair_vagas_email":
        if not settings.use_app_password:
            raise RuntimeError("A extração direta via IMAP exige GMAIL_APP_PASSWORD configurada no .env.")

        msg_id = str(arguments.get("message_id", "") or "").strip()
        batch_all = bool(arguments.get("extrair_todos_sinalizados", False))
        limite = max(1, min(15, int(arguments.get("limite", 5) or 5)))

        if batch_all:
            pending = db.list_recent(status=EnvioStatus.SINALIZADO, limit=limite)
            target_ids = [r.message_id for r in pending]
        elif msg_id:
            target_ids = [msg_id]
        else:
            raise ValueError(
                "Informe 'message_id' ou defina 'extrair_todos_sinalizados=true'."
            )

        reader = ImapGmailReader(
            email_address=settings.gmail_email,
            app_password=settings.gmail_app_password,
            max_results=settings.max_results,
        )
        extracted_list: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        try:
            for tid in target_ids:
                try:
                    raw_bytes = reader.fetch_raw_by_gmail_id(tid)
                    parsed = extract_jobs_from_rfc2822(tid, raw_bytes)
                    extracted_list.append(parsed.to_dict())
                except Exception as exc:
                    errors.append({"message_id": tid, "erro": str(exc)})
        finally:
            reader.close()

        return {
            "emails_processados": len(extracted_list),
            "resultados": extracted_list,
            "erros": errors,
        }

    if name == "autovaga_rodar_ciclo":
        dry_run = bool(arguments.get("dry_run", False))
        antes = db.count_by_status()
        orchestrator = CurriculumBotOrchestrator(settings=settings, dry_run=dry_run)
        orchestrator.run_cycle()
        depois = db.count_by_status()
        return {
            "dry_run": dry_run,
            "antes": antes,
            "depois": depois,
        }

    if name == "autovaga_enviar_curriculo":
        if not settings.use_app_password:
            raise RuntimeError("Envio direto via MCP requer GMAIL_APP_PASSWORD configurada no .env.")

        destinatario = str(arguments.get("destinatario", "") or "").strip().lower()
        assunto = str(arguments.get("assunto", "") or "").strip()
        mensagem = arguments.get("mensagem")
        custom_body = str(mensagem).strip() if mensagem is not None else None

        dedup_hash = hashlib.sha256(f"{destinatario}|{assunto.lower()}".encode("utf-8")).hexdigest()[:16]
        synthetic_msg_id = f"manual-{dedup_hash}"

        if db.is_message_processed(synthetic_msg_id):
            return {
                "enviado": False,
                "motivo": (
                    f"Envio bloqueado por idempotência: já consta envio anterior para "
                    f"'{destinatario}' com o assunto '{assunto}'."
                ),
                "message_id": synthetic_msg_id,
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
            "destinatario": result.recipient,
            "assunto": result.subject,
            "curriculo_anexado": settings.resume_pdf_path.name,
            "message_id_historico": synthetic_msg_id,
        }

    if name == "autovaga_atualizar_status":
        msg_id = str(arguments.get("message_id", "") or "").strip()
        novo_status = str(arguments.get("novo_status", "") or "").strip().upper()
        updated = db.update_status(msg_id, novo_status)
        return {
            "atualizado": updated,
            "message_id": msg_id,
            "novo_status": novo_status,
        }

    raise ValueError(f"Ferramenta MCP desconhecida: '{name}'.")


def _handle_rpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Processa uma requisição ou notificação JSON-RPC 2.0 do protocolo MCP."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    # Notificações JSON-RPC não possuem 'id' e não geram resposta
    if msg_id is None:
        return None

    try:
        if method == "initialize":
            client_version = str(params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": client_version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS_SCHEMA}}

        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": []}}

        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"prompts": []}}

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            tool_args = params.get("arguments") or {}
            try:
                payload = _execute_tool(tool_name, tool_args)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(payload, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": False,
                    },
                }
            except Exception as tool_exc:
                logger.error("Erro na execução da tool '%s': %s\n%s", tool_name, tool_exc, traceback.format_exc())
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Erro ao executar '{tool_name}': {tool_exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Método não suportado: {method}"},
        }
    except Exception as exc:
        logger.exception("Erro interno JSON-RPC: %s", exc)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32603, "message": str(exc)},
        }


def run_stdio_server() -> None:
    """Loop principal de leitura/escrita Stdio (suporta JSON por linha e Content-Length)."""
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer
    logger.info("Servidor MCP AutoVaga iniciado (PID=%s).", Path(PROJECT_ROOT))

    while True:
        first_line = in_stream.readline()
        if not first_line:
            break

        stripped = first_line.strip()
        if not stripped:
            continue

        use_content_length = False
        if stripped.lower().startswith(b"content-length:"):
            use_content_length = True
            length = int(stripped.split(b":", 1)[1].strip())
            # Consome demais cabeçalhos até a linha em branco
            while True:
                hdr_line = in_stream.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            raw_body = in_stream.read(length)
        else:
            raw_body = stripped

        try:
            request_obj = json.loads(raw_body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            logger.warning("JSON inválido recebido no stdio: %s", exc)
            continue

        response_obj = _handle_rpc_message(request_obj)
        if response_obj is None:
            continue

        encoded_resp = json.dumps(
            response_obj,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        if use_content_length:
            header = f"Content-Length: {len(encoded_resp)}\r\n\r\n".encode("ascii")
            out_stream.write(header + encoded_resp)
        else:
            out_stream.write(encoded_resp + b"\n")
        out_stream.flush()


if __name__ == "__main__":
    run_stdio_server()
