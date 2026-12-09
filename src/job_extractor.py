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
_INFOJOBS_DATE_PREFIX_RE = re.compile(
    r"^\d{1,2}\s+de\s+[a-zç]{3,9}\.?\s+\d+\s+",
    flags=re.IGNORECASE,
)

# Palavras em texto de âncora ou caminho da URL que indicam rodapé/configuração e não vaga
_NOISE_URL_PATTERNS = re.compile(
    r"(?:unsubscribe|optout|descadastrar|privacy|privacidade|terms|termos|"
    r"help\.|support\.|/help|/settings|/preferences|/notifications|alert_settings|"
    r"play\.google\.com|apps\.apple\.com|itunes\.apple\.com|apps\.microsoft\.com|"
    r"facebook\.com|instagram\.com|twitter\.com|x\.com|youtube\.com|tiktok\.com|"
    r"linkedin\.com/(?:comm/)?(?:feed|messaging|mynetwork|notifications|learning|premium|in/|company/|jobs/alerts|jobs/search-results)|"
    r"destino=%2fdefault\.aspx|/default\.aspx|"
    r"mailto:|tel:|javascript:)",
    flags=re.IGNORECASE,
)

# Textos genéricos de botões/CTAs ou rodapés que nunca representam o nome real de uma vaga
_NOISE_ANCHOR_RE = re.compile(
    r"^(?:cancelar\s+inscri[cç][aã]o|descadastrar|unsubscribe|gerenciar\s+alertas?|"
    r"gerenciar\s+recomenda[cç][oõ]es|ver\s+todas?\s+as\s+vagas|ver\s+mais\s+vagas|see\s+all\s+jobs|"
    r"manage\s+alerts?|configura[cç][oõ]es|settings|ajuda|help|privacidade|privacy|"
    r"termos|ver\s+no\s+navegador|view\s+in\s+browser|baixe\s+o\s+app|linkedin|glassdoor|indeed|infojobs|"
    r"ver\s+vaga|abrir\s+vaga|visualizar\s+vaga|detalhes\s+da\s+vaga|ver\s+detalhes|ver\s+oferta|"
    r"candidate-?se|candidatar-?se|saiba\s+mais|aplicar|aplicar\s+agora|apply|apply\s+now|"
    r"view\s+job|see\s+job|open\s+job|learn\s+more|clique\s+aqui)$",
    flags=re.IGNORECASE,
)

# Termos genéricos de triagem de e-mail que NÃO indicam a área da vaga isoladamente
_GENERIC_TRIAGE_TERMS: frozenset[str] = frozenset(
    {
        "vaga",
        "vagas",
        "oportunidade",
        "oportunidades",
        "recrutamento",
        "recrutador",
        "processo seletivo",
        "entrevista",
        "candidatura",
        "currículo",
        "curriculo",
        "contratação",
        "contratando",
        "estágio",
        "estagio",
        "estagiário",
        "estagiario",
        "trainee",
        "jovem aprendiz",
        "júnior",
        "junior",
        "pleno",
        "sênior",
        "senior",
        "job",
        "jobs",
        "opportunity",
        "opportunities",
        "hiring",
        "position",
        "recruiter",
        "recruitment",
        "interview",
        "internship",
        "intern",
        "suporte",
    }
)

# Sinais positivos fortes da área de TI / Desenvolvimento / Infra / Segurança
_TECH_TITLE_PATTERNS = re.compile(
    r"(?:\b(?:ti|t\.i\.|it|qa|ia|ai|noc|soc|siem|edr|sre|aws|gcp|azure|cloud|linux|unix|"
    r"devops|devsecops|secops|csirt|python|java|javascript|typescript|node\.?js|react|angular|"
    r"golang|rust|c\#|\.net|php|sql|postgres|mysql|mongodb|docker|kubernetes|k8s|terraform|"
    r"ansible|git|api|backend|back-end|frontend|front-end|fullstack|full-stack|sysadmin|"
    r"help\s*desk|service\s*desk|it\s+support|tech\s+support|technical\s+support|"
    r"application\s+support|software|developer|engineer|infosec|cybersecurity|pentest|"
    r"cyber|redes|network|firewall|vmware|citrix|active\s+directory|windows\s+server|"
    r"asp\s+cl[áa]ssico|dados|bi|etl)\b|"
    r"desenvolvedor|programador|engenharia\s+de\s+software|engenheir[oa](?:\(a\))?\s+de\s+software|"
    r"analista\s+de\s+sistemas|administrador\s+de\s+sistemas|analista\s+de\s+ti|"
    r"t[ée]cnico\s+de\s+ti|t[ée]cnico\s+de\s+inform[áa]tica|assistente\s+de\s+ti|"
    r"est[áa]gio\s+em\s+(?:ti|desenvolvimento|tecnologia|sistemas|infraestrutura|seguran[çc]a|dados|suporte)|"
    r"tecnologia\s+da\s+informa[çc][ãa]o|seguran[çc]a\s+da\s+informa[çc][ãa]o|ciberseguran[çc]a|"
    r"suporte\s+t[ée]cnico|analista\s+de\s+suporte|infraestrutura|banco\s+de\s+dados|"
    r"qualidade\s*\(?qa\)?|analista\s+de\s+testes|automa[çc][ãa]o\s+de\s+testes|"
    r"analista\s+de\s+requisitos|incident\s+response)",
    flags=re.IGNORECASE,
)

# Áreas claramente fora de TI que costumam aparecer em digests genéricos (InfoJobs/Indeed)
_NON_TECH_TITLE_PATTERNS = re.compile(
    r"(?:\b(?:fiscal|cont[áa]bil|contabilidade|financeir[oa]|tesouraria|faturamento|"
    r"advogad[oa]|jur[íi]dic[oa]|trabalhista|tribut[áa]ri[oa]|"
    r"gin[áa]stica|educa[çc][ãa]o\s+f[íi]sica|pilates|personal\s+trainer|"
    r"odontol[óo]gic[oa]|cl[íi]nica|enfermeir[oa]|enfermagem|m[ée]dic[oa]|farmac[êe]utic[oa]|"
    r"fisioterap\w*|nutricion\w*|psic[óo]log\w*|veterin[áa]ri[oa]|"
    r"customer\s+care|customer\s+success|experi[êe]ncia\s+do\s+cliente|atendimento\s+ao\s+cliente|"
    r"telemarketing|call\s+center|sac|vendas|vendedor\w*|comercial|representante\s+comercial|"
    r"sourcing|compras|comprador\w*|suprimentos|log[íi]stica|motorista|entregador|"
    r"recepcionista|secret[áa]ri[oa]|recursos\s+humanos|departamento\s+pessoal|"
    r"almoxarifado|operador\s+de\s+produ[çc][ãa]o|auxiliar\s+administrativo|"
    r"controle\s+de\s+qualidade|credenciamento)\b)",
    flags=re.IGNORECASE,
)


def is_job_title_relevant(
    title: str,
    keywords_interest: tuple[str, ...] | list[str] | None = None,
) -> bool:
    """Verifica se o título de uma vaga individual tem aderência real à área de TI/perfil.

    Descarta títulos genéricos/CTAs, exige aderência a termos técnicos (padrão ou configurados
    pelo usuário) e bloqueia áreas não relacionadas que chegam em e-mails de resumo.
    """
    clean = _WHITESPACE_RE.sub(" ", (title or "")).strip()
    if len(clean) < 5 or _NOISE_ANCHOR_RE.match(clean):
        return False

    has_strong_tech = bool(_TECH_TITLE_PATTERNS.search(clean))
    if not has_strong_tech and keywords_interest:
        lower_title = clean.lower()
        for kw in keywords_interest:
            term = kw.strip().lower()
            if not term or term in _GENERIC_TRIAGE_TERMS or len(term) < 3:
                continue
            if re.search(rf"\b{re.escape(term)}\b", lower_title):
                has_strong_tech = True
                break

    if not has_strong_tech:
        return False

    # Se citar área não-TI (ex: Analista Fiscal, Controle de Qualidade industrial),
    # só passa se também houver sinal técnico inequívoco.
    if _NON_TECH_TITLE_PATTERNS.search(clean):
        unambiguous = re.search(
            r"\b(?:software|python|java|devops|devsecops|ciberseguran[çc]a|"
            r"seguran[çc]a\s+da\s+informa[çc][ãa]o|infraestrutura|cloud|aws|linux|"
            r"noc|soc|service\s*desk|help\s*desk|desenvolvedor|programador|"
            r"analista\s+de\s+sistemas|analista\s+de\s+ti|t[ée]cnico\s+de\s+ti|qa)\b",
            clean,
            flags=re.IGNORECASE,
        )
        if not unambiguous:
            return False

    return True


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

    # Desembrulha redirecionamentos que trazem a URL real em query string (ex: url=https%3A..., destino=https%3A...)
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    for key in ("url", "dest", "destino", "redirect", "target", "u"):
        if key in qs and qs[key]:
            candidate = unquote(qs[key][0]).strip()
            if candidate.startswith(("http://", "https://")):
                url = candidate
                parsed = urlparse(url)
                break

    host = parsed.netloc.lower()

    # LinkedIn: apenas /jobs/view/<id>/ é link direto de uma vaga real
    li_match = _LINKEDIN_JOB_ID_RE.search(url)
    if li_match:
        job_id = li_match.group(1)
        return f"https://www.linkedin.com/jobs/view/{job_id}/", "linkedin", True

    if "linkedin.com" in host:
        clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        return clean, "linkedin", False

    if "indeed." in host:
        is_direct = any(
            token in url.lower()
            for token in ("viewjob", "/rc/clk", "/pagead/clk", "jk=", "/clk/")
        )
        qs_indeed = parse_qs(parsed.query)
        jk_values = qs_indeed.get("jk") or qs_indeed.get("vjk")
        if is_direct and jk_values and jk_values[0].strip():
            jk = jk_values[0].strip()
            return f"https://{host}/viewjob?jk={jk}", "indeed", True
        return url, "indeed", is_direct

    if "glassdoor." in host:
        is_direct = any(
            token in url.lower()
            for token in ("job-listing", "joblisting", "jl=", "/partner/joblisting", "/ls/click")
        )
        return url, "glassdoor", is_direct

    if "gupy.io" in host or "gupy.com.br" in host:
        is_direct = "/jobs/" in parsed.path.lower() or "/job/" in parsed.path.lower()
        clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" if is_direct else url
        return clean, "gupy", is_direct

    if "infojobs" in host:
        lower_path = parsed.path.lower()
        has_vaga_path = "/vaga-de-" in lower_path
        has_idvaga = "idvaga=" in parsed.query.lower()
        is_direct = has_vaga_path or has_idvaga
        if has_vaga_path:
            clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            return clean, "infojobs", True
        return url, "infojobs", is_direct

    for name in ("catho", "vagas.com", "solides", "programathor", "geekhunter", "ciee", "nube"):
        if name in host:
            is_direct = len(parsed.path.strip("/")) > 2
            return url, name, is_direct

    return url, host or "web", False


def extract_jobs_from_rfc2822(
    message_id: str,
    raw_bytes: bytes,
    keywords_interest: tuple[str, ...] | list[str] | None = None,
    only_relevant: bool = True,
) -> ExtractedEmailJobs:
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
            # Descarta âncoras vazias (ex: imagens/logos) ou botões genéricos ("VER VAGA", "Abrir vaga")
            if not anchor_text or len(anchor_text) < 5 or _NOISE_ANCHOR_RE.match(anchor_text):
                continue

            clean_url, platform, is_direct = canonicalize_job_url(raw_href)
            if _NOISE_URL_PATTERNS.search(clean_url):
                continue

            candidate_title = anchor_text
            if platform == "infojobs":
                candidate_title = _INFOJOBS_DATE_PREFIX_RE.sub("", candidate_title).strip()
                if len(candidate_title) < 5 or _NOISE_ANCHOR_RE.match(candidate_title):
                    continue

            if only_relevant and not is_job_title_relevant(candidate_title, keywords_interest):
                continue

            # Quando o mesmo link aparece mais de uma vez, mantemos o texto mais descritivo.
            existing = jobs_by_url.get(clean_url)
            if existing is None or len(candidate_title) > len(existing.title):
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
