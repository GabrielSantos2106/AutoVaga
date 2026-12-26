# Imagem base enxuta (Debian Linux + Python 3.12)
FROM python:3.12-slim

# Variáveis de ambiente de runtime e boas práticas Python em containers
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WEB_HOST=0.0.0.0 \
    WEB_PORT=8000

WORKDIR /app

# Instala dependências primeiro para aproveitar o cache de camadas do Docker
COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install -r requirements.txt

# Cria usuário não-root (prática DevSecOps) e prepara diretórios de dados/volumes
RUN useradd --create-home --shell /bin/bash autovaga \
    && mkdir -p /app/data /app/logs /app/assets /app/credentials \
    && chown -R autovaga:autovaga /app

# Copia o código-fonte já pertencendo ao usuário não-root
COPY --chown=autovaga:autovaga . .

USER autovaga

EXPOSE 8000

# Healthcheck nativo em Python (dispensa instalar curl extra na imagem)
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/status', timeout=3)"]

CMD ["python", "app.py", "--host", "0.0.0.0", "--port", "8000"]
