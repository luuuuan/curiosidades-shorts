"""Configuração e utilidades dos agentes do canal de fundo do mar."""
import base64
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
import gemini

NOME = os.getenv("CANAL3_NOME") or "Lá no Fundo"
REFRESH_TOKEN = (os.getenv("YT3_REFRESH_TOKEN") or "").strip()
# o token só funciona com o mesmo app do Google que o gerou; se não for o dos outros canais,
# estes dois dizem qual é
CLIENT_ID = (os.getenv("YT3_CLIENT_ID") or config.YT_CLIENT_ID).strip()
CLIENT_SECRET = (os.getenv("YT3_CLIENT_SECRET") or config.YT_CLIENT_SECRET).strip()
HORA_POSTAGEM = int(os.getenv("MAR_HORA") or 18)  # horário de Brasília
PRIVADO = os.getenv("MAR_PRIVADO") == "1"  # sobe como privado, sem agendar (para testes)
ESTADO = Path(__file__).resolve().parent.parent / "estado" / "mar.json"
FILA = Path(__file__).with_name("fila.json")
CATALOGO = Path(__file__).with_name("catalogo.json")


BRASILIA = ZoneInfo("America/Sao_Paulo")
DIAS = (0, 2, 4)  # segunda, quarta e sexta


class Reprovado(RuntimeError):
    """O material não passou numa checagem: não posta e tenta outro vídeo do acervo."""


def historico() -> list[dict]:
    return json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else []


def fila() -> list[dict]:
    """Vídeos já escritos e conferidos (mar/fila.json) que ainda não foram postados, na ordem."""
    if not FILA.exists():
        return []
    feitos = {h["acervo_id"] for h in historico() if h.get("fila")}
    return [d for d in json.loads(FILA.read_text(encoding="utf-8")) if d["id"] not in feitos]


def ja_saiu_hoje() -> bool:
    """Alguém rodou à mão antes do agendamento (que o GitHub às vezes atrasa horas)."""
    # sempre em horário de Brasília: o GitHub roda em UTC, e às 21h daqui lá já é o dia seguinte
    agora = datetime.now(BRASILIA)
    if agora.weekday() not in DIAS:  # disparo tão atrasado que virou o dia
        return True
    hoje = f"{agora:%Y-%m-%d}"
    return any(h["feito_em"].startswith(hoje) for h in historico())


def registrar(item: dict) -> None:
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(historico() + [item], ensure_ascii=False, indent=1), encoding="utf-8")


def ler_json(texto: str) -> dict:
    return json.loads(texto[texto.find("{"): texto.rfind("}") + 1])


ESPERAS = (60, 180, 420)  # segundos entre as rodadas quando o Gemini está sobrecarregado


def insistir(pergunta):
    """O Gemini grátis cai por alguns minutos em horário de pico. Como o vídeo só sai às 18h,
    vale esperar em vez de perder o dia."""
    for espera in (*ESPERAS, None):
        try:
            return pergunta()
        except (gemini.GeminiErro, ValueError) as e:  # ValueError: JSON cortado no meio
            if espera is None:
                raise
            print(f"[gemini] indisponível ({str(e)[:80].strip()}); tento de novo em {espera // 60} min")
            time.sleep(espera)


def perguntar(prompt: str, fortes: bool = False, temperatura: float = 0.8) -> dict:
    modelos = config.GEMINI_CHECK_MODEL if fortes else None
    return insistir(lambda: ler_json(gemini.texto(prompt, modelos=modelos, temperatura=temperatura)))


def perguntar_com_imagens(prompt: str, imagens: list[Path]) -> dict:
    return insistir(lambda: _olhar(prompt, imagens))


def _olhar(prompt: str, imagens: list[Path]) -> dict:
    partes = [{"inline_data": {"mime_type": "image/jpeg",
                               "data": base64.b64encode(i.read_bytes()).decode()}} for i in imagens]
    corpo = {"contents": [{"role": "user", "parts": [*partes, {"text": prompt}]}],
             "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    ultimo = None
    for modelo in [m.strip() for m in config.GEMINI_CHECK_MODEL.split(",") if m.strip()]:
        try:
            r = gemini.post(f"models/{modelo}:generateContent", corpo, tentativas=1)
            return ler_json("".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"]
                                    if not p.get("thought")))
        except (gemini.GeminiErro, KeyError, IndexError, ValueError) as e:
            ultimo = e
    raise gemini.GeminiErro(f"Nenhum modelo olhou as imagens: {ultimo}")


def numeros(texto: str) -> set[str]:
    """Números de um texto, sem separador de milhar (4,934 e 4.934 viram 4934)."""
    return {re.sub(r"[.,](?=\d{3}\b)", "", n) for n in re.findall(r"\d+(?:[.,]\d+)*", texto)}


def conferir_login() -> None:
    """Testa o acesso ao YouTube antes de gastar 5 minutos fazendo o vídeo."""
    from google.auth.exceptions import RefreshError
    try:
        youtube().channels().list(part="id", mine=True).execute()
    except RefreshError as e:
        if "unauthorized_client" in str(e) or "invalid_client" in str(e):
            raise RuntimeError(
                "O YT3_REFRESH_TOKEN foi gerado com outro app do Google. Salve também os secrets "
                "YT3_CLIENT_ID e YT3_CLIENT_SECRET que apareceram junto com ele.") from e
        raise RuntimeError("O YT3_REFRESH_TOKEN venceu ou foi copiado errado. Gere outro.") from e


def youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(None, refresh_token=REFRESH_TOKEN,
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=CLIENT_ID, client_secret=CLIENT_SECRET)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)
