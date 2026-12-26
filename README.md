# AutoVaga — Automação Inteligente de Triagem, Envio de Currículos & Servidor MCP

> **Live Demo Interativa (Vercel):** https://autovaga.vercel.app *(sandbox com dados simulados para testar o painel web sem expor credenciais)*

Plataforma autônoma em **Python 3.11+** para monitorar propostas e alertas de vagas via Gmail (**IMAP/SMTP com Senha de App** ou **OAuth 2.0 Gmail API**), aplicar triagem heurística anti-spam, sinalizar vagas de plataformas (LinkedIn, Indeed, Glassdoor, Gupy...), garantir **idempotência estrita** com **SQLite (WAL)** e integrar diretamente com agentes de IA via **Model Context Protocol (MCP)**.

---

## Arquitetura Modular

```text
AutoVaga/
├── assets/                 # Currículo em PDF (ignorado pelo Git)
├── config/
│   └── settings.py         # Carregamento e validação centralizada do .env
├── credentials/            # Credenciais OAuth 2.0 opcionais (ignorado pelo Git)
├── data/                   # Banco SQLite concorrente historico.db em modo WAL (ignorado pelo Git)
├── logs/                   # Logs rotativos estruturados (ignorado pelo Git)
├── src/
│   ├── auth.py             # Fluxo Google OAuth 2.0 e renovação automática de token
│   ├── database.py         # Persistência SQLite (WAL) e controle estrito de idempotência
│   ├── filter.py           # Motor heurístico, normalização Unicode e suporte a ~85 plataformas/ATS
│   ├── imap_smtp.py        # Cliente nativo Gmail IMAP/SMTP (TLS) via Senha de App (BODY.PEEK + Labels)
│   ├── job_extractor.py    # Extração e limpeza de URLs diretas de vagas a partir de alertas HTML
│   ├── mcp_server.py       # Servidor MCP JSON-RPC 2.0 (Stdio) para controle por agentes de IA
│   ├── reader.py           # Leitura via Gmail API v1, parsing MIME/RFC 2822 e limpeza HTML
│   ├── sender.py           # Composição MIME com validação binária de PDF (%PDF-) e threading
│   └── web/                # Interface Web Local (FastAPI + HTML/Tailwind/JS + proteção anti-CSRF)
├── .env.example            # Template documentado de variáveis de ambiente
├── .dockerignore           # Isolamento de segredos, banco local e currículos no build Docker
├── .github/workflows/ci.yml # Pipeline CI (pytest + build/smoke-test Docker em Linux)
├── Dockerfile              # Imagem enxuta Python 3.12 (non-root + healthcheck nativo)
├── docker-compose.yml      # Orquestração com volumes persistentes (data, logs e assets:ro)
├── tests/                  # Testes unitários e de integração da API FastAPI
├── app.py                  # Ponto de entrada do Painel Web Local (FastAPI + agendador integrado)
├── main.py                 # Orquestrador CLI com agendador e desligamento gracioso
└── requirements.txt        # Dependências do projeto
```

---

## Funcionalidades Principais

- **Triagem Inteligente em 3 Destinos:**
  - `ENVIADO`: Contato humano direto de recrutador/empresa recebe resposta automática encadeada na thread com o currículo em PDF anexado.
  - `SINALIZADO`: Alertas de plataformas (`LinkedIn`, `Indeed`, `Glassdoor`, `Gupy`, etc.) recebem a label `AutoVaga/Vagas` no Gmail mantendo o status de não lido.
  - `IGNORADO`: Newsletters, marketing, auto-respostas (`Auto-Submitted`) e notificações sem contexto de recrutamento são descartados silenciosamente.
- **Servidor MCP Integrado (`src/mcp_server.py`):**
  - Expõe `autovaga_resumo`, `autovaga_listar_vagas`, `autovaga_extrair_vagas_email`, `autovaga_rodar_ciclo`, `autovaga_enviar_curriculo` e `autovaga_atualizar_status` via JSON-RPC 2.0 Stdio.

---

## Configuração Rápida (Linux / Kali Linux / Windows)

### 1. Clonar e instalar dependências

```bash
git clone https://github.com/GabrielSantos2106/AutoVaga.git
cd AutoVaga
python3 -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configurar `.env` e Currículo

1. Copie `.env.example` para `.env`:
   ```bash
   cp .env.example .env
   ```
2. **Modo Simples (Recomendado — Senha de App Google):**
   - Gere uma Senha de App de 16 letras em `https://myaccount.google.com/apppasswords` e preencha `GMAIL_EMAIL` e `GMAIL_APP_PASSWORD` no `.env`.
   - *(Alternativa: para OAuth 2.0 Gmail API, salve `credentials/credentials.json` e rode `python main.py --auth-only`.)*
3. Salve seu currículo em `assets/curriculo.pdf`.

### 3. Executar

```bash
# Modo App / Interface Gráfica Web Local (Recomendado):
python app.py
# Acesse http://127.0.0.1:8000 (configure e-mail, Senha de App no cofre e upload do PDF direto pela tela)
# Para acessar do celular via Tailscale/rede local:
python app.py --host 0.0.0.0 --port 8000

# --- Ou via linha de comando (CLI) ---
# Validar credenciais:
python main.py --auth-only

# Simular ciclo sem enviar e-mails:
python main.py --dry-run --once

# Iniciar monitoramento contínuo agendado via terminal:
python main.py
```

### 4. Executar via Docker (Linux / Windows / macOS) e Testes

```bash
# Subir o painel web em container isolado (com volumes persistentes para data/, logs/ e assets/):
docker compose up -d --build

# Rodar a suíte de testes localmente:
python -m unittest discover -s tests -v
```

---

## Integração MCP (Google Antigravity / Clientes MCP)

Adicione ao seu `mcp_config.json`:

```json
{
  "mcpServers": {
    "autovaga": {
      "command": "/caminho/para/AutoVaga/.venv/bin/python",
      "args": ["/caminho/para/AutoVaga/src/mcp_server.py"],
      "env": { "PYTHONUTF8": "1" }
    }
  }
}
```
