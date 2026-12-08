"""Classificador determinístico de categorias profissionais e senioridade de vagas.

Módulo puro (sem dependências externas ou de banco de dados) responsável por:
- Identificar a categoria de cargo (TI e outras áreas para uso multi-perfil);
- Detectar o marcador de senioridade (`ESTAGIO`, `JUNIOR`, `PLENO`, `SENIOR` ou
  `NAO_ESPECIFICADO`), priorizando o título/assunto sobre o corpo;
- Gerar nomes limpos de sublabels compatíveis com o Gmail (ex.: `AutoVaga/Vagas/DevOps-Cloud/Junior`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from src.filter import normalize_text


class SeniorityLevel(str, Enum):
    """Níveis de senioridade suportados pelo AutoVaga."""

    ESTAGIO = "ESTAGIO"
    JUNIOR = "JUNIOR"
    PLENO = "PLENO"
    SENIOR = "SENIOR"
    NAO_ESPECIFICADO = "NAO_ESPECIFICADO"


SENIORITY_LABELS: dict[SeniorityLevel, str] = {
    SeniorityLevel.ESTAGIO: "Estágio / Trainee",
    SeniorityLevel.JUNIOR: "Júnior",
    SeniorityLevel.PLENO: "Pleno",
    SeniorityLevel.SENIOR: "Sênior",
    SeniorityLevel.NAO_ESPECIFICADO: "Não especificado",
}

SENIORITY_GMAIL_TOKENS: dict[SeniorityLevel, str] = {
    SeniorityLevel.ESTAGIO: "Estagio",
    SeniorityLevel.JUNIOR: "Junior",
    SeniorityLevel.PLENO: "Pleno",
    SeniorityLevel.SENIOR: "Senior",
    SeniorityLevel.NAO_ESPECIFICADO: "",
}

# Ordem crescente de senioridade usada para escolher o nível mínimo em faixas compostas (ex: "Jr/Pleno").
_SENIORITY_ORDER: tuple[SeniorityLevel, ...] = (
    SeniorityLevel.ESTAGIO,
    SeniorityLevel.JUNIOR,
    SeniorityLevel.PLENO,
    SeniorityLevel.SENIOR,
)

_SENIORITY_TERMS: dict[SeniorityLevel, tuple[str, ...]] = {
    SeniorityLevel.ESTAGIO: (
        "estagio",
        "estagiario",
        "estagiaria",
        "trainee",
        "jovem aprendiz",
        "intern",
        "internship",
    ),
    SeniorityLevel.JUNIOR: (
        "junior",
        "jr",
        "entry level",
        "entry-level",
        "iniciante",
        "nivel i",
        "nivel 1",
    ),
    SeniorityLevel.PLENO: (
        "pleno",
        "mid level",
        "mid-level",
        "middle",
        "nivel ii",
        "nivel 2",
    ),
    SeniorityLevel.SENIOR: (
        "senior",
        "sr",
        "especialista",
        "tech lead",
        "lider tecnico",
        "team lead",
        "staff",
        "principal",
        "arquiteto",
        "coordenador",
        "nivel iii",
        "nivel 3",
    ),
}


@dataclass(frozen=True)
class RoleCategorySpec:
    """Definição de uma categoria profissional reconhecida pelo classificador."""

    slug: str
    label: str
    gmail_token: str
    area: str  # "TI", "OUTRAS" ou "GERAL"
    keywords: tuple[str, ...]


DEFAULT_ROLE_CATEGORIES: tuple[RoleCategorySpec, ...] = (
    # --- Área: Tecnologia da Informação (TI) ---
    RoleCategorySpec(
        slug="devops_cloud",
        label="DevOps & Cloud",
        gmail_token="DevOps-Cloud",
        area="TI",
        keywords=(
            "devops",
            "devsecops",
            "sre",
            "site reliability",
            "cloud",
            "aws",
            "azure",
            "gcp",
            "kubernetes",
            "docker",
            "terraform",
            "ci/cd",
            "infraestrutura cloud",
        ),
    ),
    RoleCategorySpec(
        slug="analista_sistemas",
        label="Analista de Sistemas",
        gmail_token="Analista-Sistemas",
        area="TI",
        keywords=(
            "analista de sistemas",
            "analise de sistemas",
            "sistemas de informacao",
            "analista funcional",
            "analista de requisitos",
            "analista de negocios ti",
            "erp",
            "sap",
            "totvs",
            "protheus",
        ),
    ),
    RoleCategorySpec(
        slug="assistente_suporte_ti",
        label="Assistente / Suporte de TI",
        gmail_token="Assistente-Suporte-TI",
        area="TI",
        keywords=(
            "assistente de ti",
            "auxiliar de ti",
            "tecnico de ti",
            "tecnico em informatica",
            "tecnico de informatica",
            "suporte tecnico",
            "analista de suporte",
            "help desk",
            "helpdesk",
            "service desk",
            "field service",
            "administrador de redes",
            "sysadmin",
            "redes de computadores",
        ),
    ),
    RoleCategorySpec(
        slug="desenvolvimento",
        label="Desenvolvedor de Software",
        gmail_token="Desenvolvimento",
        area="TI",
        keywords=(
            "desenvolvedor",
            "programador",
            "software engineer",
            "engenheiro de software",
            "developer",
            "backend",
            "back-end",
            "frontend",
            "front-end",
            "fullstack",
            "full-stack",
            "full stack",
            "mobile",
            "python",
            "java",
            "javascript",
            "typescript",
            "react",
            "node",
            "csharp",
            ".net",
            "golang",
            "php",
        ),
    ),
    RoleCategorySpec(
        slug="ciberseguranca",
        label="Cibersegurança",
        gmail_token="Ciberseguranca",
        area="TI",
        keywords=(
            "ciberseguranca",
            "seguranca da informacao",
            "cybersecurity",
            "infosec",
            "soc",
            "analista de seguranca",
            "pentest",
            "red team",
            "blue team",
            "siem",
            "vulnerabilidades",
            "lgpd",
            "devsecops",
        ),
    ),
    RoleCategorySpec(
        slug="dados_ia",
        label="Dados & IA",
        gmail_token="Dados-IA",
        area="TI",
        keywords=(
            "cientista de dados",
            "analista de dados",
            "engenheiro de dados",
            "data engineer",
            "data scientist",
            "data analyst",
            "business intelligence",
            "power bi",
            "analytics",
            "machine learning",
            "inteligencia artificial",
            "qa",
            "quality assurance",
        ),
    ),
    # --- Área: Outras Profissões (Multi-usuário) ---
    RoleCategorySpec(
        slug="administrativo_rh",
        label="Administrativo & RH",
        gmail_token="Administrativo-RH",
        area="OUTRAS",
        keywords=(
            "assistente administrativo",
            "auxiliar administrativo",
            "analista administrativo",
            "recursos humanos",
            "analista de rh",
            "departamento pessoal",
            "recrutamento e selecao",
            "recepcionista",
            "secretariado",
        ),
    ),
    RoleCategorySpec(
        slug="financeiro_contabil",
        label="Financeiro & Contábil",
        gmail_token="Financeiro-Contabil",
        area="OUTRAS",
        keywords=(
            "analista financeiro",
            "assistente financeiro",
            "auxiliar financeiro",
            "contabil",
            "contador",
            "contabilidade",
            "fiscal",
            "faturamento",
            "contas a pagar",
            "contas a receber",
            "controladoria",
        ),
    ),
    RoleCategorySpec(
        slug="comercial_marketing",
        label="Comercial & Marketing",
        gmail_token="Comercial-Marketing",
        area="OUTRAS",
        keywords=(
            "vendedor",
            "consultor de vendas",
            "executivo de contas",
            "comercial",
            "sdr",
            "bdr",
            "atendimento ao cliente",
            "customer success",
            "marketing",
            "social media",
            "trafego pago",
            "copywriter",
        ),
    ),
    RoleCategorySpec(
        slug="operacoes_logistica",
        label="Operações & Logística",
        gmail_token="Operacoes-Logistica",
        area="OUTRAS",
        keywords=(
            "logistica",
            "estoquista",
            "almoxarifado",
            "compras",
            "suprimentos",
            "supply chain",
            "operacoes",
            "producao",
        ),
    ),
)

FALLBACK_CATEGORY = RoleCategorySpec(
    slug="geral",
    label="Geral / Não categorizado",
    gmail_token="Geral",
    area="GERAL",
    keywords=(),
)


@dataclass(frozen=True)
class JobClassification:
    """Resultado estruturado da classificação de uma vaga ou e-mail de oportunidade."""

    category_slug: str
    category_label: str
    gmail_category_token: str
    area: str
    matched_categories: tuple[str, ...]
    seniority: SeniorityLevel
    seniority_label: str
    matched_seniorities: tuple[SeniorityLevel, ...]

    def build_gmail_label(self, base_label: str = "AutoVaga/Vagas") -> str:
        """Monta uma sublabel limpa para o Gmail combinando categoria e senioridade."""
        clean_base = base_label.strip().strip("/") or "AutoVaga/Vagas"
        parts = [clean_base, self.gmail_category_token]
        sen_token = SENIORITY_GMAIL_TOKENS.get(self.seniority, "")
        if sen_token:
            parts.append(sen_token)
        return "/".join(parts)

    def to_dict(self) -> dict[str, object]:
        return {
            "category_slug": self.category_slug,
            "category_label": self.category_label,
            "area": self.area,
            "matched_categories": list(self.matched_categories),
            "seniority": self.seniority.value,
            "seniority_label": self.seniority_label,
            "matched_seniorities": [s.value for s in self.matched_seniorities],
        }


def _compile_keyword(term: str) -> re.Pattern[str]:
    """Compila um termo normalizado com fronteiras seguras (suporta `.net`, `ci/cd`, `jr.`)."""
    norm = normalize_text(term).strip()
    escaped = re.escape(norm)
    # Usa lookaround não-alfanumérico para suportar termos com ponto ou barra (.net, ci/cd)
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", flags=re.IGNORECASE)


class JobClassifier:
    """Motor de classificação de categoria de cargo e nível de senioridade."""

    def __init__(
        self,
        categories: Sequence[RoleCategorySpec] | None = None,
    ) -> None:
        self._categories: tuple[RoleCategorySpec, ...] = tuple(
            categories if categories is not None else DEFAULT_ROLE_CATEGORIES
        )
        self._compiled_categories: list[tuple[RoleCategorySpec, list[re.Pattern[str]]]] = [
            (spec, [_compile_keyword(kw) for kw in spec.keywords if kw.strip()])
            for spec in self._categories
        ]
        self._compiled_seniority: dict[SeniorityLevel, list[re.Pattern[str]]] = {
            level: [_compile_keyword(term) for term in terms]
            for level, terms in _SENIORITY_TERMS.items()
        }

    @property
    def catalog(self) -> tuple[RoleCategorySpec, ...]:
        """Retorna todas as categorias configuradas no classificador."""
        return self._categories

    def classify(self, title: str, body: str = "") -> JobClassification:
        """Classifica categoria de cargo e senioridade dando peso 3 ao título e 1 ao corpo."""
        norm_title = normalize_text(title)
        norm_body = normalize_text(body)

        # 1. Pontuação por categoria de cargo
        scored: list[tuple[int, int, RoleCategorySpec]] = []
        for idx, (spec, patterns) in enumerate(self._compiled_categories):
            score = 0
            for pat in patterns:
                if norm_title and pat.search(norm_title):
                    score += 3
                elif norm_body and pat.search(norm_body):
                    score += 1
            if score > 0:
                scored.append((score, -idx, spec))

        if scored:
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            primary_spec = scored[0][2]
            matched_slugs = tuple(item[2].slug for item in scored)
        else:
            primary_spec = FALLBACK_CATEGORY
            matched_slugs = ()

        # 2. Detecção de senioridade (prioridade absoluta ao título; corpo só como fallback)
        matched_seniorities = self._detect_seniorities(norm_title)
        if not matched_seniorities and norm_body:
            matched_seniorities = self._detect_seniorities(norm_body)

        primary_seniority = (
            matched_seniorities[0]
            if matched_seniorities
            else SeniorityLevel.NAO_ESPECIFICADO
        )

        return JobClassification(
            category_slug=primary_spec.slug,
            category_label=primary_spec.label,
            gmail_category_token=primary_spec.gmail_token,
            area=primary_spec.area,
            matched_categories=matched_slugs,
            seniority=primary_seniority,
            seniority_label=SENIORITY_LABELS[primary_seniority],
            matched_seniorities=matched_seniorities,
        )

    def _detect_seniorities(self, normalized_text: str) -> tuple[SeniorityLevel, ...]:
        if not normalized_text:
            return ()
        found: list[SeniorityLevel] = []
        for level in _SENIORITY_ORDER:
            patterns = self._compiled_seniority[level]
            if any(pat.search(normalized_text) for pat in patterns):
                found.append(level)
        return tuple(found)


# Instância padrão reutilizável
default_classifier = JobClassifier()


def classify_job(title: str, body: str = "") -> JobClassification:
    """Atalho funcional usando o catálogo padrão de cargos e senioridades."""
    return default_classifier.classify(title=title, body=body)
