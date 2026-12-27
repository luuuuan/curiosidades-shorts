"""Postagem nas outras redes depois que você aprova no Telegram.

- Facebook: Reel pela API do Windsor.ai (WINDSOR_API_KEY + WINDSOR_FACEBOOK_ID).
  O Facebook baixa o vídeo de um link público, então o vídeo aprovado é guardado
  numa Release do próprio GitHub ("videos") antes.
- TikTok: a API (do Windsor ou a oficial) só publica como privado até o TikTok aprovar
  o app, então o bot te manda a legenda pronta pra postar pelo app do celular.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import config

WINDSOR = "https://connectors.windsor.ai"
TAG_RELEASE = "videos"


# ------------------------------------------------------------------ textos
def _credito_curto(credito: str) -> str:
    """'Fulano (CC BY 4.0), via Wikimedia Commons' -> 'Fulano (CC BY 4.0)'.
    Crédito que é só um link de página vira 'Wikimedia Commons (licença)'."""
    credito = credito.replace(", via Wikimedia Commons", "").strip()
    if credito.startswith(("http", "commons.", "www.")):
        licenca = credito[credito.rfind("("):] if "(" in credito else ""
        credito = f"Wikimedia Commons {licenca}".strip()
    return credito


PERGUNTAS = [
    "Você já sabia disso? Conta aqui nos comentários 👇",
    "Qual parte te surpreendeu mais? Comenta aí 👇",
    "Manda pra alguém que precisa saber disso 👀",
    "Você acreditava nisso? Responde aqui embaixo 👇",
    "Qual curiosidade você quer ver no próximo vídeo? 👇",
]


def _pergunta_comentario(dados: dict) -> str:
    """Pergunta no fim da descrição pra puxar comentário (o algoritmo valoriza).
    Muda de vídeo pra vídeo, mas fica sempre a mesma pro mesmo vídeo."""
    if dados.get("tipo") == "corte":
        return ""
    chave = sum(map(ord, dados.get("titulo", "")))
    return PERGUNTAS[chave % len(PERGUNTAS)]


def descricao_completa(dados: dict) -> str:
    """Descrição pública (YouTube e Facebook): só o texto e, no fim, uma linha curta de
    créditos das imagens. A fonte do fato fica só no Telegram, pra você conferir; o
    crédito das fotos fica porque as licenças Creative Commons exigem o nome do autor."""
    descricao = dados["descricao"]
    pergunta = _pergunta_comentario(dados)
    if pergunta:
        descricao += "\n\n" + pergunta
    creditos = list(dict.fromkeys(_credito_curto(c) for c in dados.get("creditos", [])))
    if dados.get("credito_pexels"):
        creditos.append("Pexels")
    if creditos:
        descricao += "\n\n📷 " + ", ".join(creditos)
    return descricao


def hashtags(tags: list[str], limite: int = 10) -> str:
    """Hashtags do canal + as do tema (as 3 primeiras aparecem em cima do título)."""
    import re
    import unicodedata

    def limpa(t: str) -> str:
        t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]", "", t.lower())

    todas = ["curiosidades", "mundocurioso", "vocesabia"] + [limpa(t) for t in tags]
    todas = [t for t in todas if t != "shorts"]  # #shorts vai sempre no fim, uma vez só
    unicas = list(dict.fromkeys(t for t in todas if 2 < len(t) <= 30))[: limite - 1]
    return " ".join(f"#{t}" for t in unicas + ["shorts"])


def _hashtags(dados: dict) -> str:
    return hashtags(dados.get("tags", []))


def texto_tiktok(dados: dict, limite: int = 2200) -> str:
    """Legenda pronta pro TikTok. Se passar do limite, corta primeiro as últimas
    hashtags (deixando pelo menos 4), depois tira a descrição. O título fica sempre."""
    titulo = dados["titulo"].strip()
    descricao = dados["descricao"].strip()
    tags = _hashtags(dados).replace("#shorts", "#fyp").split()

    def montar(com_descricao: bool, minimo: int) -> str | None:
        t = list(tags)
        while True:
            partes = [titulo] + ([descricao] if com_descricao else []) + [" ".join(t)]
            texto = "\n\n".join(p for p in partes if p)
            if len(texto) <= limite:
                return texto
            if len(t) <= minimo:
                return None
            t.pop(-2 if len(t) > 1 else -1)  # mantém o #fyp no fim

    return montar(True, 4) or montar(False, 0) or titulo[:limite]


# ------------------------------------------------------------------ link público do vídeo
def _github(metodo: str, url: str, dados: bytes | None = None, tipo: str = "application/json"):
    req = urllib.request.Request(url, data=dados, method=metodo, headers={
        "Authorization": f"Bearer {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "Content-Type": tipo,
        "User-Agent": "curiosidades-shorts",
    })
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read() or b"{}")


def link_publico(video: Path, nome: str) -> str:
    """Sobe o vídeo como anexo da Release "videos" do repositório e devolve o link."""
    repo = config.GITHUB_REPOSITORY
    api = f"https://api.github.com/repos/{repo}"
    try:
        release = _github("GET", f"{api}/releases/tags/{TAG_RELEASE}")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        release = _github("POST", f"{api}/releases", json.dumps({
            "tag_name": TAG_RELEASE, "name": "Vídeos aprovados",
            "body": "Guardados aqui só para o Facebook baixar o vídeo (link público).",
        }).encode())
    # mesmo nome já existe (ex.: aprovou de novo depois de um erro): apaga o antigo
    for anexo in release.get("assets", []):
        if anexo["name"] == nome:
            _github("DELETE", f"{api}/releases/assets/{anexo['id']}")
    envio = (f"https://uploads.github.com/repos/{repo}/releases/{release['id']}/assets?"
             + urllib.parse.urlencode({"name": nome}))
    anexo = _github("POST", envio, video.read_bytes(), "video/mp4")
    return anexo["browser_download_url"]


# ------------------------------------------------------------------ Windsor
def _windsor(conector: str, conta: str, acao: str, params: dict) -> dict:
    url = f"{WINDSOR}/{conector}/actions?" + urllib.parse.urlencode(
        {"api_key": config.WINDSOR_API_KEY})
    corpo = json.dumps({"account": conta, "action": acao, "params": params}).encode()
    req = urllib.request.Request(url, data=corpo, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode(errors="ignore")[:400]
        if e.code == 403:
            detalhe = ("as ações de escrita não estão ligadas no Windsor. Ative em "
                       "onboard.windsor.ai/app/team-management. " + detalhe)
        raise RuntimeError(f"Windsor {e.code}: {detalhe}") from e


def postar_facebook(video: Path | None, dados: dict, vid: str, url: str | None = None) -> str:
    """Publica o vídeo como Reel na Página do Facebook. Devolve o resultado do Windsor.
    url: link público já guardado (postagem programada); senão sobe o vídeo agora."""
    url = url or link_publico(video, f"short_{vid}.mp4")
    print(f"[redes] vídeo público em {url}")
    texto = (f"{dados['titulo']}\n\n{descricao_completa(dados)}\n\n"
             + _hashtags(dados).replace("#shorts", "#reels"))
    resposta = _windsor("facebook_organic", config.WINDSOR_FACEBOOK_ID, "create_reel",
                        {"video_url": url, "description": texto[:60000]})
    print(f"[redes] Facebook: {resposta}")
    return str(resposta.get("result") or resposta)[:300]


def facebook_ok() -> bool:
    return bool(config.WINDSOR_API_KEY and config.WINDSOR_FACEBOOK_ID
                and config.GITHUB_TOKEN and config.GITHUB_REPOSITORY)


if __name__ == "__main__":
    # Teste rápido da chave: lista as ações do Facebook no Windsor
    url = f"{WINDSOR}/facebook_organic/actions?" + urllib.parse.urlencode(
        {"api_key": os.environ["WINDSOR_API_KEY"]})
    with urllib.request.urlopen(url, timeout=60) as r:
        print([a["id"] for a in json.loads(r.read())])
