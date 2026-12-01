"""Módulo de autenticação Google OAuth 2.0 para a Gmail API.

Responsável por carregar, validar, gerar e renovar automaticamente o arquivo
`token.json` a partir do `credentials.json`, garantindo segurança sem senhas
hardcoded e resiliência a falhas de rede durante a execução autônoma.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

from dotenv import load_dotenv
try:
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
except ImportError:  # Permite usar AuthError/AuthNetworkError no modo Senha de App sem libs OAuth
    RefreshError = TransportError = Exception  # type: ignore[assignment,misc]
    Request = Credentials = InstalledAppFlow = build = None  # type: ignore[assignment,misc]

if TYPE_CHECKING:
    from googleapiclient.discovery import Resource

logger = logging.getLogger(__name__)

DEFAULT_CREDENTIALS_PATH = Path("credentials/credentials.json")
DEFAULT_TOKEN_PATH = Path("credentials/token.json")
DEFAULT_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
)


class AuthError(Exception):
    """Exceção base para erros de autenticação OAuth 2.0."""


class CredentialsNotFoundError(AuthError):
    """Lançada quando o arquivo `credentials.json` do Google Cloud não é encontrado."""


class TokenRefreshError(AuthError):
    """Lançada quando o `token.json` está expirado/revogado e não pode ser renovado."""


class AuthNetworkError(AuthError):
    """Lançada em falhas transitórias de rede ao comunicar com os servidores OAuth do Google."""


def _parse_scopes_from_env(raw_scopes: str | None) -> list[str]:
    """Converte a string de escopos separada por vírgula do `.env` em lista limpa."""
    if not raw_scopes:
        return list(DEFAULT_SCOPES)
    parsed = [scope.strip() for scope in raw_scopes.split(",") if scope.strip()]
    return parsed or list(DEFAULT_SCOPES)


class GmailAuthenticator:
    """Gerenciador do ciclo de vida de credenciais OAuth 2.0 da Gmail API."""

    def __init__(
        self,
        credentials_path: str | Path | None = None,
        token_path: str | Path | None = None,
        scopes: Sequence[str] | None = None,
    ) -> None:
        """Inicializa os caminhos de credenciais e escopos OAuth 2.0.

        Args:
            credentials_path: Caminho do `credentials.json` baixado do Google Cloud Console.
            token_path: Caminho onde o `token.json` autorizado será persistido.
            scopes: Lista de escopos exigidos pela aplicação.
        """
        resolved_creds = (
            credentials_path
            or os.getenv("GOOGLE_CREDENTIALS_PATH")
            or DEFAULT_CREDENTIALS_PATH
        )
        resolved_token = (
            token_path
            or os.getenv("GOOGLE_TOKEN_PATH")
            or DEFAULT_TOKEN_PATH
        )

        self.credentials_path: Path = Path(resolved_creds)
        self.token_path: Path = Path(resolved_token)
        self.scopes: list[str] = (
            list(scopes)
            if scopes is not None
            else _parse_scopes_from_env(os.getenv("GMAIL_SCOPES"))
        )

    def get_credentials(
        self,
        interactive: bool = True,
        open_browser: bool = True,
    ) -> Credentials:
        """Obtém credenciais OAuth 2.0 válidas, renovando ou gerando `token.json` se necessário.

        Args:
            interactive: Se `True`, abre o fluxo local de autorização caso não exista
                um token válido ou renovável. Defina `False` em loops autônomos em
                background caso queira falhar rapidamente sem aguardar navegador.
            open_browser: Se `True`, tenta abrir automaticamente o navegador padrão
                durante o fluxo inicial OAuth 2.0.

        Returns:
            Instância autenticada e válida de `google.oauth2.credentials.Credentials`.

        Raises:
            CredentialsNotFoundError: Se for necessário autenticar e `credentials.json` não existir.
            TokenRefreshError: Se a renovação falhar e `interactive=False`.
            AuthNetworkError: Se houver falha de conectividade durante a renovação do token.
            AuthError: Para demais falhas inesperadas no fluxo OAuth 2.0.
        """
        creds = self._load_existing_token()

        if creds is not None and creds.valid:
            logger.debug("Credenciais carregadas e válidas em '%s'.", self.token_path)
            return creds

        if creds is not None and creds.refresh_token:
            refreshed = self._refresh_token(creds)
            if refreshed is not None:
                self._save_token(refreshed)
                return refreshed
            if not interactive:
                raise TokenRefreshError(
                    f"Não foi possível renovar '{self.token_path}' automaticamente e "
                    "o modo interativo está desativado. Execute 'python -m src.auth' "
                    "para reautorizar a conta."
                )

        if not interactive:
            raise TokenRefreshError(
                f"Token ausente ou inválido em '{self.token_path}' (modo não interativo). "
                "Execute 'python -m src.auth' manualmente uma vez para gerar o token.json."
            )

        new_creds = self._run_oauth_flow(open_browser=open_browser)
        self._save_token(new_creds)
        return new_creds

    def build_service(self, interactive: bool = True) -> Resource:
        """Constrói e retorna o cliente autenticado da Gmail API v1.

        Args:
            interactive: Repassado para `get_credentials()`.

        Returns:
            Objeto `Resource` da Gmail API v1 pronto para chamadas REST.
        """
        creds = self.get_credentials(interactive=interactive)
        try:
            service: Resource = build(
                "gmail",
                "v1",
                credentials=creds,
                cache_discovery=False,
            )
            return service
        except Exception as exc:
            logger.error("Falha ao inicializar cliente Gmail API v1: %s", exc)
            raise AuthError(f"Erro ao construir serviço Gmail API: {exc}") from exc

    def _load_existing_token(self) -> Credentials | None:
        """Lê e valida a integridade estrutural e os escopos do `token.json` existente."""
        if not self.token_path.exists():
            logger.info("Arquivo '%s' ainda não encontrado.", self.token_path)
            return None

        try:
            creds = Credentials.from_authorized_user_file(
                str(self.token_path),
                self.scopes,
            )
        except (ValueError, json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "Arquivo de token '%s' corrompido ou ilegível (%s). Será necessário regerar.",
                self.token_path,
                exc,
            )
            return None

        if not creds.has_scopes(self.scopes):
            logger.warning(
                "O token em '%s' não contempla todos os escopos exigidos (%s). "
                "Nova autorização será solicitada.",
                self.token_path,
                ", ".join(self.scopes),
            )
            return None

        return creds

    def _refresh_token(self, creds: Credentials) -> Credentials | None:
        """Tenta renovar silenciosamente um token expirado usando o `refresh_token`."""
        logger.info("Token OAuth expirado. Renovando automaticamente via refresh_token...")
        try:
            creds.refresh(Request())
            logger.info("Token OAuth renovado com sucesso.")
            return creds
        except TransportError as exc:
            logger.error("Erro de rede ao tentar renovar o token OAuth: %s", exc)
            raise AuthNetworkError(
                f"Falha de conexão ao renovar token OAuth 2.0: {exc}"
            ) from exc
        except RefreshError as exc:
            logger.warning(
                "Refresh token expirado ou revogado no Google (%s).",
                exc,
            )
            return None

    def _run_oauth_flow(self, open_browser: bool = True) -> Credentials:
        """Executa o fluxo OAuth 2.0 local (`InstalledAppFlow`) a partir do `credentials.json`."""
        if not self.credentials_path.exists():
            raise CredentialsNotFoundError(
                f"Arquivo OAuth '{self.credentials_path}' não encontrado. "
                "Baixe o JSON de credenciais (OAuth Client ID - Desktop App) no "
                "Google Cloud Console e salve nesse caminho."
            )

        logger.info(
            "Iniciando fluxo de autorização Google OAuth 2.0 usando '%s'...",
            self.credentials_path,
        )
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.credentials_path),
                self.scopes,
            )
            creds: Credentials = flow.run_local_server(
                port=0,
                access_type="offline",
                prompt="consent",
                open_browser=open_browser,
            )
            logger.info("Autorização OAuth 2.0 concluída com sucesso.")
            return creds
        except (ValueError, json.JSONDecodeError) as exc:
            raise AuthError(
                f"O arquivo '{self.credentials_path}' não é um JSON de credenciais "
                f"OAuth 2.0 válido (Desktop App): {exc}"
            ) from exc
        except OSError as exc:
            raise AuthError(
                f"Falha ao abrir servidor local para callback OAuth 2.0: {exc}"
            ) from exc

    def _save_token(self, creds: Credentials) -> None:
        """Salva o `token.json` de forma atômica e aplica permissão restrita em sistemas Linux."""
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.token_path.with_suffix(".json.tmp")

        try:
            temp_path.write_text(creds.to_json(), encoding="utf-8")
            if os.name == "posix":
                os.chmod(temp_path, 0o600)
            temp_path.replace(self.token_path)
            logger.info("Token OAuth persistido com segurança em '%s'.", self.token_path)
        except OSError as exc:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise AuthError(
                f"Não foi possível salvar o token em '{self.token_path}': {exc}"
            ) from exc


def get_gmail_service(
    credentials_path: str | Path | None = None,
    token_path: str | Path | None = None,
    scopes: Sequence[str] | None = None,
    interactive: bool = True,
) -> Resource:
    """Atalho funcional para obter o cliente autenticado da Gmail API v1."""
    authenticator = GmailAuthenticator(
        credentials_path=credentials_path,
        token_path=token_path,
        scopes=scopes,
    )
    return authenticator.build_service(interactive=interactive)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    load_dotenv()

    try:
        auth = GmailAuthenticator()
        validated_creds = auth.get_credentials(interactive=True)
        logger.info(
            "Autenticação validada! Token ativo=%s | Refresh token presente=%s",
            validated_creds.valid,
            bool(validated_creds.refresh_token),
        )
    except AuthError as err:
        logger.error("Falha na autenticação: %s", err)
        raise SystemExit(1) from err
