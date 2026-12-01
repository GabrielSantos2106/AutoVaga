"""Extrator e higienizador de links de vagas a partir de e-mails HTML (LinkedIn, Indeed, Glassdoor, Gupy...).

Analisa o conteúdo RFC 2822 de alertas de vagas, limpa URLs de rastreamento quando
possível (ex: canônicos `/jobs/view/<id>/` do LinkedIn) e descarta links de rodapé,
redes sociais, políticas de privacidade e descadastramento.
"""

from __future__ import annotations

import email
import email.policy
import re
from dataclasses import asdict, dataclass
from email.message import EmailMessage
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import BeautifulSoup

from src.reader import clean_html_to_text

_LINKEDIN_JOB_ID_RE = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(\d+)", flags=re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")

# Palavras em texto de âncora ou caminho da URL que indicam rodapé/configuração e não vaga
_NOISE_URL_PATTERNS = re.compile(
    r"(?:unsubscribe|optout|descadastrar|privacy|privacidade|terms|termos|"
    r"help\.|support\.|/help|/settings|/preferences|/notifications|alert_settings|"
    r"play\.google\.com|apps\.apple\.com|itunes\.apple\.com|"
    r"facebook\.com|instagram\.com|twitter\.com|x\.com|youtube\.com|tiktok\.com|"
    r"mailto:|tel:|javascript:)",
    flags=re.IGNORECASE,
)

_NOISE_ANCHOR_RE = re.compile(
    r"^(?:cancelar\s+inscri[cç][aã]o|descadastrar|unsubscribe|gerenciar\s+alertas?|"
    r"manage\s+alerts?|configura[cç][oõ]es|settings|ajuda|help|privacidade|privacy|"
    r"termos|ver\s+no\s+navegador|view\s+in\s+browser|baixe\s+o\s+app|linkedin|glassdoor|indeed)$",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class ExtractedJobLink:
    """Link individual de vaga extraído de dentro de um e-mail de alerta."""

    title: str
    url: str
    platform: str
    is_direct_job: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExtractedEmailJobs:
    """Pacote completo extraído de um e-mail sinalizado."""

    message_id: str
    subject: str
    sender: str
    date: str
    jobs: list[ExtractedJobLink]
    text_preview: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "subject": self.subject,
            "sender": self.sender,
            "date": self.date,
            "jobs_count": len(self.jobs),
            "jobs": [j.to_dict() for j in self.jobs],
            "text_preview": self.text_preview,
        }


def canonicalize_job_url(raw_url: str) -> tuple[str, str, bool]:
    """Normaliza URLs de plataformas conhecidas e indica se é link direto de uma vaga.

    Returns:
        Tupla `(clean_url, platform_name, is_direct_job)`.
    """
    url = raw_url.strip()

    # Desembrulha redirecionamentos que trazem a URL real em query string (ex: url=https%3A...)
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    for key in ("url", "dest", "redirect", "target", "u"):
        if key in qs and qs[key]:
            candidate = unquote(qs[key][0]).strip()
            if candidate.startswith(("http://", "https://")):
                url = candidate
                parsed = urlparse(url)
                break

    host = parsed.netloc.lower()

    # LinkedIn: converte qualquer link de tracking com /jobs/view/<id> em URL limpa direta!
    li_match = _LINKEDIN_JOB_ID_RE.search(url)
    if li_match:
        job_id = li_match.group(1)
        return f"https://www.linkedin.com/jobs/view/{job_id}/", "linkedin", True

    if "linkedin.com" in host:
        is_job_search = "/jobs/" in parsed.path.lower()
        clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        return clean, "linkedin", is_job_search

    if "indeed." in host:
        is_direct = any(
            token in url.lower()
            for token in ("viewjob", "/rc/clk", "/pagead/clk", "jk=", "/clk/")
        )
        return url, "indeed", is_direct

    if "glassdoor." in host:
        is_direct = any(
            token in url.lower()
            for token in ("job-listing", "joblisting", "jl=", "/partner/joblisting", "/ls/click")
        )
        return url, "glassdoor", is_direct

    if "gupy.io" in host or "gupy.com.br" in host:
        is_direct = "/jobs/" in parsed.path.lower() or "/job/" in parsed.path.lower()
        return url, "gupy", is_direct

    for name in ("catho", "infojobs", "vagas.com", "solides", "programathor", "geekhunter", "ciee", "nube"):
        if name in host:
            return url, name, True

    return url, host or "web", False


def extract_jobs_from_rfc2822(message_id: str, raw_bytes: bytes) -> ExtractedEmailJobs:
    """Extrai links de vagas, títulos e resumo textual de bytes RFC 2822."""
    mime_msg: EmailMessage = email.message_from_bytes(  # type: ignore[assignment]
        raw_bytes,
        policy=email.policy.default,
    )

    subject = str(mime_msg.get("Subject", "")).strip()
    sender = str(mime_msg.get("From", "")).strip()
    date = str(mime_msg.get("Date", "")).strip()

    html_chunks: list[str] = []
    plain_chunks: list[str] = []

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
        if ctype == "text/html":
            html_chunks.append(content)
        elif ctype == "text/plain":
            plain_chunks.append(content)

    combined_html = "\n".join(html_chunks)
    jobs_by_url: dict[str, ExtractedJobLink] = {}

    if combined_html.strip():
        soup = BeautifulSoup(combined_html, "html.parser")
        for anchor in soup.find_all("a", href=True):
            raw_href = str(anchor.get("href", "")).strip()
            if not raw_href.startswith(("http://", "https://")):
                continue
            if _NOISE_URL_PATTERNS.search(raw_href):
                continue

            anchor_text = _WHITESPACE_RE.sub(" ", anchor.get_text(" ", strip=True)).strip()
            if anchor_text and _NOISE_ANCHOR_RE.match(anchor_text):
                continue

            clean_url, platform, is_direct = canonicalize_job_url(raw_href)
            if _NOISE_URL_PATTERNS.search(clean_url):
                continue

            # Quando o mesmo link aparece mais de uma vez (ex: imagem + título da vaga),
            # mantemos o texto mais descritivo.
            existing = jobs_by_url.get(clean_url)
            candidate_title = anchor_text or "Abrir vaga"
            if existing is None or (
                len(candidate_title) > len(existing.title)
                and existing.title in {"Abrir vaga", "Visualizar vaga", "Ver vaga", "Candidate-se"}
            ) or (len(candidate_title) > len(existing.title) and len(existing.title) < 12):
                jobs_by_url[clean_url] = ExtractedJobLink(
                    title=candidate_title[:180],
                    url=clean_url,
                    platform=platform,
                    is_direct_job=is_direct,
                )

    # Ordena priorizando links diretos de vagas com título descritivo
    sorted_jobs = sorted(
        jobs_by_url.values(),
        key=lambda item: (not item.is_direct_job, len(item.title) < 8),
    )

    clean_text = (
        clean_html_to_text(combined_html)
        if combined_html.strip()
        else _WHITESPACE_RE.sub(" ", " ".join(plain_chunks)).strip()
    )

    return ExtractedEmailJobs(
        message_id=message_id,
        subject=subject,
        sender=sender,
        date=date,
        jobs=sorted_jobs[:25],
        text_preview=clean_text[:1500],
    )
