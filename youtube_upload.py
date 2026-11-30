"""Upload para o YouTube pela API oficial (YouTube Data API v3)."""
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

import config

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def servico(canal: int = 1):
    token = config.YT2_REFRESH_TOKEN if canal == 2 else config.YT_REFRESH_TOKEN
    creds = Credentials(
        None,
        refresh_token=token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=config.YT_CLIENT_ID,
        client_secret=config.YT_CLIENT_SECRET,
        scopes=SCOPES,
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def titulos_recentes(yt, limite: int = 50) -> list[str]:
    """Títulos já postados no canal, para o Claude não repetir tema."""
    canal = yt.channels().list(part="contentDetails", mine=True).execute()
    if not canal.get("items"):
        return []
    uploads = canal["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    try:
        r = yt.playlistItems().list(
            part="snippet", playlistId=uploads, maxResults=min(limite, 50)
        ).execute()
    except Exception:  # canal sem nenhum vídeo ainda
        return []
    return [i["snippet"]["title"] for i in r.get("items", [])]


def hashtags(tags: list[str], limite: int = 8) -> str:
    """Hashtags do canal + as do tema (as 3 primeiras aparecem em cima do título)."""
    import re
    import unicodedata

    def limpa(t: str) -> str:
        t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]", "", t.lower())

    todas = ["curiosidades", "vocesabia"] + [limpa(t) for t in tags]
    unicas = list(dict.fromkeys(t for t in todas if 2 < len(t) <= 30))[: limite - 1]
    return " ".join(f"#{t}" for t in unicas + ["shorts"])


def enviar(yt, video: Path, titulo: str, descricao: str, tags: list[str],
           corte: bool = False) -> str:
    titulo_final = f"{titulo} #shorts"[:100]
    if corte:
        # filmagem real de outra pessoa (Creative Commons), só recortada e legendada
        descricao_final = f"{descricao}\n\n#cortes #shorts"
    else:
        # o aviso de IA fica só no selo oficial do YouTube (containsSyntheticMedia)
        descricao_final = f"{descricao}\n\n{hashtags(tags)}"
    corpo = {
        "snippet": {
            "title": titulo_final,
            "description": descricao_final,
            "tags": tags[:15],
            "categoryId": "27",  # Educação
            "defaultLanguage": "pt-BR",
            "defaultAudioLanguage": "pt-BR",
        },
        "status": {
            "privacyStatus": config.YT_PRIVACY,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": not corte,
        },
    }
    req = yt.videos().insert(
        part="snippet,status",
        body=corpo,
        media_body=MediaFileUpload(str(video), mimetype="video/mp4",
                                   chunksize=-1, resumable=True),
    )
    resposta = None
    while resposta is None:
        _, resposta = req.next_chunk()
    return resposta["id"]
