"""Métricas do canal pelo YouTube Analytics (comando 📊 Métricas no Telegram).

Precisa da chave gerada com a permissão yt-analytics.readonly (get_token.py novo)
e da "YouTube Analytics API" ativada no projeto do Google Cloud.
"""
from datetime import date, timedelta

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

import config


def _credenciais(canal: int = 1) -> Credentials:
    token = config.YT2_REFRESH_TOKEN if canal == 2 else config.YT_REFRESH_TOKEN
    # sem "scopes": usa as permissões que a chave já tem (pedir uma que ela não tem
    # faria a renovação falhar e derrubaria também o YouTube)
    return Credentials(None, refresh_token=token,
                       token_uri="https://oauth2.googleapis.com/token",
                       client_id=config.YT_CLIENT_ID, client_secret=config.YT_CLIENT_SECRET)


def _minutos(seg: float) -> str:
    return f"{int(seg // 60)}:{int(seg % 60):02d}"


def resumo(dias: int = 28, canal: int = 1) -> str:
    creds = _credenciais(canal)
    yta = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    fim = date.today()
    inicio = fim - timedelta(days=dias)
    base = dict(ids="channel==MINE", startDate=inicio.isoformat(), endDate=fim.isoformat())

    total = yta.reports().query(
        metrics="views,estimatedMinutesWatched,averageViewDuration,subscribersGained,"
                "subscribersLost,likes", **base).execute()
    linha = (total.get("rows") or [[0] * 6])[0]
    views, minutos, media, ganhos, perdidos, likes = linha

    top = yta.reports().query(
        dimensions="video", metrics="views,averageViewDuration,averageViewPercentage",
        sort="-views", maxResults=5, **base).execute().get("rows") or []
    titulos = {}
    if top:
        r = yt.videos().list(part="snippet", id=",".join(t[0] for t in top)).execute()
        titulos = {v["id"]: v["snippet"]["title"] for v in r.get("items", [])}

    texto = (f"📊 Últimos {dias} dias\n\n"
             f"👀 Views: {int(views):,}\n"
             f"⏱️ Tempo assistido: {int(minutos):,} min\n"
             f"⌛ Duração média: {_minutos(media)}\n"
             f"👥 Inscritos: +{int(ganhos)} / -{int(perdidos)}\n"
             f"❤️ Likes: {int(likes):,}").replace(",", ".")
    if top:
        texto += "\n\n🏆 Top vídeos:"
        for i, (vid, v, dur, pct) in enumerate(top, 1):
            nome = titulos.get(vid, vid)[:60]
            texto += f"\n{i}. {nome}\n   {int(v)} views · {_minutos(dur)} · {pct:.0f}% assistido"
    return texto
