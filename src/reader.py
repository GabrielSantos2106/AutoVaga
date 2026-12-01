"""Módulo de leitura e decodificação de mensagens da Gmail API.

Executa buscas na caixa de entrada (`in:inbox is:unread`), suporta verificação
prévia de `message_id` antes da inspeção do corpo (idempotência econômica),
decodifica estruturas MIME multipart/RFC 2822 e extrai texto limpo de HTML.
"""

from __future__ import annotations

import base64
import binascii
import email
import email.policy
import logging
import os
import re
from dataclasses import dataclass, field
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parseaddr
from typing import TYPE_CHECKING, Any, Callable, Collection, Sequence

from bs4 import BeautifulSoup
try:
    from google.auth.exceptions import TransportError
    from googleapiclient.errors import HttpError
except ImportError:  # Permite rodar em modo IMAP/SMTP sem pacotes Google Cloud instalados
    class TransportError(Exception):  # type: ignore[no-redef]
        """Fallback quando google-auth não está instalado."""

    class HttpError(Exception):  # type: ignore[no-redef]
        """Fallback quando google-api-python-client não está instalado."""
        resp = None

if TYPE_CHECKING:
    from googleapiclient.discovery import Resource

logger = logging.getLogger(__name__)

DEFAULT_SEARCH_QUERY = "in:inbox is:unread"
DEFAULT_MAX_RESULTS = 20

_WHITESPACE_RE = re.compile(r"\s+")
_IGNORED_HTML_TAGS = ("script", "style", "head", "noscript", "template", "svg")


class ReaderError(Exception):
    """Exceção base para falhas na leitura ou parsing de mensagens do Gmail."""


class ReaderNetworkError(ReaderError):
    """Exceção para falhas transitórias de rede ou indisponibilidade temporária da API."""


@dataclass(frozen=True)
class MessageSummary:
    """Resumo leve retornado pela listagem inicial (sem download do corpo)."""

    message_id: str
    thread_id: str | None = None


@dataclass(frozen=True)
class EmailMessageData:
    """Dados estruturados e normalizados extraídos de um e-mail."""

    message_id: str
    thread_id: str | None
    sender: str
    sender_email: str
    reply_to_email: str | None
    subject: str
    body_text: str
    snippet: str = ""
    rfc_message_id: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    label_ids: tuple[str, ...] = ()

    @property
    def effective_reply_email(self) -> str:
        """Retorna o endereço prioritário para resposta (`Reply-To` ou `From`)."""
        return self.reply_to_email or self.sender_email


def clean_html_to_text(raw_html: str) -> str:
    """Remove tags HTML, scripts e estilos, retornando texto plano normalizado."""
    if not raw_html or not raw_html.strip():
        return ""

    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(_IGNORED_HTML_TAGS):
        tag.decompose()

    extracted = soup.get_text(separator=" ", strip=True)
    return _WHITESPACE_RE.sub(" ", extracted).strip()


def _decode_rfc2047_header(raw_value: str | None) -> str:
    """Decodifica cabeçalhos codificados em RFC 2047 (ex: `=?UTF-8?B?...?=`) de forma defensiva."""
    if not raw_value:
        return ""
    try:
        return str(make_header(decode_header(raw_value))).strip()
    except Exception:
        return raw_value.strip()


def _extract_email_address(header_value: str | None) -> str:
    """Extrai apenas o endereço de e-mail em minúsculas a partir de um cabeçalho `From`/`Reply-To`."""
    if not header_value:
        return ""
    _, addr = parseaddr(header_value)
    return addr.strip().lower()


def _decode_base64url(data: str | None, charset: str = "utf-8") -> str:
    """Decodifica payloads `base64url` da Gmail API com fallback resiliente de charset."""
    if not data:
        return ""
    try:
        padded = data + "=" * (-len(data) % 4)
        raw_bytes = base64.urlsafe_b64decode(padded)
    except (binascii.Error, ValueError) as exc:
        logger.warning("Falha ao decodificar bloco base64url: %s", exc)
        return ""

    for encoding in (charset, "utf-8", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _extract_charset_from_headers(part_headers: list[dict[str, Any]]) -> str:
    """Identifica o charset declarado no cabeçalho `Content-Type` de uma parte MIME."""
    for item in part_headers:
        if str(item.get("name", "")).lower() == "content-type":
            value = str(item.get("value", ""))
            match = re.search(r'charset=["\']?([\w\-]+)["\']?', value, flags=re.IGNORECASE)
            if match:
                return match.group(1)
    return "utf-8"


class GmailReader:
    """Leitor de mensagens não lidas via Gmail API v1."""

    def __init__(
        self,
        service: Resource,
        search_query: str | None = None,
        max_results: int | None = None,
        user_id: str = "me",
    ) -> None:
        """Inicializa o leitor com o cliente autenticado da Gmail API.

        Args:
            service: Instância `Resource` retornada por `auth.get_gmail_service()`.
            search_query: Query de filtragem no Gmail (padrão: `in:inbox is:unread`).
            max_results: Limite máximo de mensagens listadas por ciclo.
            user_id: Identificador do usuário na Gmail API (padrão: `'me'`).
        """
        self.service = service
        self.user_id = user_id
        self.search_query: str = (
            search_query
            or os.getenv("GMAIL_SEARCH_QUERY")
            or DEFAULT_SEARCH_QUERY
        ).strip()

        if max_results is not None:
            resolved_max = max_results
        else:
            raw_max = os.getenv("GMAIL_MAX_RESULTS", str(DEFAULT_MAX_RESULTS))
            try:
                resolved_max = int(raw_max)
            except ValueError:
                resolved_max = DEFAULT_MAX_RESULTS

        self.max_results: int = max(1, resolved_max)

    def list_unread_summaries(self) -> list[MessageSummary]:
        """Lista apenas os IDs das mensagens que atendem à query configurada.

        Essa etapa leve permite validar no SQLite se o `message_id` já foi
        processado antes de realizar o download completo do conteúdo da mensagem.

        Returns:
            Lista de `MessageSummary` contendo `message_id` e `thread_id`.

        Raises:
            ReaderNetworkError: Em falhas de conexão ou erros HTTP 5xx/429.
            ReaderError: Para demais erros da Gmail API.
        """
        summaries: list[MessageSummary] = []
        page_token: str | None = None

        try:
            while len(summaries) < self.max_results:
                batch_size = min(100, self.max_results - len(summaries))
                request = (
                    self.service.users()
                    .messages()
                    .list(
                        userId=self.user_id,
                        q=self.search_query,
                        maxResults=batch_size,
                        pageToken=page_token,
                    )
                )
                response: dict[str, Any] = request.execute()

                raw_messages: list[dict[str, Any]] = response.get("messages", [])
                for item in raw_messages:
                    msg_id = str(item.get("id", "")).strip()
                    if msg_id:
                        thread_id = item.get("threadId")
                        summaries.append(
                            MessageSummary(
                                message_id=msg_id,
                                thread_id=str(thread_id) if thread_id else None,
                            )
                        )

                page_token = response.get("nextPageToken")
                if not page_token or not raw_messages:
                    break

            logger.info(
                "Busca concluída (query='%s'): %d mensagem(ns) encontrada(s).",
                self.search_query,
                len(summaries),
            )
            return summaries
        except (TransportError, TimeoutError, ConnectionError, OSError) as exc:
            logger.error("Erro de rede ao listar mensagens no Gmail: %s", exc)
            raise ReaderNetworkError(f"Falha de rede na listagem do Gmail: {exc}") from exc
        except HttpError as exc:
            self._handle_http_error(exc, context="listar mensagens")
            raise  # pragma: no cover

    def get_message_details(self, message_id: str) -> EmailMessageData:
        """Busca e decodifica cabeçalhos e corpo limpo de uma mensagem específica.

        Args:
            message_id: Identificador único da mensagem no Gmail.

        Returns:
            Objeto `EmailMessageData` pronto para avaliação pelo `filter.py`.
        """
        clean_id = message_id.strip()
        if not clean_id:
            raise ValueError("O parâmetro 'message_id' não pode ser vazio.")

        try:
            response: dict[str, Any] = (
                self.service.users()
                .messages()
                .get(userId=self.user_id, id=clean_id, format="full")
                .execute()
            )
        except (TransportError, TimeoutError, ConnectionError, OSError) as exc:
            logger.error("Erro de rede ao obter mensagem '%s': %s", clean_id, exc)
            raise ReaderNetworkError(
                f"Falha de rede ao buscar detalhes da mensagem '{clean_id}': {exc}"
            ) from exc
        except HttpError as exc:
            self._handle_http_error(exc, context=f"obter mensagem '{clean_id}'")
            raise  # pragma: no cover

        return self._parse_full_payload(response)

    def fetch_unprocessed_messages(
        self,
        is_processed_fn: Callable[[str], bool] | None = None,
        skip_ids: Collection[str] | None = None,
    ) -> list[EmailMessageData]:
        """Lista mensagens não lidas, descarta IDs já no histórico e extrai apenas as inéditas.

        Args:
            is_processed_fn: Função de callback (ex: `db.is_message_processed`) consultada
                antes de baixar o corpo da mensagem.
            skip_ids: Conjunto opcional de `message_id`s a ignorar diretamente em memória.

        Returns:
            Lista de `EmailMessageData` contendo apenas mensagens ainda não processadas.
        """
        summaries = self.list_unread_summaries()
        skip_set = set(skip_ids) if skip_ids else set()
        results: list[EmailMessageData] = []

        for summary in summaries:
            msg_id = summary.message_id
            if msg_id in skip_set or (is_processed_fn is not None and is_processed_fn(msg_id)):
                logger.debug(
                    "Mensagem '%s' já consta no histórico; download do corpo ignorado.",
                    msg_id,
                )
                continue

            details = self.get_message_details(msg_id)
            results.append(details)

        return results

    def mark_as_read(self, message_id: str) -> None:
        """Remove a label `UNREAD` da mensagem após processamento concluído."""
        clean_id = message_id.strip()
        if not clean_id:
            raise ValueError("O parâmetro 'message_id' não pode ser vazio.")

        try:
            self.service.users().messages().modify(
                userId=self.user_id,
                id=clean_id,
                body={"removeLabelIds": ["UNREAD"]},
            ).execute()
            logger.debug("Label UNREAD removida da mensagem '%s'.", clean_id)
        except (TransportError, TimeoutError, ConnectionError, OSError) as exc:
            logger.error("Erro de rede ao remover UNREAD de '%s': %s", clean_id, exc)
            raise ReaderNetworkError(
                f"Falha de rede ao marcar '{clean_id}' como lida: {exc}"
            ) from exc
        except HttpError as exc:
            self._handle_http_error(exc, context=f"remover label UNREAD de '{clean_id}'")

    def get_or_create_label(self, label_name: str) -> str:
        """Retorna o ID de uma label do Gmail, criando-a caso ainda não exista.

        Labels aninhadas usam `/` no nome (ex: `AutoVaga/Vagas`). O resultado é
        mantido em cache na instância para evitar chamadas repetidas à API.
        """
        clean_name = label_name.strip()
        if not clean_name:
            raise ValueError("O nome da label não pode ser vazio.")

        cache: dict[str, str] = self.__dict__.setdefault("_label_cache", {})
        if clean_name in cache:
            return cache[clean_name]

        try:
            labels_api = self.service.users().labels()
            response: dict[str, Any] = labels_api.list(userId=self.user_id).execute()
            for label in response.get("labels", []):
                if str(label.get("name", "")).lower() == clean_name.lower():
                    cache[clean_name] = str(label["id"])
                    return cache[clean_name]

            created: dict[str, Any] = labels_api.create(
                userId=self.user_id,
                body={
                    "name": clean_name,
                    "labelListVisibility": "labelShow",
                    "messageListVisibility": "show",
                },
            ).execute()
            cache[clean_name] = str(created["id"])
            logger.info("Label '%s' criada no Gmail.", clean_name)
            return cache[clean_name]
        except (TransportError, TimeoutError, ConnectionError, OSError) as exc:
            raise ReaderNetworkError(
                f"Falha de rede ao obter/criar label '{clean_name}': {exc}"
            ) from exc
        except HttpError as exc:
            self._handle_http_error(exc, context=f"obter/criar label '{clean_name}'")
            raise  # pragma: no cover

    def add_label(self, message_id: str, label_name: str) -> None:
        """Aplica uma label (criando-a se necessário) mantendo a mensagem como não lida."""
        clean_id = message_id.strip()
        if not clean_id:
            raise ValueError("O parâmetro 'message_id' não pode ser vazio.")

        label_id = self.get_or_create_label(label_name)
        try:
            self.service.users().messages().modify(
                userId=self.user_id,
                id=clean_id,
                body={"addLabelIds": [label_id]},
            ).execute()
            logger.debug("Label '%s' aplicada à mensagem '%s'.", label_name, clean_id)
        except (TransportError, TimeoutError, ConnectionError, OSError) as exc:
            raise ReaderNetworkError(
                f"Falha de rede ao aplicar label em '{clean_id}': {exc}"
            ) from exc
        except HttpError as exc:
            self._handle_http_error(exc, context=f"aplicar label em '{clean_id}'")

    @classmethod
    def parse_raw_rfc2822(
        cls,
        message_id: str,
        raw_base64url: str,
        thread_id: str | None = None,
        snippet: str = "",
        label_ids: Sequence[str] | tuple[str, ...] = (),
    ) -> EmailMessageData:
        """Decodifica uma mensagem bruta RFC 2822 (`format='raw'`) usando o módulo nativo `email`."""
        padded = raw_base64url + "=" * (-len(raw_base64url) % 4)
        raw_bytes = base64.urlsafe_b64decode(padded)
        mime_msg: EmailMessage = email.message_from_bytes(
            raw_bytes,
            policy=email.policy.default,
        )

        headers_map: dict[str, str] = {
            key.lower(): str(val).strip() for key, val in mime_msg.items()
        }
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
                content = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else ""

            if not isinstance(content, str):
                continue
            if ctype == "text/plain":
                plain_parts.append(content)
            elif ctype == "text/html":
                html_parts.append(content)

        body_text = cls._consolidate_body(plain_parts, html_parts, fallback=snippet)
        reply_addr = _extract_email_address(reply_to_raw) or None

        return EmailMessageData(
            message_id=message_id,
            thread_id=thread_id,
            sender=sender_raw,
            sender_email=_extract_email_address(sender_raw),
            reply_to_email=reply_addr,
            subject=subject,
            body_text=body_text,
            snippet=snippet,
            rfc_message_id=rfc_msg_id,
            headers=headers_map,
            label_ids=tuple(label_ids),
        )

    def _parse_full_payload(self, api_message: dict[str, Any]) -> EmailMessageData:
        """Extrai cabeçalhos e percorre recursivamente partes MIME de um payload `format='full'`."""
        msg_id = str(api_message.get("id", "")).strip()
        thread_id_raw = api_message.get("threadId")
        thread_id = str(thread_id_raw) if thread_id_raw else None
        snippet = str(api_message.get("snippet", "")).strip()
        label_ids = tuple(str(lbl) for lbl in api_message.get("labelIds", []))

        payload: dict[str, Any] = api_message.get("payload", {}) or {}
        raw_headers: list[dict[str, Any]] = payload.get("headers", []) or []

        headers_map: dict[str, str] = {}
        for item in raw_headers:
            name = str(item.get("name", "")).strip().lower()
            value = _decode_rfc2047_header(str(item.get("value", "")))
            if name and name not in headers_map:
                headers_map[name] = value

        sender_raw = headers_map.get("from", "")
        reply_to_raw = headers_map.get("reply-to")
        subject = headers_map.get("subject", "")
        rfc_msg_id = headers_map.get("message-id")

        plain_parts: list[str] = []
        html_parts: list[str] = []
        self._walk_mime_parts(payload, plain_parts, html_parts)

        body_text = self._consolidate_body(plain_parts, html_parts, fallback=snippet)
        reply_addr = _extract_email_address(reply_to_raw) or None

        return EmailMessageData(
            message_id=msg_id,
            thread_id=thread_id,
            sender=sender_raw,
            sender_email=_extract_email_address(sender_raw),
            reply_to_email=reply_addr,
            subject=subject,
            body_text=body_text,
            snippet=snippet,
            rfc_message_id=rfc_msg_id,
            headers=headers_map,
            label_ids=label_ids,
        )

    def _walk_mime_parts(
        self,
        part: dict[str, Any],
        plain_parts: list[str],
        html_parts: list[str],
    ) -> None:
        """Percorre recursivamente a árvore MIME ignorando anexos binários."""
        mime_type = str(part.get("mimeType", "")).lower()
        filename = str(part.get("filename", "")).strip()
        body: dict[str, Any] = part.get("body", {}) or {}

        # Ignora partes que são anexos explícitos com arquivo associado
        if filename and body.get("attachmentId"):
            return

        subparts: list[dict[str, Any]] = part.get("parts", []) or []
        if subparts:
            for subpart in subparts:
                self._walk_mime_parts(subpart, plain_parts, html_parts)
            return

        encoded_data = body.get("data")
        if not encoded_data:
            return

        charset = _extract_charset_from_headers(part.get("headers", []) or [])
        decoded_text = _decode_base64url(str(encoded_data), charset=charset)
        if not decoded_text:
            return

        if mime_type == "text/plain":
            plain_parts.append(decoded_text)
        elif mime_type == "text/html":
            html_parts.append(decoded_text)

    @staticmethod
    def _consolidate_body(
        plain_parts: list[str],
        html_parts: list[str],
        fallback: str = "",
    ) -> str:
        """Combina e limpa texto plano e HTML, evitando perda em e-mails apenas HTML."""
        clean_plain = _WHITESPACE_RE.sub(" ", " ".join(plain_parts)).strip()
        clean_html = clean_html_to_text(" ".join(html_parts))

        if clean_plain and clean_html:
            # Alguns sistemas de RH enviam um stub curto em text/plain ("Visualize no navegador")
            # enquanto o texto real da vaga está no bloco text/html.
            if len(clean_plain) < 40 and len(clean_html) > len(clean_plain) * 2:
                return clean_html
            return clean_plain

        if clean_plain:
            return clean_plain
        if clean_html:
            return clean_html
        return _WHITESPACE_RE.sub(" ", fallback).strip()

    @staticmethod
    def _handle_http_error(exc: HttpError, context: str) -> None:
        """Classifica `HttpError` entre erro transitório (rede/rate-limit) e erro permanente."""
        status_code = getattr(exc.resp, "status", None)
        if status_code in {429, 500, 502, 503, 504}:
            logger.warning(
                "Erro HTTP transitório (%s) ao %s: %s",
                status_code,
                context,
                exc,
            )
            raise ReaderNetworkError(
                f"Serviço Gmail temporariamente indisponível (HTTP {status_code}) ao {context}."
            ) from exc

        logger.error("Erro HTTP (%s) ao %s: %s", status_code, context, exc)
        raise ReaderError(f"Erro da Gmail API (HTTP {status_code}) ao {context}: {exc}") from exc
