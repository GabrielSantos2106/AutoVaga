"""Suíte de testes automatizados (unitários e de integração da API) do AutoVaga.

Compatível com `python -m unittest discover -s tests -v` e `pytest -v`.
Utiliza exclusivamente bancos SQLite temporários (nunca altera `data/historico.db`).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.database import DatabaseManager, EnvioStatus
from src.filter import FilterAction, ProposalFilter
from src.reader import EmailMessageData
from src.web.api import create_app


class TestProposalFilter(unittest.TestCase):
    """Valida a triagem heurística em 3 destinos (RESPONDER, SINALIZAR, IGNORAR)."""

    def setUp(self) -> None:
        self.flt = ProposalFilter(own_email="candidato@gmail.com")

    def test_direct_recruiter_email_returns_responder(self) -> None:
        msg = EmailMessageData(
            message_id="msg-human-1",
            thread_id="thr-1",
            sender="Ana Recrutadora <ana.rh@techcorp.com.br>",
            sender_email="ana.rh@techcorp.com.br",
            reply_to_email=None,
            subject="Vaga Desenvolvedor Python Júnior — Processo Seletivo",
            body_text="Olá! Temos uma oportunidade para desenvolvedor Python e Cloud. Pode enviar seu currículo?",
        )
        result = self.flt.evaluate(msg)
        self.assertEqual(result.action, FilterAction.RESPONDER)

    def test_platform_alert_returns_sinalizar(self) -> None:
        msg = EmailMessageData(
            message_id="msg-linkedin-1",
            thread_id="thr-2",
            sender="Alertas de vaga do LinkedIn <jobalerts-noreply@linkedin.com>",
            sender_email="jobalerts-noreply@linkedin.com",
            reply_to_email=None,
            subject="Nova vaga: Desenvolvedor Python Remoto",
            body_text="Confira esta oportunidade de desenvolvedor Python no LinkedIn.",
        )
        result = self.flt.evaluate(msg)
        self.assertEqual(result.action, FilterAction.SINALIZAR)

    def test_marketing_newsletter_returns_ignorar(self) -> None:
        msg = EmailMessageData(
            message_id="msg-spam-1",
            thread_id="thr-3",
            sender="Ofertas Loja <promo@lojaexemplo.com.br>",
            sender_email="promo@lojaexemplo.com.br",
            reply_to_email=None,
            subject="Promoção imperdível com 50% de desconto",
            body_text="Aproveite nossa newsletter! Clique aqui para descadastrar / unsubscribe.",
        )
        result = self.flt.evaluate(msg)
        self.assertEqual(result.action, FilterAction.IGNORAR)


class TestDatabaseIdempotency(unittest.TestCase):
    """Valida persistência SQLite (WAL) e garantia estrita de idempotência."""

    def test_register_and_deduplicate_envio(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test_historico.db"
            db = DatabaseManager(db_path=db_path)
            db.init_db()

            self.assertFalse(db.is_message_processed("msg-001"))

            inserted_first = db.register_envio(
                message_id="msg-001",
                remetente="rh@empresa.com",
                status=EnvioStatus.ENVIADO,
                thread_id="thr-001",
                assunto="Vaga Python",
            )
            self.assertTrue(inserted_first)
            self.assertTrue(db.is_message_processed("msg-001"))

            # Tentativa duplicada não deve inserir novamente
            inserted_second = db.register_envio(
                message_id="msg-001",
                remetente="rh@empresa.com",
                status=EnvioStatus.ENVIADO,
                thread_id="thr-001",
                assunto="Vaga Python",
            )
            self.assertFalse(inserted_second)

            counts = db.count_by_status()
            self.assertEqual(counts.get("ENVIADO"), 1)


class TestWebApiSecurity(unittest.TestCase):
    """Valida endpoints FastAPI, cabeçalhos de segurança e proteção anti-CSRF."""

    def test_status_and_csrf_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = str(Path(tmpdir) / "api_test.db")
            tmp_log = str(Path(tmpdir) / "api_test.log")
            prev_db = os.environ.get("DATABASE_PATH")
            prev_log = os.environ.get("LOG_FILE_PATH")

            os.environ["DATABASE_PATH"] = tmp_db
            os.environ["LOG_FILE_PATH"] = tmp_log
            try:
                app = create_app(auto_start_bot=False)
                with TestClient(app) as client:
                    # 1. GET /api/status + headers de segurança
                    resp = client.get("/api/status")
                    self.assertEqual(resp.status_code, 200)
                    body = resp.json()
                    self.assertIn("bot", body)
                    self.assertIn("emails_counts", body)
                    self.assertIn("jobs_counts", body)
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")

                    # 2. POST sem cabeçalho anti-CSRF -> 403 Forbidden
                    resp_no_hdr = client.post("/api/bot/pause")
                    self.assertEqual(resp_no_hdr.status_code, 403)

                    # 3. POST com cabeçalho anti-CSRF -> 200 OK
                    resp_with_hdr = client.post(
                        "/api/bot/pause",
                        headers={"X-AutoVaga-Client": "web"},
                    )
                    self.assertEqual(resp_with_hdr.status_code, 200)
                    self.assertTrue(resp_with_hdr.json().get("ok"))
            finally:
                if prev_db is None:
                    os.environ.pop("DATABASE_PATH", None)
                else:
                    os.environ["DATABASE_PATH"] = prev_db
                if prev_log is None:
                    os.environ.pop("LOG_FILE_PATH", None)
                else:
                    os.environ["LOG_FILE_PATH"] = prev_log


if __name__ == "__main__":
    unittest.main()
