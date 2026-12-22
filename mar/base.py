"""Configuração e utilidades dos agentes do canal de fundo do mar."""
import base64
import json
import os
import re
from pathlib import Path

import config
import gemini

NOME = os.getenv("CANAL3_NOME") or "Lá no Fundo"
REFRESH_TOKEN = (os.getenv("YT3_REFRESH_TOKEN") or "").strip()
HORA_POSTAGEM = int(os.getenv("MAR_HORA") or 18)  # horário de Brasília
PRIVADO = os.getenv("MAR_PRIVADO") == "1"  # sobe como privado, sem agendar (para testes)
ESTADO = Path(__file__).resolve().parent.parent / "estado" / "mar.json"
CATALOGO = Path(__file__).with_name("catalogo.json")


class Reprovado(RuntimeError):
    """O material não passou numa checagem: não posta e tenta outro vídeo do acervo."""


def historico() -> list[dict]:
    return json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else []


def registrar(item: dict) -> None:
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(historico() + [item], ensure_ascii=False, indent=1), encoding="utf-8")


def ler_json(texto: str) -> dict:
    return json.loads(texto[texto.find("{"): texto.rfind("}") + 1])


def perguntar(prompt: str, fortes: bool = False, temperatura: float = 0.8) -> dict:
    modelos = config.GEMINI_CHECK_MODEL if fortes else None
    return ler_json(gemini.texto(prompt, modelos=modelos, temperatura=temperatura))


def perguntar_com_imagens(prompt: str, imagens: list[Path]) -> dict:
    partes = [{"inline_data": {"mime_type": "image/jpeg",
                               "data": base64.b64encode(i.read_bytes()).decode()}} for i in imagens]
    corpo = {"contents": [{"role": "user", "parts": [*partes, {"text": prompt}]}],
             "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    ultimo = None
    for modelo in [m.strip() for m in config.GEMINI_CHECK_MODEL.split(",") if m.strip()]:
        try:
            r = gemini.post(f"models/{modelo}:generateContent", corpo, tentativas=2)
            return ler_json("".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"]
                                    if not p.get("thought")))
        except (gemini.GeminiErro, KeyError, IndexError, ValueError) as e:
            ultimo = e
    raise gemini.GeminiErro(f"Nenhum modelo olhou as imagens: {ultimo}")


def numeros(texto: str) -> set[str]:
    """Números de um texto, sem separador de milhar (4,934 e 4.934 viram 4934)."""
    return {re.sub(r"[.,](?=\d{3}\b)", "", n) for n in re.findall(r"\d+(?:[.,]\d+)*", texto)}


def youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(None, refresh_token=REFRESH_TOKEN,
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=config.YT_CLIENT_ID, client_secret=config.YT_CLIENT_SECRET)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)
