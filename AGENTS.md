# AGENTS.md — Diretrizes do Repositório AutoVaga

## Visão Geral
`AutoVaga` é um bot autônomo em Python 3.11+ para triagem de vagas via Gmail (IMAP/SMTP com Senha de App ou OAuth 2.0), persistência idempotente em SQLite (`WAL`) e integração com agentes via Servidor MCP (`src/mcp_server.py`).

## Comandos de Verificação (sempre rodar após editar código)
- **Sintaxe:** `.venv\Scripts\python.exe -m py_compile main.py app.py config\settings.py src\*.py src\web\*.py` (Linux: `.venv/bin/python -m py_compile main.py app.py config/settings.py src/*.py src/web/*.py`)
- **Painel Web (GUI local):** `.venv\Scripts\python.exe app.py` (acesse `http://127.0.0.1:8000`; use `--host 0.0.0.0` para Tailscale/rede)
- **Teste seguro sem envio (Dry-Run):** `.venv\Scripts\python.exe main.py --dry-run --once`
- **Validar credenciais:** `.venv\Scripts\python.exe main.py --auth-only`
- **Salvar/trocar senha no cofre do SO:** `.venv\Scripts\python.exe main.py --store-password`

## Regras de Arquitetura e Segurança (NUNCA violar)
1. **Zero segredos hardcoded:** Nunca gravar senhas, tokens, CPF ou dados pessoais em arquivos versionados, logs ou código. Credenciais ficam no cofre nativo do SO (`keyring`) ou em `.env` (ignorado pelo Git).
2. **Idempotência estrita:** Nunca remover a verificação `db.is_message_processed(message_id)` antes de baixar/responder mensagens.
3. **Preservar estado de leitura em triagem:** Leituras IMAP devem usar sempre `BODY.PEEK[]` para não marcar e-mails pessoais ou `SINALIZADO` como lidos acidentalmente.
4. **Protocolo MCP Stdio:** Em `src/mcp_server.py`, `stdout` é exclusivo para frames JSON-RPC UTF-8; todo log deve ir apenas para `logs/mcp_server.log`.
5. **Portabilidade Windows + Kali Linux:** Usar sempre `pathlib.Path` ancorado em `PROJECT_ROOT` e evitar dependências específicas de um único SO.
