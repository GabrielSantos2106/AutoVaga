"""Módulo de filtragem heurística e validação de propostas profissionais.

Aplica expressões regulares compiladas, normalização de acentuação e regras
anti-spam/anti-loop sobre cabeçalhos, remetente, assunto e corpo limpo da mensagem
para decidir com segurança se o currículo deve ser enviado.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from dataclasses import dataclass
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

# Padrões fixos de segurança para bloquear caixas sem resposta e daemons de bounce
_SYSTEM_SENDER_RE = re.compile(
    r"(?:^|[._+-])(?:no-?reply|donotreply|do-not-reply|mailer-daemon|postmaster|bounce|autoreply)(?:$|[._+-@])",
    flags=re.IGNORECASE,
)

_BULK_PRECEDENCE_VALUES = frozenset({"bulk", "list", "junk", "auto_reply"})


@dataclass(frozen=True)
class FilterResult:
    """Resultado detalhado da triagem heurística de um e-mail."""

    is_approved: bool
    reason: str
    matched_positive: tuple[str, ...] = ()
    matched_negative: tuple[str, ...] = ()
    score: int = 0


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


class ProposalFilter:
    """Motor de regras heurísticas e regex para triagem de propostas de emprego."""

    def __init__(
        self,
        positive_keywords: Sequence[str] | None = None,
        negative_keywords: Sequence[str] | None = None,
        own_email: str | None = None,
        min_positive_matches: int = 1,
        ignore_bulk_headers: bool = True,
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
                por cabeçalhos RFC (`List-Unsubscribe`, `Precedence: bulk`).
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

        self.own_email: str = (own_email or os.getenv("OWN_EMAIL", "")).strip().lower()
        self.min_positive_matches: int = max(1, min_positive_matches)
        self.ignore_bulk_headers: bool = ignore_bulk_headers

        # Deduplica mantendo a forma original legível para auditoria/logs
        self._positive_rules: list[tuple[str, re.Pattern[str]]] = self._build_rules(
            pos_list,
            allow_inflections=True,
        )
        self._negative_rules: list[tuple[str, re.Pattern[str]]] = self._build_rules(
            neg_list,
            allow_inflections=False,
        )

    def evaluate(self, message: EmailMessageData) -> FilterResult:
        """Avalia se um e-mail corresponde a uma proposta profissional válida.

        Ordem das camadas de proteção:
        1. Validação de destinatário de resposta e proteção contra auto-envio/bounces.
        2. Bloqueio de auto-respostas RFC (`Auto-Submitted`) e listas de disparo em massa.
        3. Verificação de palavras-chave negativas / spam.
        4. Pontuação e correspondência de palavras-chave positivas no assunto e corpo.

        Args:
            message: Dados extraídos pelo `GmailReader`.

        Returns:
            `FilterResult` indicando aprovação (`is_approved`), motivo e termos encontrados.
        """
        reply_target = message.effective_reply_email

        # 1. Validação de endereço de resposta e prevenção de loop/bounce
        if not reply_target or "@" not in reply_target:
            return FilterResult(
                is_approved=False,
                reason="Ignorado: remetente sem endereço de e-mail válido para resposta.",
            )

        if self.own_email and reply_target == self.own_email:
            return FilterResult(
                is_approved=False,
                reason="Ignorado: mensagem enviada pela própria conta autenticada.",
            )

        if _SYSTEM_SENDER_RE.search(reply_target):
            return FilterResult(
                is_approved=False,
                reason=f"Ignorado: endereço automatizado ou sem resposta ('{reply_target}').",
            )

        # 2. Verificação de cabeçalhos RFC de auto-resposta e listas de marketing
        header_rejection = self._check_automated_headers(message.headers)
        if header_rejection is not None:
            return FilterResult(is_approved=False, reason=header_rejection)

        normalized_subject = normalize_text(message.subject)
        normalized_body = normalize_text(message.body_text)
        normalized_reply = normalize_text(reply_target)
        combined_content = f"{normalized_reply}\n{normalized_subject}\n{normalized_body}"

        # 3. Filtro negativo / anti-spam
        matched_neg = tuple(
            label
            for label, pattern in self._negative_rules
            if pattern.search(combined_content)
        )
        if matched_neg:
            logger.info(
                "Mensagem '%s' bloqueada por filtro negativo: %s",
                message.message_id,
                ", ".join(matched_neg),
            )
            return FilterResult(
                is_approved=False,
                reason=f"Ignorado: termos negativos/spam detectados ({', '.join(matched_neg)}).",
                matched_negative=matched_neg,
            )

        # 4. Filtro positivo / aderência à vaga (assunto tem peso 2, corpo peso 1)
        matched_pos: list[str] = []
        score = 0
        searchable_proposal_text = f"{normalized_subject}\n{normalized_body}"

        for label, pattern in self._positive_rules:
            in_subject = bool(pattern.search(normalized_subject))
            in_text = in_subject or bool(pattern.search(searchable_proposal_text))
            if in_text:
                matched_pos.append(label)
                score += 2 if in_subject else 1

        if len(matched_pos) < self.min_positive_matches:
            return FilterResult(
                is_approved=False,
                reason=(
                    f"Ignorado: termos de interesse insuficientes "
                    f"({len(matched_pos)}/{self.min_positive_matches})."
                ),
                matched_positive=tuple(matched_pos),
                score=score,
            )

        matched_tuple = tuple(matched_pos)
        logger.info(
            "Proposta aprovada na triagem: message_id=%s | score=%d | termos=%s",
            message.message_id,
            score,
            ", ".join(matched_tuple),
        )
        return FilterResult(
            is_approved=True,
            reason=f"Aprovado: proposta compatível ({', '.join(matched_tuple)}).",
            matched_positive=matched_tuple,
            score=score,
        )

    def is_valid_proposal(self, message: EmailMessageData) -> bool:
        """Atalho booleano para verificar apenas se a mensagem foi aprovada."""
        return self.evaluate(message).is_approved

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
