"""Carregamento centralizado e validação das configurações do projeto via `.env`.

Resolve caminhos relativos sempre a partir da raiz do projeto (`PROJECT_ROOT`),
garantindo portabilidade total entre Windows e Linux (incluindo execução via
`systemd`, `cron` ou fora do diretório de trabalho).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv, set_key

logger = logging.getLogger(__name__)
KEYRING_SERVICE_NAME = "AutoVaga"
BLOCKED_ENV_SECRET_KEYS: frozenset[str] = frozenset({"GMAIL_APP_PASSWORD"})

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


def load_password_from_keyring(email_address: str) -> str:
    """Busca a Senha de App criptografada no cofre nativo do SO (Windows Credential Manager / Linux Keyring)."""
    clean_email = email_address.strip().lower()
    if not clean_email:
        return ""
    try:
        import keyring

        stored = keyring.get_password(KEYRING_SERVICE_NAME, clean_email)
        return stored.replace(" ", "").strip() if stored else ""
    except Exception as exc:
        logger.debug("Keyring indisponível ao consultar credencial: %s", exc)
        return ""


def store_password_in_keyring(email_address: str, app_password: str) -> None:
    """Salva a Senha de App de forma criptografada no cofre nativo do SO."""
    import keyring

    clean_email = email_address.strip().lower()
    clean_pwd = app_password.replace(" ", "").strip()
    if not clean_email or "@" not in clean_email:
        raise ValueError("E-mail inválido para armazenamento no cofre.")
    if len(clean_pwd) < 16:
        raise ValueError("A Senha de App deve ter 16 caracteres.")
    keyring.set_password(KEYRING_SERVICE_NAME, clean_email, clean_pwd)


def save_env_updates(
    updates: dict[str, str],
    env_file: str | Path | None = None,
) -> Path:
    """Atualiza chaves não-sensíveis no `.env` e sincroniza `os.environ` em tempo real.

    Chaves de segredo (como `GMAIL_APP_PASSWORD`) são bloqueadas aqui por segurança
    e devem ser gravadas exclusivamente via `store_password_in_keyring`.
    """
    dotenv_path = Path(env_file) if env_file else (PROJECT_ROOT / ".env")
    dotenv_path.parent.mkdir(parents=True, exist_ok=True)

    if not dotenv_path.exists():
        example_path = PROJECT_ROOT / ".env.example"
        if example_path.exists():
            dotenv_path.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            dotenv_path.write_text("", encoding="utf-8")

    for raw_key, raw_val in updates.items():
        key = raw_key.strip().upper()
        if not key or key in BLOCKED_ENV_SECRET_KEYS:
            continue
        val_str = str(raw_val)
        if key == "REPLY_BODY_TEXT":
            sanitized = val_str.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n").strip()
        else:
            sanitized = val_str.replace("\r", " ").replace("\n", " ").strip()
        set_key(str(dotenv_path), key, sanitized, quote_mode="never")
        os.environ[key] = sanitized

    return dotenv_path


@dataclass(frozen=True)
class AppSettings:
    """Objeto imutável contendo todas as configurações operacionais do bot."""

    # Autenticação Senha de App (IMAP/SMTP) — oculta em repr() contra vazamento em logs/debug
    gmail_email: str
    gmail_app_password: str = field(repr=False)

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
    def from_env(
        cls,
        env_file: str | Path | None = None,
        override: bool = False,
    ) -> AppSettings:
        """Carrega o arquivo `.env` e constrói uma instância validada de `AppSettings`."""
        dotenv_path = Path(env_file) if env_file else (PROJECT_ROOT / ".env")
        load_dotenv(dotenv_path=dotenv_path, override=override)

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
        raw_app_pwd = (
            load_password_from_keyring(gmail_email)
            or os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
        )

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
