"""Agente 3, o publicador: agenda no YouTube sozinho e manda o vídeo pronto para o Telegram,
com a legenda do TikTok, para a Nicole aprovar e postar lá."""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import telegram_bot as tg
from mar.base import HORA_POSTAGEM, youtube

BRASILIA = ZoneInfo("America/Sao_Paulo")
TAGS_FIXAS = ["fundodomar", "oceano", "curiosidades"]


def proximo_horario(agora: datetime | None = None) -> datetime:
    agora = agora or datetime.now(BRASILIA)
    alvo = agora.replace(hour=HORA_POSTAGEM, minute=0, second=0, microsecond=0)
    return alvo if alvo > agora + timedelta(minutes=20) else alvo + timedelta(days=1)


def textos(video: dict, roteiro: dict) -> dict:
    marcas = " ".join(f"#{t}" for t in TAGS_FIXAS)
    titulo = roteiro["titulo"]
    for extra in ("#shorts", "#fundodomar"):
        if len(f"{titulo} {extra}") <= 100:
            titulo += f" {extra}"
    tiktok = f"{roteiro['legenda_tiktok']} {marcas}"
    return {"titulo": titulo, "tiktok": tiktok if len(tiktok) <= 256 else tiktok[:255] + "…",
            "descricao": (f"{roteiro['descricao']}\n\nImagens: {video['credito']} (domínio público)\n"
                          f"{video['pagina']}\n\n{marcas} #shorts")}


def no_youtube(arquivo: Path, t: dict, tags: list[str], quando: datetime, privado: bool) -> str:
    from googleapiclient.http import MediaFileUpload
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False}
    if not privado:
        status["publishAt"] = quando.isoformat()
    pedido = youtube().videos().insert(
        part="snippet,status",
        body={"snippet": {"title": t["titulo"], "description": t["descricao"], "tags": tags[:15],
                          "categoryId": "15", "defaultLanguage": "pt-BR", "defaultAudioLanguage": "pt-BR"},
              "status": status},
        media_body=MediaFileUpload(str(arquivo), mimetype="video/mp4", chunksize=-1, resumable=True))
    resposta = None
    while resposta is None:
        _, resposta = pedido.next_chunk()
    return resposta["id"]


def por_capa(video_id: str, capa: Path) -> bool:
    from youtube_upload import definir_capa
    return definir_capa(youtube(), video_id, capa)


def pedir_tiktok(arquivo: Path, capa: Path, t: dict, video_id: str, quando: datetime, com_capa: bool,
                 privado: bool) -> None:
    situacao = "privado (teste)" if privado else f"agendado pra {quando:%d/%m às %Hh}"
    aviso = "" if com_capa else "\n⚠️ O YouTube não aceitou a capa. Confira o canal em youtube.com/verify"
    tg.enviar_foto(capa, f"🖼️ Capa (use também no TikTok){aviso}")
    tg.enviar_video(arquivo, f"🌊 {t['titulo']}\n\n▶️ YouTube: {situacao}\nhttps://youtu.be/{video_id}\n\n"
                             f"🎵 TikTok: falta o seu ok. Se gostou, salve o vídeo e poste com esta legenda:\n\n{t['tiktok']}",
                    {"inline_keyboard": [[{"text": "📋 Copiar legenda", "copy_text": {"text": t["tiktok"]}}]]})
