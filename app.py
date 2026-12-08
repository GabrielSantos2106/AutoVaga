"""Ponto de entrada da Interface Web Local (Dashboard) do AutoVaga.

Sobe o servidor FastAPI/Uvicorn com o controlador de agendador integrado:
- Padrão seguro: escuta apenas em `127.0.0.1:8000`.
- Para acesso pelo celular via Tailscale/rede local: `python app.py --host 0.0.0.0 --port 8000`.
- Para abrir o navegador automaticamente (opcional): `python app.py --open`.
"""

from __future__ import annotations

import argparse
import os
import threading
import time
import webbrowser

import uvicorn

from src.web.api import create_app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AutoVaga — Painel Web Local e Controle do Bot de Currículos.",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("WEB_HOST", "127.0.0.1"),
        help="Endereço de bind do servidor (padrão: 127.0.0.1; use 0.0.0.0 para Tailscale/rede).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("WEB_PORT", "8000")),
        help="Porta HTTP do servidor (padrão: 8000).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Abre automaticamente o dashboard no navegador padrão após iniciar.",
    )
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Inicia automaticamente o agendador periódico ao abrir o painel (padrão: inicia pausado).",
    )
    return parser.parse_args()


def _open_browser_later(url: str) -> None:
    time.sleep(1.2)
    webbrowser.open(url)


def main() -> int:
    args = parse_args()
    app = create_app(auto_start_bot=args.autostart)

    if args.open:
        target_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
        url = f"http://{target_host}:{args.port}"
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
