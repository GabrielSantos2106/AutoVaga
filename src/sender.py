"""Módulo de composição MIME e envio de respostas com currículo em PDF via Gmail API.

Constrói mensagens compatíveis com RFC 2822 contendo cabeçalhos de threading
(`In-Reply-To`, `References`, `threadId`), anexa o arquivo PDF validado,
codifica em `base64url` e dispara pelo endpoint `users.messages.send`.
"""

from __future__ import annotations

import base64
import logging
import os
import re
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import TYPE_CHECKING, Any

try:
    from google.auth.exceptions import TransportError
    from googleapiclient.errors import HttpError
except ImportError:  # Permite rodar em modo IMAP/SMTP sem pacotes Google Cloud instalados
    class TransportError(Exception):  # type: ignore[no-redef]
        """Fallback quando google-auth não está instalado."""

    class HttpError(Exception):  # type: ignore[no-redef]
        """Fallback quando google-api-python-client não está instalado."""
        resp = None

from src.reader import EmailMessageData

if TYPE_CHECKING:
    from googleapiclient.discovery import Resource

logger = logging.getLogger(__name__)

MAX_PDF_SIZE_BYTES = 25 * 1024 * 1024  # Limite máximo de anexo do Gmail (25 MB)
_HEADER_BREAK_RE = re.compile(r"[\r\n]+")
_RE_PREFIX_RE = re.compile(r"^\s*re\s*:", flags=re.IGNORECASE)

DEFAULT_RESUME_PATH = Path("assets/curriculo.pdf")
DEFAULT_REPLY_TEXT = (
    "Olá!\n\n"
    "Agradeço o contato e o interesse no meu perfil profissional. "
    "Encaminho em anexo meu currículo atualizado em PDF para avaliação e "
    "fico à disposição para conversarmos.\n\n"
    "Atenciosamente,"
)


class SenderError(Exception):
    """Exceção base para erros de composição ou envio de e-mail."""


class AttachmentError(SenderError):
    """Lançada quando o arquivo PDF do currículo está ausente, vazio ou inválido."""


class SenderNetworkError(SenderError):
    """Lançada em falhas de rede ou indisponibilidade temporária da Gmail API no envio."""


@dataclass(frozen=True)
class SendResult:
    """Dados retornados após o disparo bem-sucedido de uma resposta."""

    sent_message_id: str
    thread_id: str | None
    recipient: str
    subject: str


def _sanitize_header(value: str) -> str:
    """Remove quebras de linha (`CR`/`LF`) prevenindo injeção de cabeçalhos RFC."""
    return _HEADER_BREAK_RE.sub(" ", value).strip()


class GmailSender:
    """Serviço de composição MIME e envio de currículos via Gmail API v1."""

    def __init__(
        self,
        service: Resource,
        resume_pdf_path: str | Path | None = None,
        reply_body_text: str | None = None,
        sender_name: str | None = None,
        sender_email: str | None = None,
        subject_prefix: str = "Re: ",
        user_id: str = "me",
    ) -> None:
        """Inicializa o disparador de respostas com anexo PDF.

        Args:
            service: Cliente autenticado da Gmail API v1.
            resume_pdf_path: Caminho para o currículo em PDF.
            reply_body_text: Texto amigável do corpo da resposta.
            sender_name: Nome de exibição opcional no cabeçalho `From`.
            sender_email: E-mail da conta remetente (usado junto com `sender_name`).
            subject_prefix: Prefixo do assunto de resposta (padrão: `'Re: '`).
            user_id: Identificador do usuário na Gmail API (padrão: `'me'`).
        """
        self.service = service
        self.user_id = user_id

        resolved_pdf = (
            resume_pdf_path
            or os.getenv("RESUME_PDF_PATH")
            or DEFAULT_RESUME_PATH
        )
        self.resume_pdf_path: Path = Path(resolved_pdf)

        raw_body = (
            reply_body_text
            if reply_body_text is not None
            else os.getenv("REPLY_BODY_TEXT", "").replace("\\n", "\n").strip()
        )
        self.reply_body_text: str = raw_body or DEFAULT_REPLY_TEXT

        self.sender_name: str = (
            sender_name if sender_name is not None else os.getenv("SENDER_NAME", "")
        ).strip()
        self.sender_email: str = (sender_email or "").strip()
        self.subject_prefix: str = subject_prefix or "Re: "

    def validate_resume_pdf(self) -> bytes:
        """Valida existência, tamanho e assinatura binária (`%PDF-`) do currículo.

        Returns:
            Conteúdo binário do PDF pronto para anexação MIME.

        Raises:
            AttachmentError: Se o arquivo não existir, não for PDF válido ou exceder 25 MB.
        """
        if not self.resume_pdf_path.exists() or not self.resume_pdf_path.is_file():
            raise AttachmentError(
                f"Arquivo de currículo não encontrado em '{self.resume_pdf_path}'. "
                "Coloque seu PDF nesse caminho ou ajuste RESUME_PDF_PATH no .env."
            )

        if self.resume_pdf_path.suffix.lower() != ".pdf":
            raise AttachmentError(
                f"O arquivo '{self.resume_pdf_path.name}' deve possuir extensão '.pdf'."
            )

        try:
            pdf_bytes = self.resume_pdf_path.read_bytes()
        except OSError as exc:
            raise AttachmentError(
                f"Permissão negada ou falha de leitura no PDF '{self.resume_pdf_path}': {exc}"
            ) from exc

        size = len(pdf_bytes)
        if size == 0:
            raise AttachmentError(
                f"O arquivo PDF '{self.resume_pdf_path}' está vazio (0 bytes)."
            )
        if size > MAX_PDF_SIZE_BYTES:
            raise AttachmentError(
                f"O arquivo PDF '{self.resume_pdf_path.name}' ({size} bytes) "
                "excede o limite de 25 MB do Gmail."
            )
        if not pdf_bytes.startswith(b"%PDF-"):
            raise AttachmentError(
                f"O arquivo '{self.resume_pdf_path.name}' não possui cabeçalho binário PDF válido ('%PDF-')."
            )

        return pdf_bytes

    def build_mime_reply(
        self,
        original: EmailMessageData,
        pdf_bytes: bytes | None = None,
    ) -> EmailMessage:
        """Monta o objeto `EmailMessage` (MIME multipart) com texto UTF-8 e anexo PDF.

        Args:
            original: Dados da mensagem original recebida.
            pdf_bytes: Bytes já validados do PDF (se omitido, lê e valida do disco).

        Returns:
            Objeto `EmailMessage` completo pronto para serialização RFC 2822.
        """
        recipient = _sanitize_header(original.effective_reply_email)
        if not recipient or "@" not in recipient:
            raise SenderError(
                f"Destinatário inválido para resposta na mensagem '{original.message_id}': '{recipient}'."
            )

        validated_pdf = pdf_bytes if pdf_bytes is not None else self.validate_resume_pdf()
        reply_subject = self._compose_reply_subject(original.subject)

        mime_msg = EmailMessage()
        mime_msg["To"] = recipient

        if self.sender_email:
            clean_name = _sanitize_header(self.sender_name)
            clean_from_email = _sanitize_header(self.sender_email)
            mime_msg["From"] = (
                formataddr((clean_name, clean_from_email))
                if clean_name
                else clean_from_email
            )

        mime_msg["Subject"] = reply_subject

        # Mantém o encadeamento correto na conversa (thread) do cliente de e-mail
        if original.rfc_message_id:
            clean_msg_id = _sanitize_header(original.rfc_message_id)
            mime_msg["In-Reply-To"] = clean_msg_id
            existing_refs = _sanitize_header(original.headers.get("references", ""))
            mime_msg["References"] = (
                f"{existing_refs} {clean_msg_id}".strip()
                if existing_refs
                else clean_msg_id
            )

        mime_msg.set_content(self.reply_body_text, subtype="plain", charset="utf-8")
        mime_msg.add_attachment(
            validated_pdf,
            maintype="application",
            subtype="pdf",
            filename=_sanitize_header(self.resume_pdf_path.name),
        )
        return mime_msg

    def send_reply(self, original: EmailMessageData) -> SendResult:
        """Constrói o MIME com PDF, codifica em `base64url` e dispara via Gmail API.

        Args:
            original: Mensagem original aprovada pelo filtro.

        Returns:
            `SendResult` com o `sent_message_id` e `thread_id` gerados pelo Gmail.

        Raises:
            AttachmentError: Se o PDF estiver ausente ou inválido.
            SenderNetworkError: Em falhas transitórias de rede ou HTTP 429/5xx.
            SenderError: Para demais falhas da API no disparo.
        """
        mime_msg = self.build_mime_reply(original)
        raw_encoded = base64.urlsafe_b64encode(mime_msg.as_bytes()).decode("ascii")

        body: dict[str, Any] = {"raw": raw_encoded}
        if original.thread_id:
            body["threadId"] = original.thread_id

        recipient = str(mime_msg["To"])
        subject = str(mime_msg["Subject"])

        try:
            response: dict[str, Any] = (
                self.service.users()
                .messages()
                .send(userId=self.user_id, body=body)
                .execute()
            )
            sent_id = str(response.get("id", ""))
            sent_thread = response.get("threadId") or original.thread_id

            logger.info(
                "Currículo enviado com sucesso! para='%s' | assunto='%s' | sent_id=%s",
                recipient,
                subject,
                sent_id,
            )
            return SendResult(
                sent_message_id=sent_id,
                thread_id=str(sent_thread) if sent_thread else None,
                recipient=recipient,
                subject=subject,
            )
        except (TransportError, TimeoutError, ConnectionError, OSError) as exc:
            logger.error(
                "Erro de rede ao enviar currículo para '%s' (msg='%s'): %s",
                recipient,
                original.message_id,
                exc,
            )
            raise SenderNetworkError(
                f"Falha de rede no disparo para '{recipient}': {exc}"
            ) from exc
        except HttpError as exc:
            status_code = getattr(exc.resp, "status", None)
            if status_code in {429, 500, 502, 503, 504}:
                logger.warning(
                    "Indisponibilidade temporária (HTTP %s) ao enviar para '%s': %s",
                    status_code,
                    recipient,
                    exc,
                )
                raise SenderNetworkError(
                    f"Erro HTTP transitório ({status_code}) ao enviar resposta: {exc}"
                ) from exc

            logger.error(
                "Erro permanente da Gmail API (HTTP %s) ao enviar para '%s': %s",
                status_code,
                recipient,
                exc,
            )
            raise SenderError(
                f"Falha da Gmail API (HTTP {status_code}) no envio para '{recipient}': {exc}"
            ) from exc

    def _compose_reply_subject(self, original_subject: str) -> str:
        """Adiciona `Re: ` sem duplicar caso o assunto já possua prefixo de resposta."""
        clean_subject = _sanitize_header(original_subject)
        if not clean_subject:
            return "Apresentação Profissional - Currículo"
        if _RE_PREFIX_RE.match(clean_subject):
            return clean_subject
        return f"{self.subject_prefix}{clean_subject}"
