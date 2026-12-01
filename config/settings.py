"""Carregamento centralizado e validação das configurações do projeto via `.env`.

Resolve caminhos relativos sempre a partir da raiz do projeto (`PROJECT_ROOT`),
garantindo portabilidade total entre Windows e Linux (incluindo execução via
`systemd`, `cron` ou fora do diretório de trabalho).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

DEFAULT_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
)

DEFAULT_POSITIVE_KEYWORDS: tuple[str, ...] = (
    "vaga",
    "desenvolvedor",
    "currículo",
    "oportunidade",
    "recrutamento",
    "processo seletivo",
    "python",
)

DEFAULT_NEGATIVE_KEYWORDS: tuple[str, ...] = (
    "newsletter",
    "unsubscribe",
    "descadastrar",
    "promoção",
    "desconto",
    "marketing",
    "noreply",
    "no-reply",
)

DEFAULT_REPLY_BODY = (
    "Olá!\n\n"
    "Agradeço o contato e o interesse no meu perfil profissional. "
    "Encaminho em anexo meu currículo atualizado em PDF para avaliação e "
    "fico à disposição para conversarmos.\n\n"
    "Atenciosamente,"
)


def _resolve_project_path(raw_path: str, default_rel: str) -> Path:
    """Converte caminhos relativos para absolutos ancorados em `PROJECT_ROOT`."""
    cleaned = raw_path.strip() if raw_path else default_rel
    candidate = Path(cleaned).expanduser()
    if candidate.is_absolute():
        return candidate
    return (PROJECT_ROOT / candidate).resolve()


def _parse_csv(raw_value: str | None, defaults: tuple[str, ...]) -> tuple[str, ...]:
    """Separa valores por vírgula removendo entradas vazias."""
    if not raw_value:
        return defaults
    items = tuple(part.strip() for part in raw_value.split(",") if part.strip())
    return items or defaults


def _parse_positive_int(raw_value: str | None, default: int) -> int:
    """Converte string em inteiro positivo com fallback defensivo."""
    if not raw_value:
        return default
    try:
        parsed = int(raw_value.strip())
        return parsed if parsed > 0 else default
    except ValueError:
        return default


@dataclass(frozen=True)
class AppSettings:
    """Objeto imutável contendo todas as configurações operacionais do bot."""

    # Autenticação Senha de App (IMAP/SMTP) — se preenchida, dispensa OAuth 2.0
    gmail_email: str
    gmail_app_password: str

    # OAuth 2.0 & Gmail API (alternativa quando GMAIL_APP_PASSWORD estiver vazia)
    credentials_path: Path
    token_path: Path
    gmail_scopes: tuple[str, ...]

    # Banco de Dados SQLite
    database_path: Path

    # Busca e Leitura
    search_query: str
    max_results: int

    # Triagem Heurística
    keywords_interest: tuple[str, ...]
    keywords_negative: tuple[str, ...]
    keywords_no_reply: tuple[str, ...] | None
    recruiting_platform_domains_extra: tuple[str, ...]
    own_email: str
    flag_label: str

    # Resposta e Anexo PDF
    resume_pdf_path: Path
    sender_name: str
    reply_subject_prefix: str
    reply_body_text: str

    # Agendamento e Logging
    check_interval_minutes: int
    log_level: str
    log_file_path: Path

    @property
    def use_app_password(self) -> bool:
        """Retorna `True` quando o modo IMAP/SMTP via Senha de App está ativo."""
        return bool(self.gmail_app_password)

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> AppSettings:
        """Carrega o arquivo `.env` e constrói uma instância validada de `AppSettings`."""
        dotenv_path = Path(env_file) if env_file else (PROJECT_ROOT / ".env")
        load_dotenv(dotenv_path=dotenv_path, override=False)

        raw_body = os.getenv("REPLY_BODY_TEXT", "").strip()
        formatted_body = raw_body.replace("\\n", "\n") if raw_body else DEFAULT_REPLY_BODY

        raw_prefix = os.getenv("REPLY_SUBJECT_PREFIX")
        subject_prefix = raw_prefix if raw_prefix is not None and raw_prefix.strip() else "Re: "
        if not subject_prefix.endswith(" "):
            subject_prefix = f"{subject_prefix} "

        gmail_email = (
            os.getenv("GMAIL_EMAIL", "").strip().lower()
            or os.getenv("OWN_EMAIL", "").strip().lower()
        )
        raw_app_pwd = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()

        return cls(
            gmail_email=gmail_email,
            gmail_app_password=raw_app_pwd,
            credentials_path=_resolve_project_path(
                os.getenv("GOOGLE_CREDENTIALS_PATH", ""),
                "credentials/credentials.json",
            ),
            token_path=_resolve_project_path(
                os.getenv("GOOGLE_TOKEN_PATH", ""),
                "credentials/token.json",
            ),
            gmail_scopes=_parse_csv(os.getenv("GMAIL_SCOPES"), DEFAULT_SCOPES),
            database_path=_resolve_project_path(
                os.getenv("DATABASE_PATH", ""),
                "data/historico.db",
            ),
            search_query=os.getenv("GMAIL_SEARCH_QUERY", "in:inbox is:unread").strip()
            or "in:inbox is:unread",
            max_results=_parse_positive_int(os.getenv("GMAIL_MAX_RESULTS"), default=20),
            keywords_interest=_parse_csv(
                os.getenv("KEYWORDS_INTEREST"),
                DEFAULT_POSITIVE_KEYWORDS,
            ),
            keywords_negative=_parse_csv(
                os.getenv("KEYWORDS_NEGATIVE"),
                DEFAULT_NEGATIVE_KEYWORDS,
            ),
            own_email=os.getenv("OWN_EMAIL", "").strip().lower() or gmail_email,
            keywords_no_reply=(
                _parse_csv(os.getenv("KEYWORDS_NO_REPLY"), ())
                or None  # None -> usa a lista padrão do filter.py
            ),
            recruiting_platform_domains_extra=_parse_csv(
                os.getenv("RECRUITING_PLATFORM_DOMAINS"),
                (),
            ),
            flag_label=os.getenv("GMAIL_FLAG_LABEL", "").strip() or "AutoVaga/Vagas",
            resume_pdf_path=_resolve_project_path(
                os.getenv("RESUME_PDF_PATH", ""),
                "assets/curriculo.pdf",
            ),
            sender_name=os.getenv("SENDER_NAME", "").strip(),
            reply_subject_prefix=subject_prefix,
            reply_body_text=formatted_body,
            check_interval_minutes=_parse_positive_int(
                os.getenv("CHECK_INTERVAL_MINUTES"),
                default=15,
            ),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
            log_file_path=_resolve_project_path(
                os.getenv("LOG_FILE_PATH", ""),
                "logs/automacao.log",
            ),
        )
