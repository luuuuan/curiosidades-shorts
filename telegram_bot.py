"""Comunicação com o bot do Telegram (API oficial de bots).

Para descobrir o seu chat id: mande qualquer mensagem pro bot e rode
    py telegram_bot.py
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import config

TIMEOUT = 120


def _url(metodo: str) -> str:
    return f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{metodo}"


def chamar(metodo: str, **params) -> dict:
    dados = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
             for k, v in params.items() if v is not None}
    req = urllib.request.Request(_url(metodo), data=urllib.parse.urlencode(dados).encode())
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            resposta = json.loads(r.read())
    except urllib.error.HTTPError as e:
        resposta = json.loads(e.read() or b"{}")
    if not resposta.get("ok"):
        raise RuntimeError(f"Telegram {metodo}: {resposta.get('description')}")
    return resposta["result"]


def botoes(video_id: str) -> dict:
    """Um botão de aprovar para cada canal configurado + refazer."""
    postar = [{"text": f"✅ {config.CANAL1_NOME}", "callback_data": f"ok:{video_id}:1"}]
    if config.YOUTUBE2_OK:
        postar.append({"text": f"✅ {config.CANAL2_NOME}", "callback_data": f"ok:{video_id}:2"})
    return {"inline_keyboard": [postar, [
        {"text": "✏️ Refazer", "callback_data": f"refazer:{video_id}"},
    ]]}


def botao_tentar(pid: str) -> dict:
    return {"inline_keyboard": [[{"text": "🔁 Tentar de novo", "callback_data": f"tentar:{pid}"}]]}


def enviar_video(caminho: Path, legenda: str, markup: dict | None = None) -> dict:
    import requests

    dados = {"chat_id": config.TELEGRAM_CHAT_ID, "caption": legenda[:1024],
             "supports_streaming": "true"}
    if markup:
        dados["reply_markup"] = json.dumps(markup)
    with open(caminho, "rb") as f:
        r = requests.post(_url("sendVideo"), data=dados, files={"video": f}, timeout=300)
    resposta = r.json()
    if not resposta.get("ok"):
        raise RuntimeError(f"Telegram sendVideo: {resposta.get('description')}")
    return resposta["result"]


def enviar_foto(caminho: Path, legenda: str = "") -> dict:
    import requests

    dados = {"chat_id": config.TELEGRAM_CHAT_ID, "caption": legenda[:1024],
             "disable_notification": "true"}
    with open(caminho, "rb") as f:
        r = requests.post(_url("sendPhoto"), data=dados, files={"photo": f}, timeout=120)
    resposta = r.json()
    if not resposta.get("ok"):
        raise RuntimeError(f"Telegram sendPhoto: {resposta.get('description')}")
    return resposta["result"]


BOTAO_NOVO = "🎬 Novo vídeo"
BOTAO_CORTES = "✂️ Cortes"
BOTAO_AJUDA = "❓ Ajuda"


def teclado() -> dict:
    """Teclado fixo embaixo da caixa de mensagem com os comandos do robô."""
    return {"keyboard": [[{"text": BOTAO_NOVO}, {"text": BOTAO_CORTES}], [{"text": BOTAO_AJUDA}]],
            "resize_keyboard": True, "is_persistent": True}


def enviar_texto(texto: str, reply_to: int | None = None, forcar_resposta: bool = False,
                 markup: dict | None = None) -> dict:
    return chamar(
        "sendMessage",
        chat_id=config.TELEGRAM_CHAT_ID,
        text=texto,
        reply_to_message_id=reply_to,
        reply_markup={"force_reply": True} if forcar_resposta else markup,
        disable_web_page_preview="true",
    )


def trocar_botoes(message_id: int, markup: dict | None) -> None:
    try:
        chamar("editMessageReplyMarkup", chat_id=config.TELEGRAM_CHAT_ID,
               message_id=message_id, reply_markup=markup or {"inline_keyboard": []})
    except RuntimeError as e:
        print(f"[telegram] não consegui trocar os botões: {e}")


def responder_clique(callback_id: str, texto: str) -> None:
    try:
        chamar("answerCallbackQuery", callback_query_id=callback_id, text=texto)
    except RuntimeError:
        pass  # clique antigo demais: o Telegram não aceita mais resposta, sem problema


def baixar(file_id: str, destino: Path) -> Path:
    info = chamar("getFile", file_id=file_id)
    url = f"https://api.telegram.org/file/bot{config.TELEGRAM_BOT_TOKEN}/{info['file_path']}"
    urllib.request.urlretrieve(url, destino)
    return destino


def novidades() -> list[dict]:
    return chamar("getUpdates", timeout=0, allowed_updates=["message", "callback_query"])


def confirmar_ate(update_id: int) -> None:
    """Marca como lido no Telegram tudo até este update."""
    chamar("getUpdates", offset=update_id + 1, timeout=0, limit=1)


# ------------------------------------------------- legenda do vídeo no Telegram
def montar_legenda(roteiro: dict, video_id: str) -> str:
    tags = ", ".join(roteiro.get("tags", []))
    tipo = "✂️ Corte" if roteiro.get("tipo") == "corte" else "🎬"
    fonte = f"📚 Fonte: {roteiro['fonte']}\n\n" if roteiro.get("fonte") else ""
    if roteiro.get("checado_google"):
        nomes = "; ".join(roteiro.get("fontes_checagem", [])[:4])
        fonte += (f"🔎 Fatos conferidos em {roteiro['checado_google']} fonte(s)"
                  + (f": {nomes}" if nomes else "") + "\n\n")
    return (f"{tipo} {roteiro['titulo']}\n\n{roteiro['descricao']}\n\n{fonte}"
            f"🏷️ {tags}\nid: {video_id}")


def ler_legenda(legenda: str) -> dict:
    linhas = legenda.splitlines()
    titulo = linhas[0].removeprefix("🎬").removeprefix("✂️ Corte").strip()
    tags, descricao, fonte = [], [], ""
    for linha in linhas[1:]:
        if linha.startswith("📚 Fonte:"):
            fonte = linha.removeprefix("📚 Fonte:").strip()
        elif linha.startswith("🏷️"):
            tags = [t.strip() for t in linha.removeprefix("🏷️").split(",") if t.strip()]
        elif linha.startswith(("id: ", "🔎")):
            continue
        elif linha.strip():
            descricao.append(linha.strip())
    dados = {"titulo": titulo, "descricao": "\n".join(descricao), "tags": tags}
    if fonte:
        dados["fonte"] = fonte
    if linhas and linhas[0].startswith("✂️"):
        dados["tipo"] = "corte"
    return dados


if __name__ == "__main__":
    vistos = set()
    for u in novidades():
        chat = (u.get("message") or u.get("callback_query", {}).get("message") or {}).get("chat")
        if chat and chat["id"] not in vistos:
            vistos.add(chat["id"])
            nome = chat.get("first_name") or chat.get("title") or ""
            print(f"TELEGRAM_CHAT_ID={chat['id']}   ({nome})")
    if not vistos:
        print("Nenhuma mensagem encontrada. Mande um 'oi' pro bot e rode de novo.")
