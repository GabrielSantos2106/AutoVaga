"""Módulo de filtragem heurística e validação de propostas profissionais.

Aplica expressões regulares compiladas, normalização de acentuação e regras
anti-spam/anti-loop sobre cabeçalhos, remetente, assunto e corpo limpo da mensagem.

Cada mensagem recebe uma de três ações (`FilterAction`):

- `RESPONDER`: contato direto de recrutador/empresa com endereço humano -> envia o currículo.
- `SINALIZAR`: oportunidade real que não deve receber resposta automática (ex: alertas e
  mensagens de LinkedIn, Gupy, Indeed, Catho... enviadas por `noreply`, ou e-mails de
  rejeição/confirmação de candidatura). Recebe uma label no Gmail e continua não lida.
- `IGNORAR`: spam, newsletter, marketing, auto-respostas ou mensagens sem relação com vagas.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from src.reader import EmailMessageData

logger = logging.getLogger(__name__)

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

# Termos que indicam que a mensagem é sobre vagas, mas NÃO deve receber currículo
# automaticamente (rejeições, confirmações de inscrição, convites de teste etc.).
DEFAULT_NO_REPLY_KEYWORDS: tuple[str, ...] = (
    "infelizmente",
    "nao seguiremos",
    "nao daremos continuidade",
    "nao foi selecionado",
    "outro candidato",
    "outros candidatos",
    "candidatura recebida",
    "recebemos sua candidatura",
    "recebemos seu curriculo",
    "obrigado por se candidatar",
    "agradecemos sua candidatura",
    "agradecemos seu interesse",
    "inscricao confirmada",
    "inscricao realizada",
    "candidatura enviada",
    "candidatura efetuada",
    "candidatura concluida",
    "candidatura realizada",
    "sua opiniao e importante",
    "pesquisa de satisfacao",
    "avalie sua experiencia",
    "unfortunately",
    "not moving forward",
    "other candidates",
    "application received",
    "thank you for applying",
    "thanks for applying",
    "your application was sent",
)

# Plataformas de recrutamento / ATS (Brasil e internacionais). Subdomínios são aceitos
# automaticamente (ex: `e.linkedin.com`, `mail.gupy.io`).
DEFAULT_RECRUITING_PLATFORM_DOMAINS: tuple[str, ...] = (
    # Redes profissionais e agregadores
    "linkedin.com",
    "indeed.com",
    "indeed.com.br",
    "indeedemail.com",
    "glassdoor.com",
    "glassdoor.com.br",
    "jooble.org",
    "talent.com",
    "careerjet.com.br",
    "wellfound.com",
    "angel.co",
    "hired.com",
    "dice.com",
    "monster.com",
    "ziprecruiter.com",
    # Plataformas brasileiras de vagas e ATS
    "gupy.io",
    "gupy.com.br",
    "catho.com.br",
    "infojobs.com.br",
    "vagas.com.br",
    "vagas.com",
    "solides.com",
    "solides.com.br",
    "solides.jobs",
    "kenoby.com",
    "pandape.com.br",
    "abler.com.br",
    "recrutei.com.br",
    "inhire.com.br",
    "inhire.app",
    "taqe.com.br",
    "jobconvo.com",
    "99jobs.com",
    "empregos.com.br",
    "bne.com.br",
    "trabalhabrasil.com.br",
    "empregare.com",
    "selecty.com.br",
    "netvagas.com.br",
    # Tecnologia, remoto e freelas
    "programathor.com.br",
    "geekhunter.com.br",
    "revelo.com.br",
    "revelo.com",
    "trampos.co",
    "coodesh.com",
    "remotar.com.br",
    "hipsters.jobs",
    "turing.com",
    "toptal.com",
    "weworkremotely.com",
    "remoteok.com",
    "remoteok.io",
    "workana.com",
    # Estágio e jovem aprendiz
    "ciee.org.br",
    "nube.com.br",
    "ciadetalentos.com",
    "ciadetalentos.com.br",
    "estagiar.com.br",
    "superestagios.com.br",
    "iel.org.br",
    # ATS internacionais usados por empresas que contratam no Brasil
    "greenhouse.io",
    "greenhouse-mail.io",
    "lever.co",
    "hire.lever.co",
    "workable.com",
    "workablemail.com",
    "smartrecruiters.com",
    "myworkday.com",
    "workday.com",
    "bamboohr.com",
    "recruitee.com",
    "teamtailor.com",
    "teamtailor-mail.com",
    "breezy.hr",
    "ashbyhq.com",
    "jobvite.com",
    "icims.com",
    "successfactors.com",
    "successfactors.eu",
    "taleo.net",
    "pinpointhq.com",
    "personio.de",
    "personio.com",
)

# Pontuação mínima para mensagens de plataformas (assunto vale 2, corpo vale 1). Evita
# sinalizar notificações sociais (curtidas, comentários) só porque o menu do e-mail tem "Vagas".
_MIN_PLATFORM_SCORE = 2

# Fora de plataformas de vagas conhecidas, exigimos ao menos 1 termo explícito de contexto
# de recrutamento/carreira para evitar falsos positivos em alertas técnicos ("Google Cloud",
# chamados de "suporte técnico" de operadora, notificações da AWS etc.).
_JOB_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"vagas?|oportunidades?|recrutamento|recrutador(?:a|es|as)?|processos?\s+seletivos?|"
    r"selec(?:ao|oes)|entrevistas?|candidaturas?|curriculos?|contratac(?:ao|oes)|"
    r"contratando|estagios?|estagiari(?:o|a|os|as)|trainees?|jovem\s+aprendiz|"
    r"carreiras?|talentos?|rh|recursos\s+humanos|pretensao\s+salarial|remuneracao|"
    r"clt|freela|freelancer|"
    r"jobs?|opportunit(?:y|ies)|hiring|positions?|roles?|recruiters?|recruitment|"
    r"interviews?|internships?|interns?|resumes?|cv|careers?"
    r")\b",
    flags=re.IGNORECASE,
)

# Padrões fixos de segurança para bloquear caixas sem resposta e daemons de bounce
_SYSTEM_SENDER_RE = re.compile(
    r"(?:^|[._+-])(?:no-?reply|donotreply|do-not-reply|nao-?responda|mailer-daemon|"
    r"postmaster|bounce|autoreply|system|sistema|notifica(?:cao|coes|tions?)|alerts?)(?:$|[._+-@])",
    flags=re.IGNORECASE,
)

_BULK_PRECEDENCE_VALUES = frozenset({"bulk", "list", "junk", "auto_reply"})


class FilterAction(str, Enum):
    """Ação decidida pela triagem para uma mensagem."""

    RESPONDER = "RESPONDER"
    SINALIZAR = "SINALIZAR"
    IGNORAR = "IGNORAR"


@dataclass(frozen=True)
class FilterResult:
    """Resultado detalhado da triagem heurística de um e-mail."""

    action: FilterAction
    reason: str
    matched_positive: tuple[str, ...] = ()
    matched_negative: tuple[str, ...] = ()
    score: int = 0
    platform: str | None = None

    @property
    def is_approved(self) -> bool:
        """`True` somente quando o currículo deve ser enviado automaticamente."""
        return self.action is FilterAction.RESPONDER

    @property
    def should_flag(self) -> bool:
        """`True` quando a mensagem deve receber a label de revisão manual."""
        return self.action is FilterAction.SINALIZAR


def normalize_text(text: str) -> str:
    """Remove acentos/diacríticos e converte para minúsculas para matching resiliente."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.lower()


def _parse_csv_terms(raw_value: str | None, defaults: Sequence[str]) -> list[str]:
    """Lê lista de termos separados por vírgula do `.env` preservando fallback seguro."""
    if raw_value is None:
        return list(defaults)
    terms = [item.strip() for item in raw_value.split(",") if item.strip()]
    return terms or list(defaults)


def _compile_term_pattern(term: str, allow_inflections: bool = True) -> re.Pattern[str]:
    """Compila um termo normalizado em regex com fronteiras de palavra (`\\b`).

    Quando `allow_inflections=True`, aceita flexões comuns de gênero/plural em
    português (ex: `vaga` -> `vagas`, `desenvolvedor` -> `desenvolvedora/es`).
    """
    normalized = normalize_text(term).strip()
    tokens = [re.escape(tok) for tok in normalized.split() if tok]
    if not tokens:
        raise ValueError("Termo de filtro não pode ser vazio.")

    if allow_inflections:
        last = tokens[-1]
        tokens[-1] = f"{last}(?:s|es|a|as)?"

    joined = r"\s+".join(tokens)
    return re.compile(rf"\b{joined}\b", flags=re.IGNORECASE)


def _email_domain(address: str) -> str:
    """Extrai o domínio em minúsculas de um endereço de e-mail."""
    return address.rsplit("@", 1)[-1].strip().lower() if "@" in address else ""


def _normalize_domains(domains: Sequence[str]) -> tuple[str, ...]:
    """Limpa e deduplica domínios (`@gupy.io`, `.gupy.io` e `gupy.io` viram `gupy.io`)."""
    seen: dict[str, None] = {}
    for raw in domains:
        clean = raw.strip().lower().lstrip("@").lstrip(".")
        if clean:
            seen.setdefault(clean, None)
    return tuple(seen)


class ProposalFilter:
    """Motor de regras heurísticas e regex para triagem de propostas de emprego."""

    def __init__(
        self,
        positive_keywords: Sequence[str] | None = None,
        negative_keywords: Sequence[str] | None = None,
        own_email: str | None = None,
        min_positive_matches: int = 1,
        ignore_bulk_headers: bool = True,
        no_reply_keywords: Sequence[str] | None = None,
        platform_domains: Sequence[str] | None = None,
    ) -> None:
        """Configura e pré-compila as expressões regulares de filtragem.

        Args:
            positive_keywords: Termos de interesse profissional. Caso omitido,
                carrega `KEYWORDS_INTEREST` do ambiente ou usa o padrão.
            negative_keywords: Termos negativos/spam. Caso omitido, carrega
                `KEYWORDS_NEGATIVE` do ambiente ou usa o padrão.
            own_email: E-mail da própria conta autenticada para evitar auto-resposta.
            min_positive_matches: Quantidade mínima de termos distintos de interesse
                necessários para aprovar uma mensagem (padrão: 1).
            ignore_bulk_headers: Se `True`, bloqueia newsletters/listas identificadas
                por cabeçalhos RFC (`List-Unsubscribe`, `Precedence: bulk`) quando o
                remetente NÃO é uma plataforma de recrutamento conhecida.
            no_reply_keywords: Termos que impedem o envio automático do currículo e
                transformam a ação em `SINALIZAR` (rejeições, confirmações etc.).
            platform_domains: Domínios de plataformas de recrutamento. Caso omitido,
                usa a lista padrão somada a `RECRUITING_PLATFORM_DOMAINS` do ambiente.
        """
        pos_list = (
            list(positive_keywords)
            if positive_keywords is not None
            else _parse_csv_terms(os.getenv("KEYWORDS_INTEREST"), DEFAULT_POSITIVE_KEYWORDS)
        )
        neg_list = (
            list(negative_keywords)
            if negative_keywords is not None
            else _parse_csv_terms(os.getenv("KEYWORDS_NEGATIVE"), DEFAULT_NEGATIVE_KEYWORDS)
        )
        no_reply_list = (
            list(no_reply_keywords)
            if no_reply_keywords is not None
            else _parse_csv_terms(os.getenv("KEYWORDS_NO_REPLY"), DEFAULT_NO_REPLY_KEYWORDS)
        )
        if platform_domains is not None:
            domains = list(platform_domains)
        else:
            extra = _parse_csv_terms(os.getenv("RECRUITING_PLATFORM_DOMAINS"), ())
            domains = [*DEFAULT_RECRUITING_PLATFORM_DOMAINS, *extra]

        self.own_email: str = (own_email or os.getenv("OWN_EMAIL", "")).strip().lower()
        self.min_positive_matches: int = max(1, min_positive_matches)
        self.ignore_bulk_headers: bool = ignore_bulk_headers
        self.platform_domains: tuple[str, ...] = _normalize_domains(domains)

        self._positive_rules = self._build_rules(pos_list, allow_inflections=True)
        self._negative_rules = self._build_rules(neg_list, allow_inflections=False)
        self._no_reply_rules = self._build_rules(no_reply_list, allow_inflections=False)

    def match_platform(self, address: str) -> str | None:
        """Retorna o domínio da plataforma de recrutamento correspondente ao endereço, se houver."""
        domain = _email_domain(address)
        if not domain:
            return None
        for platform in self.platform_domains:
            if domain == platform or domain.endswith(f".{platform}"):
                return platform
        return None

    def evaluate(self, message: EmailMessageData) -> FilterResult:
        """Classifica um e-mail em `RESPONDER`, `SINALIZAR` ou `IGNORAR`.

        Ordem das camadas:
        1. Proteção contra auto-envio e remetentes sem endereço válido.
        2. Detecção de plataforma de recrutamento pelo `From` (LinkedIn, Gupy, Indeed...).
        3. Bloqueio de auto-respostas RFC e listas de disparo (exceto plataformas).
        4. Palavras negativas/spam (em plataformas, termos de rodapé só contam no assunto).
        5. Pontuação de palavras de interesse no assunto (peso 2) e corpo (peso 1).
        6. Decisão final: plataformas e rejeições/confirmações são sinalizadas; contatos
           diretos com endereço humano recebem o currículo.
        """
        sender_email = message.sender_email
        reply_target = message.effective_reply_email

        # 1. Validação básica e prevenção de loop
        if not reply_target or "@" not in reply_target:
            return self._ignore("Ignorado: remetente sem endereço de e-mail válido.")

        if self.own_email and self.own_email in {sender_email, reply_target}:
            return self._ignore("Ignorado: mensagem enviada pela própria conta autenticada.")

        # 2. Plataforma de recrutamento?
        platform = self.match_platform(sender_email) or self.match_platform(reply_target)

        # 3. Cabeçalhos automáticos (plataformas sempre enviam como bulk/auto-generated)
        if platform is None:
            header_rejection = self._check_automated_headers(message.headers)
            if header_rejection is not None:
                return self._ignore(header_rejection)

        normalized_subject = normalize_text(message.subject)
        normalized_body = normalize_text(message.body_text)
        proposal_text = f"{normalized_subject}\n{normalized_body}"

        # 4. Filtro negativo / anti-spam
        matched_neg = self._match_negatives(
            normalized_subject=normalized_subject,
            proposal_text=proposal_text,
            is_platform=platform is not None,
        )
        if matched_neg:
            logger.info(
                "Mensagem '%s' bloqueada por filtro negativo: %s",
                message.message_id,
                ", ".join(matched_neg),
            )
            return FilterResult(
                action=FilterAction.IGNORAR,
                reason=f"Ignorado: termos negativos/spam detectados ({', '.join(matched_neg)}).",
                matched_negative=matched_neg,
                platform=platform,
            )

        # 5. Termos de interesse
        matched_pos: list[str] = []
        score = 0
        for label, pattern in self._positive_rules:
            in_subject = bool(pattern.search(normalized_subject))
            if in_subject or pattern.search(proposal_text):
                matched_pos.append(label)
                score += 2 if in_subject else 1
        matched_tuple = tuple(matched_pos)

        if len(matched_pos) < self.min_positive_matches or (
            platform is not None and score < _MIN_PLATFORM_SCORE
        ):
            return FilterResult(
                action=FilterAction.IGNORAR,
                reason=(
                    f"Ignorado: termos de interesse insuficientes "
                    f"({len(matched_pos)} termo(s), score={score})."
                ),
                matched_positive=matched_tuple,
                score=score,
                platform=platform,
            )

        if platform is None and not _JOB_CONTEXT_RE.search(proposal_text):
            return FilterResult(
                action=FilterAction.IGNORAR,
                reason=(
                    f"Ignorado: mencionou tecnologia ({', '.join(matched_tuple)}), "
                    "mas sem contexto de vaga/recrutamento."
                ),
                matched_positive=matched_tuple,
                score=score,
                platform=platform,
            )

        # 6. Decisão final
        no_reply_hits = tuple(
            label for label, pattern in self._no_reply_rules if pattern.search(proposal_text)
        )
        if no_reply_hits:
            return self._flag(
                message,
                f"Sinalizado: vaga sem resposta automática ({', '.join(no_reply_hits)}).",
                matched_tuple,
                score,
                platform,
            )

        if platform is not None:
            # Só responde se o Reply-To apontar para um recrutador humano fora da plataforma
            reply_platform = self.match_platform(reply_target)
            if reply_platform is None and not _SYSTEM_SENDER_RE.search(reply_target):
                return self._approve(message, matched_tuple, score, platform, via_reply_to=True)
            return self._flag(
                message,
                f"Sinalizado: oportunidade via {platform} (candidate-se pela plataforma).",
                matched_tuple,
                score,
                platform,
            )

        if _SYSTEM_SENDER_RE.search(reply_target):
            return self._flag(
                message,
                f"Sinalizado: vaga enviada por endereço sem resposta ('{reply_target}').",
                matched_tuple,
                score,
                platform,
            )

        return self._approve(message, matched_tuple, score, platform, via_reply_to=False)

    def is_valid_proposal(self, message: EmailMessageData) -> bool:
        """Atalho booleano: `True` somente se o currículo deve ser enviado."""
        return self.evaluate(message).is_approved

    def _match_negatives(
        self,
        normalized_subject: str,
        proposal_text: str,
        is_platform: bool,
    ) -> tuple[str, ...]:
        """Aplica termos negativos no assunto/corpo (o endereço do remetente é tratado à parte).

        Em plataformas de recrutamento, os termos negativos só contam no ASSUNTO: o corpo
        delas sempre traz rodapé com `unsubscribe`/`noreply` e anúncios (Premium, descontos).
        """
        hits: list[str] = []
        for label, pattern in self._negative_rules:
            target = normalized_subject if is_platform else proposal_text
            if pattern.search(target):
                hits.append(label)
        return tuple(hits)

    def _check_automated_headers(self, headers: dict[str, str]) -> str | None:
        """Inspeciona cabeçalhos RFC para evitar loops com férias/auto-responders e listas."""
        auto_submitted = headers.get("auto-submitted", "").strip().lower()
        if auto_submitted and auto_submitted != "no":
            return f"Ignorado: cabeçalho Auto-Submitted='{auto_submitted}'."

        if headers.get("x-autoreply") or headers.get("x-autorespond"):
            return "Ignorado: cabeçalho de resposta automática detectado."

        if self.ignore_bulk_headers:
            precedence = headers.get("precedence", "").strip().lower()
            if precedence in _BULK_PRECEDENCE_VALUES:
                return f"Ignorado: disparo em massa detectado (Precedence='{precedence}')."

            if "list-unsubscribe" in headers:
                return "Ignorado: cabeçalho de newsletter/lista ('List-Unsubscribe') presente."

        return None

    @staticmethod
    def _ignore(reason: str) -> FilterResult:
        return FilterResult(action=FilterAction.IGNORAR, reason=reason)

    @staticmethod
    def _flag(
        message: EmailMessageData,
        reason: str,
        matched: tuple[str, ...],
        score: int,
        platform: str | None,
    ) -> FilterResult:
        logger.info(
            "Oportunidade sinalizada para revisão manual: message_id=%s | %s",
            message.message_id,
            reason,
        )
        return FilterResult(
            action=FilterAction.SINALIZAR,
            reason=reason,
            matched_positive=matched,
            score=score,
            platform=platform,
        )

    @staticmethod
    def _approve(
        message: EmailMessageData,
        matched: tuple[str, ...],
        score: int,
        platform: str | None,
        via_reply_to: bool,
    ) -> FilterResult:
        origin = f" (Reply-To de recrutador via {platform})" if via_reply_to else ""
        logger.info(
            "Proposta aprovada na triagem: message_id=%s | score=%d | termos=%s%s",
            message.message_id,
            score,
            ", ".join(matched),
            origin,
        )
        return FilterResult(
            action=FilterAction.RESPONDER,
            reason=f"Aprovado: proposta compatível ({', '.join(matched)}){origin}.",
            matched_positive=matched,
            score=score,
            platform=platform,
        )

    @staticmethod
    def _build_rules(
        terms: Sequence[str],
        allow_inflections: bool,
    ) -> list[tuple[str, re.Pattern[str]]]:
        """Deduplica termos normalizados e compila suas respectivas expressões regulares."""
        seen_normalized: set[str] = set()
        compiled: list[tuple[str, re.Pattern[str]]] = []

        for raw_term in terms:
            clean = raw_term.strip()
            norm = normalize_text(clean)
            if not norm or norm in seen_normalized:
                continue
            seen_normalized.add(norm)
            compiled.append((clean, _compile_term_pattern(clean, allow_inflections=allow_inflections)))

        return compiled
