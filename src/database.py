"""Módulo de persistência SQLite para controle de histórico e idempotência de envios.

Responsável por inicializar o banco local (`data/historico.db`) e gerenciar
consultas e inserções na tabela `envios`, garantindo que nenhuma mensagem do Gmail
seja processada ou respondida em duplicidade.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Iterator, Optional

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path("data/historico.db")

DDL_ENVIOS = """
CREATE TABLE IF NOT EXISTS envios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id TEXT UNIQUE NOT NULL,
    thread_id TEXT,
    remetente TEXT NOT NULL,
    assunto TEXT,
    status TEXT NOT NULL, -- 'ENVIADO', 'IGNORADO', 'SINALIZADO', 'APLICADO', 'DESCARTADO', 'ERRO'
    enviado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

DDL_VAGAS_EXTRAIDAS = """
CREATE TABLE IF NOT EXISTS vagas_extraidas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id TEXT NOT NULL,
    titulo TEXT NOT NULL,
    url TEXT NOT NULL,
    plataforma TEXT NOT NULL,
    vaga_direta INTEGER NOT NULL DEFAULT 1,
    remetente TEXT,
    assunto_email TEXT,
    status_vaga TEXT NOT NULL DEFAULT 'PENDENTE', -- 'PENDENTE', 'APLICADO', 'DESCARTADO'
    extraido_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(message_id, url)
);
CREATE INDEX IF NOT EXISTS idx_vagas_extraidas_status ON vagas_extraidas(status_vaga);
CREATE INDEX IF NOT EXISTS idx_vagas_extraidas_msg ON vagas_extraidas(message_id);
"""


class EnvioStatus(str, Enum):
    """Status válidos para o processamento de uma mensagem."""

    ENVIADO = "ENVIADO"
    IGNORADO = "IGNORADO"
    SINALIZADO = "SINALIZADO"    # Vaga real marcada com label para revisão/candidatura
    APLICADO = "APLICADO"        # Candidatura já realizada (manual ou assistida)
    DESCARTADO = "DESCARTADO"    # Vaga analisada e descartada por incompatibilidade
    ERRO = "ERRO"


class VagaExtraidaStatus(str, Enum):
    """Status válidos para links individuais de vagas extraídos de alertas."""

    PENDENTE = "PENDENTE"
    APLICADO = "APLICADO"
    DESCARTADO = "DESCARTADO"


@dataclass(frozen=True)
class EnvioRecord:
    """Representação imutável de um registro da tabela `envios`."""

    id: int
    message_id: str
    thread_id: Optional[str]
    remetente: str
    assunto: Optional[str]
    status: str
    enviado_em: str


@dataclass(frozen=True)
class VagaExtraidaRecord:
    """Representação imutável de um link de vaga extraído na tabela `vagas_extraidas`."""

    id: int
    message_id: str
    titulo: str
    url: str
    plataforma: str
    vaga_direta: bool
    remetente: Optional[str]
    assunto_email: Optional[str]
    status_vaga: str
    extraido_em: str


class DatabaseError(Exception):
    """Exceção encapsulada para falhas de persistência no SQLite."""


class DatabaseManager:
    """Gerenciador de conexões e operações de persistência no SQLite."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        """Configura o caminho do arquivo SQLite.

        Args:
            db_path: Caminho para o arquivo `.db`. Caso omitido, utiliza a variável
                de ambiente `DATABASE_PATH` ou o padrão `data/historico.db`.
        """
        resolved_path = db_path or os.getenv("DATABASE_PATH") or DEFAULT_DB_PATH
        self.db_path: Path = Path(resolved_path)

    @contextmanager
    def get_connection(self) -> Iterator[sqlite3.Connection]:
        """Gerencia o ciclo de vida da conexão e transação SQLite com fechamento seguro.

        Yields:
            Conexão ativa configurada com `sqlite3.Row`.

        Raises:
            DatabaseError: Em caso de erro operacional ou de acesso ao banco SQLite.
        """
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=15.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=15000;")
            yield conn
            conn.commit()
        except sqlite3.IntegrityError:
            if conn is not None:
                conn.rollback()
            raise
        except sqlite3.Error as exc:
            if conn is not None:
                conn.rollback()
            logger.error("Erro no SQLite (%s): %s", self.db_path, exc)
            raise DatabaseError(f"Falha ao operar no banco SQLite: {exc}") from exc
        finally:
            if conn is not None:
                conn.close()

    def init_db(self) -> None:
        """Inicializa o diretório e cria as tabelas `envios` e `vagas_extraidas`."""
        with self.get_connection() as conn:
            conn.executescript(DDL_ENVIOS)
            conn.executescript(DDL_VAGAS_EXTRAIDAS)
        logger.debug("Schema SQLite verificado/inicializado em '%s'.", self.db_path)

    def is_message_processed(self, message_id: str) -> bool:
        """Verifica se um `message_id` já consta no histórico (garantia de idempotência).

        Args:
            message_id: Identificador único da mensagem na Gmail API.

        Returns:
            `True` se a mensagem já foi registrada anteriormente, `False` caso contrário.

        Raises:
            ValueError: Se `message_id` for vazio.
            DatabaseError: Em caso de falha na consulta ao banco.
        """
        clean_id = message_id.strip()
        if not clean_id:
            raise ValueError("O parâmetro 'message_id' não pode ser vazio.")

        query = "SELECT 1 FROM envios WHERE message_id = ? LIMIT 1;"
        with self.get_connection() as conn:
            row = conn.execute(query, (clean_id,)).fetchone()
            return row is not None

    def register_envio(
        self,
        message_id: str,
        remetente: str,
        status: EnvioStatus | str,
        thread_id: Optional[str] = None,
        assunto: Optional[str] = None,
    ) -> bool:
        """Persiste o resultado do processamento de uma mensagem na tabela `envios`.

        Args:
            message_id: ID único da mensagem no Gmail.
            remetente: Endereço ou cabeçalho `From` do remetente.
            status: Resultado do processamento (`ENVIADO`, `IGNORADO` ou `ERRO`).
            thread_id: ID da thread no Gmail (opcional).
            assunto: Assunto do e-mail original (opcional).

        Returns:
            `True` se o registro foi inserido com sucesso; `False` se o `message_id`
            já existia (prevenção defensiva contra corrida/duplicidade).

        Raises:
            ValueError: Se campos obrigatórios forem vazios ou `status` for inválido.
            DatabaseError: Em caso de erro inesperado de escrita no SQLite.
        """
        clean_id = message_id.strip()
        clean_remetente = remetente.strip()
        if not clean_id:
            raise ValueError("O campo 'message_id' é obrigatório.")
        if not clean_remetente:
            raise ValueError("O campo 'remetente' é obrigatório.")

        normalized_status = self._validate_status(status)

        insert_sql = """
            INSERT INTO envios (message_id, thread_id, remetente, assunto, status)
            VALUES (?, ?, ?, ?, ?);
        """
        try:
            with self.get_connection() as conn:
                conn.execute(
                    insert_sql,
                    (clean_id, thread_id, clean_remetente, assunto, normalized_status),
                )
            logger.info(
                "Mensagem registrada no histórico: message_id=%s | status=%s | remetente=%s",
                clean_id,
                normalized_status,
                clean_remetente,
            )
            return True
        except sqlite3.IntegrityError:
            logger.warning(
                "Tentativa de registro duplicado bloqueada (idempotência): message_id=%s",
                clean_id,
            )
            return False

    def get_envio(self, message_id: str) -> Optional[EnvioRecord]:
        """Recupera os detalhes de uma mensagem processada pelo `message_id`."""
        clean_id = message_id.strip()
        if not clean_id:
            raise ValueError("O parâmetro 'message_id' não pode ser vazio.")

        query = """
            SELECT id, message_id, thread_id, remetente, assunto, status, enviado_em
            FROM envios
            WHERE message_id = ?
            LIMIT 1;
        """
        with self.get_connection() as conn:
            row = conn.execute(query, (clean_id,)).fetchone()
            return self._row_to_record(row) if row is not None else None

    def list_recent(
        self,
        status: EnvioStatus | str | None = None,
        limit: int = 50,
    ) -> list[EnvioRecord]:
        """Lista os registros mais recentes do histórico, com filtro opcional de status."""
        if limit <= 0:
            raise ValueError("O parâmetro 'limit' deve ser maior que zero.")

        if status is not None:
            normalized_status = self._validate_status(status)
            query = """
                SELECT id, message_id, thread_id, remetente, assunto, status, enviado_em
                FROM envios
                WHERE status = ?
                ORDER BY id DESC
                LIMIT ?;
            """
            params: tuple[object, ...] = (normalized_status, limit)
        else:
            query = """
                SELECT id, message_id, thread_id, remetente, assunto, status, enviado_em
                FROM envios
                ORDER BY id DESC
                LIMIT ?;
            """
            params = (limit,)

        with self.get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_record(row) for row in rows]

    def update_status(self, message_id: str, new_status: EnvioStatus | str) -> bool:
        """Atualiza o status de um registro já existente (ex: `SINALIZADO` -> `APLICADO`)."""
        clean_id = message_id.strip()
        if not clean_id:
            raise ValueError("O parâmetro 'message_id' não pode ser vazio.")
        normalized_status = self._validate_status(new_status)

        with self.get_connection() as conn:
            cursor = conn.execute(
                "UPDATE envios SET status = ? WHERE message_id = ?;",
                (normalized_status, clean_id),
            )
            return cursor.rowcount > 0

    def count_by_status(self) -> dict[str, int]:
        """Retorna a contagem agregada de registros agrupada por `status`."""
        counts: dict[str, int] = {item.value: 0 for item in EnvioStatus}
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS total FROM envios GROUP BY status;"
            ).fetchall()
            for row in rows:
                counts[str(row["status"])] = int(row["total"])
        counts["TOTAL"] = sum(v for k, v in counts.items() if k != "TOTAL")
        return counts

    def save_extracted_jobs(
        self,
        message_id: str,
        jobs: list[dict[str, Any]],
        remetente: str = "",
        assunto_email: str = "",
    ) -> int:
        """Salva links de vagas extraídos de um e-mail na tabela `vagas_extraidas` (idempotente)."""
        clean_msg_id = message_id.strip()
        if not clean_msg_id or not jobs:
            return 0

        insert_sql = """
            INSERT OR IGNORE INTO vagas_extraidas
                (message_id, titulo, url, plataforma, vaga_direta, remetente, assunto_email)
            VALUES (?, ?, ?, ?, ?, ?, ?);
        """
        inserted = 0
        with self.get_connection() as conn:
            for item in jobs:
                url = str(item.get("url", "")).strip()
                if not url.startswith(("http://", "https://")):
                    continue
                titulo = str(item.get("title") or item.get("titulo") or "Abrir vaga").strip()[:220]
                plataforma = str(item.get("platform") or item.get("plataforma") or "web").strip().lower()[:60]
                is_direct = 1 if bool(item.get("is_direct_job", item.get("vaga_direta", True))) else 0
                cur = conn.execute(
                    insert_sql,
                    (
                        clean_msg_id,
                        titulo,
                        url,
                        plataforma,
                        is_direct,
                        remetente.strip() or None,
                        assunto_email.strip() or None,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1
        return inserted

    def list_extracted_jobs(
        self,
        status_vaga: VagaExtraidaStatus | str | None = None,
        plataforma: str | None = None,
        search: str | None = None,
        limit: int = 100,
    ) -> list[VagaExtraidaRecord]:
        """Lista vagas extraídas com filtros opcionais por status, plataforma e busca textual."""
        safe_limit = max(1, min(500, int(limit)))
        clauses: list[str] = []
        params: list[object] = []

        if status_vaga is not None and str(status_vaga).strip().upper() not in {"", "TODOS", "ALL"}:
            clauses.append("status_vaga = ?")
            params.append(self._validate_vaga_status(status_vaga))

        if plataforma and plataforma.strip():
            clauses.append("LOWER(plataforma) LIKE ?")
            params.append(f"%{plataforma.strip().lower()}%")

        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            clauses.append(
                "(LOWER(titulo) LIKE ? OR LOWER(plataforma) LIKE ? "
                "OR LOWER(COALESCE(assunto_email, '')) LIKE ? OR LOWER(COALESCE(remetente, '')) LIKE ?)"
            )
            params.extend([term, term, term, term])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT id, message_id, titulo, url, plataforma, vaga_direta,
                   remetente, assunto_email, status_vaga, extraido_em
            FROM vagas_extraidas
            {where_sql}
            ORDER BY vaga_direta DESC, id DESC
            LIMIT ?;
        """
        params.append(safe_limit)

        with self.get_connection() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
            return [self._row_to_vaga_record(row) for row in rows]

    def update_extracted_job_status(
        self,
        job_id: int,
        new_status: VagaExtraidaStatus | str,
    ) -> bool:
        """Atualiza o status de um card de vaga extraída (`PENDENTE`, `APLICADO`, `DESCARTADO`)."""
        normalized = self._validate_vaga_status(new_status)
        with self.get_connection() as conn:
            cur = conn.execute(
                "UPDATE vagas_extraidas SET status_vaga = ? WHERE id = ?;",
                (normalized, int(job_id)),
            )
            return cur.rowcount > 0

    def count_extracted_jobs_by_status(self) -> dict[str, int]:
        """Retorna contagem de vagas extraídas agrupadas por `status_vaga`."""
        counts: dict[str, int] = {item.value: 0 for item in VagaExtraidaStatus}
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT status_vaga, COUNT(*) AS total FROM vagas_extraidas GROUP BY status_vaga;"
            ).fetchall()
            for row in rows:
                counts[str(row["status_vaga"])] = int(row["total"])
        counts["TOTAL"] = sum(v for k, v in counts.items() if k != "TOTAL")
        return counts

    def count_extracted_by_message_ids(self, message_ids: list[str]) -> dict[str, int]:
        """Retorna mapa `{message_id: total_vagas_extraidas}` para uma lista de IDs."""
        clean_ids = [mid.strip() for mid in message_ids if mid and mid.strip()]
        if not clean_ids:
            return {}
        placeholders = ",".join("?" for _ in clean_ids)
        query = (
            f"SELECT message_id, COUNT(*) AS total FROM vagas_extraidas "
            f"WHERE message_id IN ({placeholders}) GROUP BY message_id;"
        )
        with self.get_connection() as conn:
            rows = conn.execute(query, tuple(clean_ids)).fetchall()
            return {str(row["message_id"]): int(row["total"]) for row in rows}

    @staticmethod
    def _validate_vaga_status(status: VagaExtraidaStatus | str) -> str:
        raw_value = (
            status.value
            if isinstance(status, VagaExtraidaStatus)
            else str(status).strip().upper()
        )
        try:
            return VagaExtraidaStatus(raw_value).value
        except ValueError as exc:
            allowed = ", ".join(item.value for item in VagaExtraidaStatus)
            raise ValueError(
                f"Status de vaga inválido '{status}'. Valores permitidos: {allowed}."
            ) from exc

    @staticmethod
    def _row_to_vaga_record(row: sqlite3.Row) -> VagaExtraidaRecord:
        return VagaExtraidaRecord(
            id=int(row["id"]),
            message_id=str(row["message_id"]),
            titulo=str(row["titulo"]),
            url=str(row["url"]),
            plataforma=str(row["plataforma"]),
            vaga_direta=bool(row["vaga_direta"]),
            remetente=str(row["remetente"]) if row["remetente"] is not None else None,
            assunto_email=str(row["assunto_email"]) if row["assunto_email"] is not None else None,
            status_vaga=str(row["status_vaga"]),
            extraido_em=str(row["extraido_em"]),
        )

    @staticmethod
    def _validate_status(status: EnvioStatus | str) -> str:
        """Valida e normaliza o status contra os valores permitidos pelo blueprint."""
        raw_value = status.value if isinstance(status, EnvioStatus) else str(status).strip().upper()
        try:
            return EnvioStatus(raw_value).value
        except ValueError as exc:
            allowed = ", ".join(item.value for item in EnvioStatus)
            raise ValueError(
                f"Status inválido '{status}'. Valores permitidos: {allowed}."
            ) from exc

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> EnvioRecord:
        """Converte uma linha do SQLite em `EnvioRecord`."""
        return EnvioRecord(
            id=int(row["id"]),
            message_id=str(row["message_id"]),
            thread_id=str(row["thread_id"]) if row["thread_id"] is not None else None,
            remetente=str(row["remetente"]),
            assunto=str(row["assunto"]) if row["assunto"] is not None else None,
            status=str(row["status"]),
            enviado_em=str(row["enviado_em"]),
        )
