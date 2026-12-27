"""Upload para o YouTube pela API oficial (YouTube Data API v3)."""
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

import config
from redes import hashtags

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


def enviar(yt, video: Path, titulo: str, descricao: str, tags: list[str],
           corte: bool = False, sintetico: bool = True, publicar_em=None) -> str:
    """sintetico: marca o selo "conteúdo alterado ou sintético". O YouTube exige o selo
    quando o vídeo tem imagem de IA que parece real (cena que dá pra confundir com foto de
    verdade); sem ele o canal pode ser punido. Com só fotos reais (NASA, Wikimedia, Pexels,
    Pixabay) e voz de narrador, não precisa. O selo não muda alcance nem monetização."""
    titulo_final = f"{titulo} #shorts"[:100]
    if not corte and len(f"{titulo} #curiosidades #shorts") <= 100:
        titulo_final = f"{titulo} #curiosidades #shorts"
    if corte:
        # filmagem real de outra pessoa (Creative Commons), só recortada e legendada
        descricao_final = f"{descricao}\n\n#cortes #shorts"
    else:
        # o aviso de IA fica só no selo oficial do YouTube, e só quando exigido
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
            "containsSyntheticMedia": bool(sintetico) and not corte,
        },
    }
    if publicar_em is not None:
        # programado: sobe privado e o próprio YouTube publica no horário
        from datetime import timezone
        corpo["status"]["privacyStatus"] = "private"
        corpo["status"]["publishAt"] = (publicar_em.astimezone(timezone.utc)
                                        .strftime("%Y-%m-%dT%H:%M:%S.000Z"))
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


def definir_capa(yt, video_id: str, capa: Path) -> bool:
    """Envia a capa como miniatura. O YouTube só aceita depois do processamento e, para
    Shorts, só em canal verificado. Qualquer erro aqui só vai pro log: o vídeo já está postado."""
    import time

    try:
        for _ in range(16):  # espera o processamento (até ~4 min)
            itens = yt.videos().list(part="processingDetails", id=video_id).execute()["items"]
            status = (itens[0].get("processingDetails") or {}).get("processingStatus") if itens else None
            if status in ("succeeded", "failed", "terminated"):
                break
            time.sleep(15)
        yt.thumbnails().set(videoId=video_id,
                            media_body=MediaFileUpload(str(capa), mimetype="image/jpeg")).execute()
        print(f"[youtube] capa definida em {video_id}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[youtube] não deu para definir a capa ({str(e)[:200]}); o YouTube usa um quadro do vídeo")
        return False
