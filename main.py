"""Orquestrador principal do bot de Automação de Currículos (Gmail API & Python).

Integra autenticação OAuth 2.0, persistência idempotente em SQLite, busca de
mensagens não lidas, filtragem heurística e envio de currículo em PDF dentro de
um loop agendado resiliente a falhas de rede e com desligamento gracioso.
"""

from __future__ import annotations

import argparse
import getpass
import logging
import signal
import sys
import threading
from logging.handlers import RotatingFileHandler
from types import FrameType
from typing import TYPE_CHECKING

import schedule

try:
    from google.auth.exceptions import TransportError
    from googleapiclient.errors import HttpError
except ImportError:
    TransportError = HttpError = Exception  # type: ignore[assignment,misc]

from config.settings import AppSettings, store_password_in_keyring
from src.auth import (
    AuthError,
    AuthNetworkError,
    GmailAuthenticator,
    TokenRefreshError,
)
from src.database import DatabaseError, DatabaseManager, EnvioStatus
from src.filter import DEFAULT_RECRUITING_PLATFORM_DOMAINS, ProposalFilter
from src.imap_smtp import (
    ImapGmailReader,
    SmtpGmailSender,
    verify_app_password_credentials,
)
from src.reader import GmailReader, ReaderError, ReaderNetworkError
from src.sender import AttachmentError, GmailSender, SenderError

if TYPE_CHECKING:
    from googleapiclient.discovery import Resource

logger = logging.getLogger("automacao_curriculos")


def setup_logging(settings: AppSettings) -> None:
    """Configura logging estruturado simultâneo para console e arquivo rotativo."""
    settings.log_file_path.parent.mkdir(parents=True, exist_ok=True)
    numeric_level = getattr(logging, settings.log_level, logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        filename=settings.log_file_path,
        maxBytes=5 * 1024 * 1024,  # 5 MB por arquivo
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    root_logger.handlers.clear()
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Reduz verbosidade de bibliotecas HTTP subjacentes
    logging.getLogger("googleapiclient.discovery").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def fetch_authenticated_email(service: Resource) -> str:
    """Obtém o endereço de e-mail da conta autenticada via `users.getProfile`."""
    try:
        profile = service.users().getProfile(userId="me").execute()
        return str(profile.get("emailAddress", "")).strip().lower()
    except (HttpError, TransportError, OSError) as exc:
        logger.warning("Não foi possível consultar perfil da conta Gmail: %s", exc)
        return ""


class CurriculumBotOrchestrator:
    """Coordena o pipeline completo de triagem e envio de currículos."""

    def __init__(
        self,
        settings: AppSettings,
        dry_run: bool = False,
        stop_event: threading.Event | None = None,
    ) -> None:
        self.settings = settings
        self.dry_run = dry_run
        self.stop_event = stop_event
        self.db = DatabaseManager(db_path=settings.database_path)
        self.authenticator = GmailAuthenticator(
            credentials_path=settings.credentials_path,
            token_path=settings.token_path,
            scopes=settings.gmail_scopes,
        )

    def prepare(self, interactive_auth: bool = True) -> None:
        """Inicializa o banco SQLite, valida o PDF (fora de dry-run) e garante OAuth pronto."""
        self.db.init_db()

        if not self.dry_run:
            temp_validator = GmailSender(
                service=None,  # type: ignore[arg-type]
                resume_pdf_path=self.settings.resume_pdf_path,
            )
            temp_validator.validate_resume_pdf()
            logger.info("Currículo PDF validado em '%s'.", self.settings.resume_pdf_path)

        if self.settings.use_app_password:
            verify_app_password_credentials(
                self.settings.gmail_email,
                self.settings.gmail_app_password,
            )
            logger.info(
                "Ambiente inicializado em modo Senha de App IMAP/SMTP (%s | dry_run=%s).",
                self.settings.gmail_email,
                self.dry_run,
            )
        else:
            self.authenticator.get_credentials(interactive=interactive_auth)
            logger.info("Ambiente inicializado em modo OAuth 2.0 (dry_run=%s).", self.dry_run)

    def run_cycle(self) -> dict[str, int]:
        """Executa um ciclo completo do pipeline (Polling -> Histórico -> Filtro -> Envio)."""
        logger.info("Iniciando ciclo de verificação na caixa de entrada...")
        empty_summary = {
            "enviados": 0,
            "sinalizados": 0,
            "ignorados": 0,
            "historico": 0,
            "erros": 0,
        }

        imap_reader: ImapGmailReader | None = None
        if self.settings.use_app_password:
            account_email = self.settings.gmail_email
            imap_reader = ImapGmailReader(
                email_address=account_email,
                app_password=self.settings.gmail_app_password,
                max_results=self.settings.max_results,
            )
            reader: GmailReader | ImapGmailReader = imap_reader
            sender: GmailSender | SmtpGmailSender = SmtpGmailSender(
                email_address=account_email,
                app_password=self.settings.gmail_app_password,
                resume_pdf_path=self.settings.resume_pdf_path,
                reply_body_text=self.settings.reply_body_text,
                sender_name=self.settings.sender_name,
                subject_prefix=self.settings.reply_subject_prefix,
            )
        else:
            try:
                # No loop em background usamos interactive=False para nunca travar aguardando navegador
                service = self.authenticator.build_service(interactive=False)
            except AuthNetworkError as exc:
                logger.warning(
                    "Sem conexão para renovar token OAuth neste ciclo (%s). Nova tentativa no próximo agendamento.",
                    exc,
                )
                return {**empty_summary, "erros": 1}
            except (TokenRefreshError, AuthError) as exc:
                logger.error("Erro crítico de autenticação OAuth: %s", exc)
                return {**empty_summary, "erros": 1}

            account_email = self.settings.own_email or fetch_authenticated_email(service)
            reader = GmailReader(
                service=service,
                search_query=self.settings.search_query,
                max_results=self.settings.max_results,
            )
            sender = GmailSender(
                service=service,
                resume_pdf_path=self.settings.resume_pdf_path,
                reply_body_text=self.settings.reply_body_text,
                sender_name=self.settings.sender_name,
                sender_email=account_email,
                subject_prefix=self.settings.reply_subject_prefix,
            )

        proposal_filter = ProposalFilter(
            positive_keywords=self.settings.keywords_interest,
            negative_keywords=self.settings.keywords_negative,
            own_email=account_email,
            no_reply_keywords=self.settings.keywords_no_reply,
            platform_domains=[
                *DEFAULT_RECRUITING_PLATFORM_DOMAINS,
                *self.settings.recruiting_platform_domains_extra,
            ],
        )

        try:
            return self._process_inbox_cycle(reader, proposal_filter, sender)
        finally:
            if imap_reader is not None:
                imap_reader.close()

    def _process_inbox_cycle(
        self,
        reader: GmailReader | ImapGmailReader,
        proposal_filter: ProposalFilter,
        sender: GmailSender | SmtpGmailSender,
    ) -> dict[str, int]:
        """Executa polling, filtro, sinalização e resposta com recursos já abertos."""
        empty_summary = {
            "enviados": 0,
            "sinalizados": 0,
            "ignorados": 0,
            "historico": 0,
            "erros": 0,
        }

        # 1. Polling das mensagens não lidas
        try:
            summaries = reader.list_unread_summaries()
        except ReaderNetworkError as exc:
            logger.warning(
                "Oscilação de rede ao listar mensagens (%s). Ciclo adiado.",
                exc,
            )
            return {**empty_summary, "erros": 1}
        except ReaderError as exc:
            logger.error("Falha ao listar mensagens no Gmail: %s", exc)
            return {**empty_summary, "erros": 1}

        if not summaries:
            logger.info("Nenhuma mensagem não lida encontrada neste ciclo.")
            return empty_summary

        sent_count = 0
        flagged_count = 0
        ignored_count = 0
        skipped_history_count = 0
        error_count = 0

        for summary in summaries:
            if self.stop_event is not None and self.stop_event.is_set():
                logger.info("Encerramento solicitado; interrompendo leitura dos demais itens do lote.")
                break

            msg_id = summary.message_id

            try:
                # 2. Verificação estrita de histórico antes de baixar o corpo
                if self.db.is_message_processed(msg_id):
                    skipped_history_count += 1
                    logger.debug(
                        "Mensagem '%s' já consta no SQLite; ignorando reprocessamento.",
                        msg_id,
                    )
                    continue

                # 3. Extração do conteúdo e triagem heurística
                email_data = reader.get_message_details(msg_id)
                evaluation = proposal_filter.evaluate(email_data)

                if evaluation.should_flag:
                    # Vaga real sem resposta automática (LinkedIn, Gupy, rejeições...):
                    # aplica label e mantém como não lida para candidatura manual.
                    if self.dry_run:
                        logger.info(
                            "[DRY-RUN] Sinalizaria '%s' (%s) com a label '%s' -> %s",
                            email_data.subject,
                            email_data.sender,
                            self.settings.flag_label,
                            evaluation.reason,
                        )
                    else:
                        reader.add_label(msg_id, self.settings.flag_label)
                        self.db.register_envio(
                            message_id=msg_id,
                            thread_id=email_data.thread_id,
                            remetente=email_data.sender or "desconhecido",
                            assunto=email_data.subject,
                            status=EnvioStatus.SINALIZADO,
                        )
                    flagged_count += 1
                    continue

                if not evaluation.is_approved:
                    logger.info(
                        "Mensagem '%s' (%s) ignorada -> %s",
                        msg_id,
                        email_data.effective_reply_email or email_data.sender,
                        evaluation.reason,
                    )
                    if not self.dry_run:
                        self.db.register_envio(
                            message_id=msg_id,
                            thread_id=email_data.thread_id,
                            remetente=email_data.sender or "desconhecido",
                            assunto=email_data.subject,
                            status=EnvioStatus.IGNORADO,
                        )
                    ignored_count += 1
                    continue

                # 4 & 5. Composição MIME, Envio, Persistência SQLite e Remoção de UNREAD
                if self.dry_run:
                    logger.info(
                        "[DRY-RUN] Proposta aprovada! Enviaria currículo para '%s' | Assunto: '%s' | Motivo: %s",
                        email_data.effective_reply_email,
                        email_data.subject,
                        evaluation.reason,
                    )
                    sent_count += 1
                    continue

                try:
                    sender.send_reply(email_data)
                except AttachmentError as exc:
                    logger.error(
                        "Envio abortado por problema no PDF ('%s'). Corrija o arquivo antes do próximo ciclo.",
                        exc,
                    )
                    error_count += 1
                    break
                except SenderError as exc:
                    logger.error(
                        "Falha ao enviar resposta para mensagem '%s': %s",
                        msg_id,
                        exc,
                    )
                    # Registra ERRO no SQLite garantindo idempotência contra reenvios ambíguos
                    self.db.register_envio(
                        message_id=msg_id,
                        thread_id=email_data.thread_id,
                        remetente=email_data.effective_reply_email or email_data.sender,
                        assunto=email_data.subject,
                        status=EnvioStatus.ERRO,
                    )
                    error_count += 1
                    continue

                # Persiste ENVIADO imediatamente após o disparo bem-sucedido (idempotência absoluta)
                self.db.register_envio(
                    message_id=msg_id,
                    thread_id=email_data.thread_id,
                    remetente=email_data.effective_reply_email or email_data.sender,
                    assunto=email_data.subject,
                    status=EnvioStatus.ENVIADO,
                )
                sent_count += 1

                # Remove a label UNREAD (falha de rede aqui não afeta a idempotência já gravada no banco)
                try:
                    reader.mark_as_read(msg_id)
                except ReaderError as exc:
                    logger.warning(
                        "Resposta enviada e salva no SQLite, mas falhou ao remover UNREAD de '%s': %s",
                        msg_id,
                        exc,
                    )

            except ReaderNetworkError as exc:
                logger.warning(
                    "Falha de rede ao ler mensagem '%s' (%s). Será retentada no próximo ciclo.",
                    msg_id,
                    exc,
                )
            except (ReaderError, DatabaseError) as exc:
                logger.error("Erro ao processar mensagem '%s': %s", msg_id, exc)
                error_count += 1
            except Exception as exc:
                logger.exception("Erro inesperado ao processar mensagem '%s': %s", msg_id, exc)
                error_count += 1

        logger.info(
            "Ciclo finalizado | enviados=%d | sinalizados=%d | ignorados=%d | ja_no_historico=%d | erros=%d",
            sent_count,
            flagged_count,
            ignored_count,
            skipped_history_count,
            error_count,
        )
        return {
            "enviados": sent_count,
            "sinalizados": flagged_count,
            "ignorados": ignored_count,
            "historico": skipped_history_count,
            "erros": error_count,
        }


def parse_args() -> argparse.Namespace:
    """Interpreta argumentos de linha de comando para operação flexível."""
    parser = argparse.ArgumentParser(
        description="Bot de Automação de Triagem e Envio de Currículos via Gmail API.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Executa apenas um ciclo de verificação e encerra (útil para testes ou cron).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula leitura e filtragem sem enviar e-mails nem alterar banco/labels.",
    )
    parser.add_argument(
        "--auth-only",
        action="store_true",
        help="Apenas gera/valida credenciais (Senha de App ou OAuth 2.0) e encerra.",
    )
    parser.add_argument(
        "--store-password",
        action="store_true",
        help="Salva/atualiza a Senha de App do Gmail no cofre criptografado do SO (keyring).",
    )
    return parser.parse_args()


def main() -> int:
    """Ponto de entrada principal com loop agendado e desligamento gracioso."""
    args = parse_args()
    settings = AppSettings.from_env()
    setup_logging(settings)

    if args.store_password:
        email_addr = settings.gmail_email or input("Digite seu e-mail Gmail: ").strip().lower()
        secret_pwd = getpass.getpass(f"Digite a Senha de App (16 letras) para {email_addr}: ")
        try:
            verify_app_password_credentials(email_addr, secret_pwd)
            store_password_in_keyring(email_addr, secret_pwd)
            logger.info(
                "Senha de App validada e armazenada com segurança no cofre do SO para '%s'. "
                "Você já pode deixar GMAIL_APP_PASSWORD vazia no .env!",
                email_addr,
            )
            return 0
        except (AuthError, ValueError) as exc:
            logger.error("Não foi possível salvar a senha no cofre: %s", exc)
            return 1

    if args.auth_only:
        try:
            if settings.use_app_password:
                verify_app_password_credentials(
                    settings.gmail_email,
                    settings.gmail_app_password,
                )
                logger.info(
                    "Login IMAP validado com sucesso via Senha de App para '%s'!",
                    settings.gmail_email,
                )
                return 0

            auth = GmailAuthenticator(
                credentials_path=settings.credentials_path,
                token_path=settings.token_path,
                scopes=settings.gmail_scopes,
            )
            creds = auth.get_credentials(interactive=True)
            logger.info(
                "Autenticação concluída com sucesso! Token salvo em '%s' (refresh_token=%s).",
                settings.token_path,
                bool(creds.refresh_token),
            )
            return 0
        except AuthError as exc:
            logger.error("Falha na autenticação: %s", exc)
            return 1

    stop_event = threading.Event()
    orchestrator = CurriculumBotOrchestrator(
        settings=settings,
        dry_run=args.dry_run,
        stop_event=stop_event,
    )

    try:
        orchestrator.prepare(interactive_auth=True)
    except (AuthError, AttachmentError, DatabaseError) as exc:
        logger.error("Falha na validação inicial do ambiente: %s", exc)
        return 1

    if args.once:
        orchestrator.run_cycle()
        return 0

    def _handle_shutdown(signum: int, _frame: FrameType | None) -> None:
        sig_name = signal.Signals(signum).name
        logger.info("Sinal %s recebido. Encerrando o agendador de forma segura...", sig_name)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_shutdown)
    signal.signal(signal.SIGTERM, _handle_shutdown)

    # Executa uma verificação imediata na subida e agenda as próximas a cada N minutos
    orchestrator.run_cycle()

    interval = settings.check_interval_minutes
    schedule.clear()
    schedule.every(interval).minutes.do(orchestrator.run_cycle)
    logger.info(
        "Agendador ativo: verificando novas mensagens a cada %d minuto(s). Pressione Ctrl+C para parar.",
        interval,
    )

    while not stop_event.is_set():
        try:
            schedule.run_pending()
        except Exception as exc:
            logger.exception("Exceção não tratada no loop do agendador: %s", exc)
        stop_event.wait(timeout=1.0)

    schedule.clear()
    logger.info("Bot encerrado com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
