"""Prepara o ambiente antes de importar os módulos do robô.

O config.py exige GEMINI_API_KEY e lê o .env da pasta: aqui tudo é falso e nada sai pra
internet. Rode com:  py -m pytest
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# valores falsos; setdefault não é usado de propósito: o .env de verdade nunca entra nos testes
for nome, valor in {
    "GEMINI_API_KEY": "chave-falsa-de-teste",
    "LLM_PROVIDER": "gemini",
    "TTS_PROVIDER": "gemini",
    "IMAGE_PROVIDER": "cloudflare",
    "TELEGRAM_BOT_TOKEN": "",
    "TELEGRAM_CHAT_ID": "",
    "YT_CLIENT_ID": "",
    "YT_CLIENT_SECRET": "",
    "YT_REFRESH_TOKEN": "",
    "YT2_REFRESH_TOKEN": "",
    "OPENAI_API_KEY": "",
    "DRY_RUN": "true",
}.items():
    os.environ[nome] = valor
