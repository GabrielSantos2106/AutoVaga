"""Cliente IMAP + SMTP para Gmail usando Senha de App (16 caracteres).

Alternativa 100% gratuita e nativa (sem depender do Google Cloud Console ou
de `credentials.json`/`token.json`), mantendo total paridade funcional com o
modo OAuth 2.0:
- Busca mensagens não lidas (`UNSEEN`) sem marcá-las como lidas (`BODY.PEEK[]`).
- Preserva idempotência usando o `X-GM-MSGID` global do Gmail no SQLite.
- Aplica labels no Gmail (ex: `AutoVaga/Vagas`) via `UID COPY` mantendo como não lida.
- Envia respostas com currículo PDF em anexo e threading (`In-Reply-To`/`References`)
  via `smtp.gmail.com:465` (SSL/TLS).
"""

from __future__ import annotations

import email
import email.policy
import imaplib
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from src.auth import AuthError, AuthNetworkError
from src.reader import (
    DEFAULT_MAX_RESULTS,
    EmailMessageData,
    GmailReader,
    MessageSummary,
    ReaderError,
    ReaderNetworkError,
    _extract_email_address,
)
from src.sender import (
    GmailSender,
    SendResult,
    SenderError,
    SenderNetworkError,
)

logger = logging.getLogger(__name__)

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

# Acima de 5 MB evitamos baixar anexos pesados recebidos na caixa de entrada
_MAX_FULL_PEEK_BYTES = 5 * 1024 * 1024

_UID_RE = re.compile(r"\bUID\s+(\d+)", flags=re.IGNORECASE)
_GM_MSGID_RE = re.compile(r"\bX-GM-MSGID\s+(\d+)", flags=re.IGNORECASE)
_GM_THRID_RE = re.compile(r"\bX-GM-THRID\s+(\d+)", flags=re.IGNORECASE)
_SIZE_RE = re.compile(r"\bRFC822\.SIZE\s+(\d+)", flags=re.IGNORECASE)


def normalize_app_password(raw_password: str) -> str:
    """Remove espaços em branco da Senha de App exibida pelo Google (`xxxx xxxx xxxx xxxx`)."""
    return re.sub(r"\s+", "", raw_password or "")


def verify_app_password_credentials(email_address: str, app_password: str) -> None:
    """Valida login IMAP no Gmail com a Senha de App informada."""
    clean_email = email_address.strip().lower()
    clean_pass = normalize_app_password(app_password)

    if not clean_email or "@" not in clean_email:
        raise AuthError(
            "Defina seu endereço Gmail em GMAIL_EMAIL no arquivo .env (ex: seuemail@gmail.com)."
        )
    if len(clean_pass) < 16:
        raise AuthError(
            "GMAIL_APP_PASSWORD inválida: a Senha de App do Google deve conter 16 letras."
        )

    conn: imaplib.IMAP4_SSL | None = None
    try:
        conn = imaplib.IMAP4_SSL(
            IMAP_HOST,
            IMAP_PORT,
            ssl_context=ssl.create_default_context(),
            timeout=30,
        )
        conn.login(clean_email, clean_pass)
        conn.select("INBOX", readonly=True)
    except imaplib.IMAP4.error as exc:
        raise AuthError(
            f"Login IMAP recusado pelo Gmail para '{clean_email}': {exc}. "
            "Confira se a Senha de App de 16 letras está correta."
        ) from exc
    except (TimeoutError, ConnectionError, OSError) as exc:
        raise AuthNetworkError(f"Falha de rede ao conectar em {IMAP_HOST}:{IMAP_PORT}: {exc}") from exc
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass


class ImapGmailReader:
    """Leitor de mensagens via Gmail IMAP compatível com a interface do `GmailReader`."""

    def __init__(
        self,
        email_address: str,
        app_password: str,
        max_results: int = DEFAULT_MAX_RESULTS,
    ) -> None:
        self.email_address = email_address.strip().lower()
        self.app_password = normalize_app_password(app_password)
        self.max_results = max(1, max_results)
        self._conn: imaplib.IMAP4_SSL | None = None
        self._uid_by_msg_id: dict[str, str] = {}
        self._size_by_msg_id: dict[str, int] = {}
        self._thread_by_msg_id: dict[str, str | None] = {}
        self._ensured_labels: set[str] = set()

    def close(self) -> None:
        """Fecha a sessão IMAP caso esteja aberta."""
        if self._conn is not None:
            try:
                self._conn.logout()
            except Exception:
                pass
            self._conn = None

    def _get_conn(self) -> imaplib.IMAP4_SSL:
        """Obtém ou reconecta a sessão IMAP selecionada na `INBOX`."""
        if self._conn is not None:
            try:
                status, _ = self._conn.noop()
                if status == "OK":
                    return self._conn
            except Exception:
                self.close()

        try:
            conn = imaplib.IMAP4_SSL(
                IMAP_HOST,
                IMAP_PORT,
                ssl_context=ssl.create_default_context(),
                timeout=30,
            )
            conn.login(self.email_address, self.app_password)
            status, _ = conn.select("INBOX", readonly=False)
            if status != "OK":
                raise ReaderError("Não foi possível selecionar a caixa INBOX via IMAP.")
            self._conn = conn
            return conn
        except imaplib.IMAP4.error as exc:
            raise ReaderError(f"Erro de autenticação/protocolo IMAP: {exc}") from exc
        except (TimeoutError, ConnectionError, OSError) as exc:
            raise ReaderNetworkError(f"Falha de rede no IMAP ({IMAP_HOST}): {exc}") from exc

    def list_unread_summaries(self) -> list[MessageSummary]:
        """Lista os IDs das mensagens não lidas na `INBOX` sem baixar o corpo."""
        conn = self._get_conn()
        try:
            status, search_data = conn.uid("SEARCH", None, "UNSEEN")
            if status != "OK" or not search_data or not search_data[0]:
                logger.info("Busca IMAP concluída: 0 mensagem(ns) não lida(s).")
                return []

            all_uids = search_data[0].decode("ascii", errors="ignore").split()
            if not all_uids:
                return []

            # Mais recentes primeiro, respeitando o limite configurado
            selected_uids = list(reversed(all_uids[-self.max_results :]))
            uid_csv = ",".join(selected_uids)

            status, fetch_data = conn.uid(
                "FETCH",
                uid_csv,
                "(UID RFC822.SIZE X-GM-MSGID X-GM-THRID)",
            )
            if status != "OK":
                raise ReaderError("Falha ao consultar metadados das mensagens via IMAP.")

            meta_by_uid: dict[str, tuple[str, str | None, int]] = {}
            for item in fetch_data or []:
                raw_line = item[0] if isinstance(item, tuple) else item
                if not isinstance(raw_line, (bytes, bytearray)):
                    continue
                line = raw_line.decode("ascii", errors="ignore")
                uid_m = _UID_RE.search(line)
                if not uid_m:
                    continue
                uid = uid_m.group(1)
                gm_m = _GM_MSGID_RE.search(line)
                thr_m = _GM_THRID_RE.search(line)
                size_m = _SIZE_RE.search(line)

                msg_id = gm_m.group(1) if gm_m else f"uid-{uid}"
                thread_id = thr_m.group(1) if thr_m else None
                size_bytes = int(size_m.group(1)) if size_m else 0
                meta_by_uid[uid] = (msg_id, thread_id, size_bytes)

            summaries: list[MessageSummary] = []
            for uid in selected_uids:
                msg_id, thread_id, size_bytes = meta_by_uid.get(uid, (f"uid-{uid}", None, 0))
                self._uid_by_msg_id[msg_id] = uid
                self._size_by_msg_id[msg_id] = size_bytes
                self._thread_by_msg_id[msg_id] = thread_id
                summaries.append(MessageSummary(message_id=msg_id, thread_id=thread_id))

            logger.info(
                "Busca IMAP concluída (INBOX UNSEEN): %d mensagem(ns) encontrada(s).",
                len(summaries),
            )
            return summaries
        except (TimeoutError, ConnectionError, OSError, imaplib.IMAP4.abort) as exc:
            self.close()
            raise ReaderNetworkError(f"Oscilação de rede ao listar IMAP: {exc}") from exc
        except imaplib.IMAP4.error as exc:
            raise ReaderError(f"Erro IMAP ao listar mensagens não lidas: {exc}") from exc

    def get_message_details(self, message_id: str) -> EmailMessageData:
        """Baixa cabeçalhos e texto usando `BODY.PEEK` (sem marcar a mensagem como lida)."""
        uid = self._uid_by_msg_id.get(message_id)
        if not uid:
            raise ReaderError(f"UID IMAP não encontrado em cache para message_id='{message_id}'.")

        conn = self._get_conn()
        size = self._size_by_msg_id.get(message_id, 0)
        fetch_spec = (
            "(BODY.PEEK[])"
            if size <= _MAX_FULL_PEEK_BYTES
            else "(BODY.PEEK[HEADER] BODY.PEEK[1])"
        )

        try:
            status, data = conn.uid("FETCH", uid, fetch_spec)
            if status != "OK" or not data:
                raise ReaderError(f"Falha ao baixar conteúdo IMAP da mensagem '{message_id}'.")

            raw_chunks = [
                part[1]
                for part in data
                if isinstance(part, tuple) and isinstance(part[1], (bytes, bytearray))
            ]
            if not raw_chunks:
                raise ReaderError(f"Payload IMAP vazio para a mensagem '{message_id}'.")

            raw_bytes = b"\r\n".join(bytes(chunk) for chunk in raw_chunks)
            return self._parse_rfc2822_bytes(
                message_id=message_id,
                raw_bytes=raw_bytes,
                thread_id=self._thread_by_msg_id.get(message_id),
            )
        except (TimeoutError, ConnectionError, OSError, imaplib.IMAP4.abort) as exc:
            self.close()
            raise ReaderNetworkError(
                f"Falha de rede ao ler mensagem IMAP '{message_id}': {exc}"
            ) from exc
        except imaplib.IMAP4.error as exc:
            raise ReaderError(f"Erro IMAP ao ler mensagem '{message_id}': {exc}") from exc

    def fetch_raw_by_gmail_id(self, message_id: str) -> bytes:
        """Busca os bytes RFC 2822 de qualquer e-mail pelo `X-GM-MSGID` (lido ou não lido) sem alterar flags."""
        clean_id = message_id.strip()
        conn = self._get_conn()
        uid = self._uid_by_msg_id.get(clean_id)

        try:
            if not uid:
                if clean_id.startswith("uid-"):
                    uid = clean_id.split("uid-", 1)[1]
                elif clean_id.isdigit():
                    status, sdata = conn.uid("SEARCH", None, "X-GM-MSGID", clean_id)
                    if status == "OK" and sdata and sdata[0]:
                        found = sdata[0].decode("ascii", errors="ignore").split()
                        if found:
                            uid = found[-1]

            if not uid:
                raise ReaderError(
                    f"Mensagem '{clean_id}' não encontrada na INBOX (pode ter sido arquivada ou excluída)."
                )

            status, data = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            if status != "OK" or not data:
                raise ReaderError(f"Falha ao baixar conteúdo bruto da mensagem '{clean_id}'.")

            raw_chunks = [
                part[1]
                for part in data
                if isinstance(part, tuple) and isinstance(part[1], (bytes, bytearray))
            ]
            if not raw_chunks:
                raise ReaderError(f"Conteúdo RFC 2822 vazio para '{clean_id}'.")

            return b"\r\n".join(bytes(chunk) for chunk in raw_chunks)
        except (TimeoutError, ConnectionError, OSError, imaplib.IMAP4.abort) as exc:
            self.close()
            raise ReaderNetworkError(
                f"Falha de rede ao buscar e-mail '{clean_id}' via IMAP: {exc}"
            ) from exc
        except imaplib.IMAP4.error as exc:
            raise ReaderError(f"Erro IMAP ao consultar '{clean_id}': {exc}") from exc

    def mark_as_read(self, message_id: str) -> None:
        """Marca a mensagem como lida (`\\Seen`) na `INBOX`."""
        uid = self._uid_by_msg_id.get(message_id)
        if not uid:
            return
        conn = self._get_conn()
        try:
            conn.uid("STORE", uid, "+FLAGS.SILENT", r"(\Seen)")
            logger.debug("Flag \\Seen aplicada via IMAP na mensagem '%s'.", message_id)
        except (TimeoutError, ConnectionError, OSError, imaplib.IMAP4.abort) as exc:
            self.close()
            raise ReaderNetworkError(
                f"Falha de rede ao marcar '{message_id}' como lida via IMAP: {exc}"
            ) from exc
        except imaplib.IMAP4.error as exc:
            raise ReaderError(f"Erro IMAP ao marcar '{message_id}' como lida: {exc}") from exc

    def add_label(self, message_id: str, label_name: str) -> None:
        """Cria (se preciso) e aplica uma label do Gmail via `UID COPY`, mantendo não lida."""
        uid = self._uid_by_msg_id.get(message_id)
        clean_label = label_name.strip().strip('"')
        if not uid or not clean_label:
            return

        conn = self._get_conn()
        quoted_mailbox = f'"{clean_label}"'

        try:
            if clean_label not in self._ensured_labels:
                try:
                    conn.create(quoted_mailbox)
                except imaplib.IMAP4.error:
                    pass  # Já existe no Gmail
                self._ensured_labels.add(clean_label)
                conn.select("INBOX", readonly=False)

            status, resp = conn.uid("COPY", uid, quoted_mailbox)
            if status != "OK":
                logger.warning(
                    "Não foi possível aplicar a label '%s' via IMAP em '%s': %s",
                    clean_label,
                    message_id,
                    resp,
                )
            else:
                logger.debug("Label '%s' aplicada via IMAP à mensagem '%s'.", clean_label, message_id)
        except (TimeoutError, ConnectionError, OSError, imaplib.IMAP4.abort) as exc:
            self.close()
            raise ReaderNetworkError(
                f"Falha de rede ao aplicar label '{clean_label}' via IMAP: {exc}"
            ) from exc
        except imaplib.IMAP4.error as exc:
            raise ReaderError(f"Erro IMAP ao aplicar label '{clean_label}': {exc}") from exc

    @staticmethod
    def _parse_rfc2822_bytes(
        message_id: str,
        raw_bytes: bytes,
        thread_id: str | None = None,
    ) -> EmailMessageData:
        """Extrai cabeçalhos e corpo limpo de bytes RFC 2822."""
        mime_msg: EmailMessage = email.message_from_bytes(  # type: ignore[assignment]
            raw_bytes,
            policy=email.policy.default,
        )

        headers_map: dict[str, str] = {}
        for key, val in mime_msg.items():
            lower_key = key.lower().strip()
            if lower_key and lower_key not in headers_map:
                headers_map[lower_key] = str(val).strip()

        sender_raw = headers_map.get("from", "")
        reply_to_raw = headers_map.get("reply-to")
        subject = headers_map.get("subject", "")
        rfc_msg_id = headers_map.get("message-id")

        plain_parts: list[str] = []
        html_parts: list[str] = []

        for part in mime_msg.walk():
            if part.is_multipart() or part.get_content_disposition() == "attachment":
                continue
            ctype = part.get_content_type()
            try:
                content = part.get_content()
            except Exception:
                payload = part.get_payload(decode=True)
                content = (
                    payload.decode("utf-8", errors="replace")
                    if isinstance(payload, bytes)
                    else ""
                )

            if not isinstance(content, str):
                continue
            if ctype == "text/plain":
                plain_parts.append(content)
            elif ctype == "text/html":
                html_parts.append(content)

        body_text = GmailReader._consolidate_body(plain_parts, html_parts, fallback="")
        reply_addr = _extract_email_address(reply_to_raw) or None

        return EmailMessageData(
            message_id=message_id,
            thread_id=thread_id,
            sender=sender_raw,
            sender_email=_extract_email_address(sender_raw),
            reply_to_email=reply_addr,
            subject=subject,
            body_text=body_text,
            snippet=body_text[:160],
            rfc_message_id=rfc_msg_id,
            headers=headers_map,
            label_ids=("UNREAD", "INBOX"),
        )


class SmtpGmailSender(GmailSender):
    """Disparador de respostas com PDF via Gmail SMTP SSL (`smtp.gmail.com:465`)."""

    def __init__(
        self,
        email_address: str,
        app_password: str,
        resume_pdf_path: str | Path | None = None,
        reply_body_text: str | None = None,
        sender_name: str | None = None,
        subject_prefix: str = "Re: ",
    ) -> None:
        super().__init__(
            service=None,  # type: ignore[arg-type]
            resume_pdf_path=resume_pdf_path,
            reply_body_text=reply_body_text,
            sender_name=sender_name,
            sender_email=email_address.strip().lower(),
            subject_prefix=subject_prefix,
        )
        self.app_password = normalize_app_password(app_password)

    def send_reply(self, original: EmailMessageData) -> SendResult:
        """Constrói a resposta MIME com PDF e envia autenticado via SMTP SSL."""
        mime_msg = self.build_mime_reply(original)
        if "Message-ID" not in mime_msg:
            mime_msg["Message-ID"] = make_msgid(domain="gmail.com")

        recipient = str(mime_msg["To"])
        subject = str(mime_msg["Subject"])
        sent_id = str(mime_msg["Message-ID"])

        try:
            with smtplib.SMTP_SSL(
                SMTP_HOST,
                SMTP_PORT,
                timeout=30,
                context=ssl.create_default_context(),
            ) as smtp:
                smtp.login(self.sender_email, self.app_password)
                smtp.send_message(mime_msg)

            logger.info(
                "Currículo enviado via SMTP! para='%s' | assunto='%s' | msg_id=%s",
                recipient,
                subject,
                sent_id,
            )
            return SendResult(
                sent_message_id=sent_id,
                thread_id=original.thread_id,
                recipient=recipient,
                subject=subject,
            )
        except smtplib.SMTPAuthenticationError as exc:
            logger.error("Falha de autenticação SMTP para '%s': %s", self.sender_email, exc)
            raise SenderError(
                f"Autenticação SMTP recusada pelo Gmail para '{self.sender_email}': {exc}"
            ) from exc
        except (
            smtplib.SMTPServerDisconnected,
            smtplib.SMTPConnectError,
            TimeoutError,
            ConnectionError,
            OSError,
        ) as exc:
            logger.error("Erro de rede no envio SMTP para '%s': %s", recipient, exc)
            raise SenderNetworkError(
                f"Falha de rede no disparo SMTP para '{recipient}': {exc}"
            ) from exc
        except smtplib.SMTPException as exc:
            logger.error("Erro SMTP ao enviar para '%s': %s", recipient, exc)
            raise SenderError(f"Falha SMTP no envio para '{recipient}': {exc}") from exc

    def send_direct_application(
        self,
        recipient_email: str,
        subject: str,
        custom_body: str | None = None,
    ) -> SendResult:
        """Envia o currículo PDF diretamente para um destinatário (sem depender de e-mail prévio)."""
        from email.utils import formataddr
        from src.sender import _sanitize_header

        clean_to = _sanitize_header(recipient_email).lower()
        if not clean_to or "@" not in clean_to:
            raise SenderError(f"Endereço de destinatário inválido: '{recipient_email}'.")

        clean_subj = _sanitize_header(subject) or "Candidatura — Currículo em Anexo"
        body_text = (custom_body.strip() if custom_body else "") or self.reply_body_text
        validated_pdf = self.validate_resume_pdf()

        mime_msg = EmailMessage()
        mime_msg["To"] = clean_to
        mime_msg["From"] = (
            formataddr((_sanitize_header(self.sender_name), self.sender_email))
            if self.sender_name
            else self.sender_email
        )
        mime_msg["Subject"] = clean_subj
        mime_msg["Message-ID"] = make_msgid(domain="gmail.com")
        mime_msg.set_content(body_text, subtype="plain", charset="utf-8")
        mime_msg.add_attachment(
            validated_pdf,
            maintype="application",
            subtype="pdf",
            filename=_sanitize_header(self.resume_pdf_path.name),
        )

        sent_id = str(mime_msg["Message-ID"])
        try:
            with smtplib.SMTP_SSL(
                SMTP_HOST,
                SMTP_PORT,
                timeout=30,
                context=ssl.create_default_context(),
            ) as smtp:
                smtp.login(self.sender_email, self.app_password)
                smtp.send_message(mime_msg)

            logger.info(
                "Candidatura direta enviada via SMTP! para='%s' | assunto='%s'",
                clean_to,
                clean_subj,
            )
            return SendResult(
                sent_message_id=sent_id,
                thread_id=None,
                recipient=clean_to,
                subject=clean_subj,
            )
        except smtplib.SMTPAuthenticationError as exc:
            raise SenderError(f"Autenticação SMTP recusada pelo Gmail: {exc}") from exc
        except (
            smtplib.SMTPServerDisconnected,
            smtplib.SMTPConnectError,
            TimeoutError,
            ConnectionError,
            OSError,
        ) as exc:
            raise SenderNetworkError(f"Falha de rede no disparo SMTP: {exc}") from exc
        except smtplib.SMTPException as exc:
            raise SenderError(f"Falha SMTP ao enviar candidatura direta: {exc}") from exc
