# AutoVaga — Automação de Triagem e Envio de Currículos (Gmail API & Python)

Bot autônomo em **Python 3.11+** para monitorar propostas profissionais recebidas via Gmail, filtrar oportunidades reais com heurísticas anti-spam, registrar o histórico em **SQLite** com garantia estrita de **idempotência** (zero respostas duplicadas) e responder automaticamente com o currículo em anexo (**PDF**).

---

## Arquitetura Modular

```text
AutoVaga/
├── assets/                 # Currículo em PDF (ex: curriculo.pdf - ignorado pelo Git)
├── config/
│   └── settings.py         # Carregamento e validação centralizada do .env
├── credentials/            # credentials.json e token.json OAuth 2.0 (ignorado pelo Git)
├── data/                   # Banco SQLite local historico.db (ignorado pelo Git)
├── logs/                   # Logs rotativos estruturados (ignorado pelo Git)
├── src/
│   ├── auth.py             # Fluxo Google OAuth 2.0 e renovação silenciosa do token
│   ├── database.py         # Persistência SQLite e bloqueio de duplicidade (envios)
│   ├── reader.py           # Busca in:inbox is:unread, parsing MIME/RFC 2822 e limpeza HTML
│   ├── filter.py           # Regex de palavras-chave, normalização de acentos e anti-loop
│   └── sender.py           # Montagem MIME com anexo PDF validado e envio em base64url
├── .env.example            # Modelo de configuração de variáveis de ambiente
├── main.py                 # Orquestrador principal com agendador e desligamento seguro
└── requirements.txt        # Dependências do projeto
```

---

## Configuração Rápida (Linux / Kali Linux / Windows)

### 1. Clonar e criar o ambiente virtual

**No Kali Linux / Ubuntu / Debian:**
```bash
git clone https://github.com/GabrielSantos2106/AutoVaga.git
cd AutoVaga
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**No Windows (PowerShell):**
```powershell
git clone https://github.com/GabrielSantos2106/AutoVaga.git
cd AutoVaga
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configurar variáveis e credenciais

1. Copie `.env.example` para `.env` e personalize seu nome, palavras-chave e mensagem:
   ```bash
   cp .env.example .env
   ```
2. No **Google Cloud Console**, ative a **Gmail API**, crie uma credencial **OAuth 2.0 Client ID (Desktop App)** e salve o arquivo baixado em:
   `credentials/credentials.json`
3. Coloque seu currículo em PDF em:
   `assets/curriculo.pdf`

### 3. Gerar o `token.json` (apenas na primeira vez)

```bash
python main.py --auth-only
```

### 4. Testar em modo seguro (sem enviar e-mails)

```bash
python main.py --dry-run --once
```

### 5. Executar em loop agendado

```bash
python main.py
```
