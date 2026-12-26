"""Lê os números dos vídeos do canal: retenção, origem das views e inscritos.

O repositório é público, então nada aparece aberto no log: o resumo vai pro Telegram e, se vier um
certificado em MAR_CHAVE, os dados completos saem criptografados para quem tem a chave.

    python -m mar.numeros        (só lê, não posta nem muda nada)
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
from datetime import date

import telegram_bot as tg
from mar import base


def criptografar(texto: str, chave: str) -> str:
    with tempfile.NamedTemporaryFile(suffix=".der") as f:
        f.write(base64.b64decode(chave))
        f.flush()
        pem = subprocess.run(["openssl", "x509", "-inform", "DER", "-in", f.name], capture_output=True, check=True)
    with tempfile.NamedTemporaryFile(suffix=".pem") as f:
        f.write(pem.stdout)
        f.flush()
        r = subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes256", "-outform", "DER", f.name],
                           input=texto.encode(), capture_output=True, check=True)
    return base64.b64encode(r.stdout).decode()


def resumo(v: dict) -> str:
    g = v["geral"][0] if isinstance(v["geral"], list) and v["geral"] else {}
    p = v["publico"]
    linha = f"🎬 {v['titulo'].split(' #')[0]}\n{p.get('viewCount', 0)} views, {p.get('likeCount', 0)} curtidas"
    if g:
        linha += (f"\nassistem {g['averageViewPercentage']:.0f}% do vídeo ({g['averageViewDuration']} s), "
                  f"{g['subscribersGained']} inscritos")
    return linha


def main() -> int:
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    yt = base.youtube()
    ids = [h["video_id"] for h in base.historico()]
    itens = yt.videos().list(part="snippet,statistics,status", id=",".join(ids[-50:])).execute()["items"]
    an = build("youtubeAnalytics", "v2", credentials=yt._http.credentials, cache_discovery=False)

    def consulta(video: str, metricas: str, **mais) -> list:
        r = an.reports().query(ids="channel==MINE", startDate="2026-12-01", endDate=f"{date.today()}",
                               metrics=metricas, filters=f"video=={video}", **mais).execute()
        return [dict(zip([c["name"] for c in r["columnHeaders"]], linha)) for linha in r.get("rows", [])]

    tudo = []
    for v in itens:
        saida = {"id": v["id"], "titulo": v["snippet"]["title"], "publicado": v["snippet"]["publishedAt"],
                 "privacidade": v["status"]["privacyStatus"], "publico": v["statistics"]}
        for nome, args in {
            "geral": ("views,engagedViews,averageViewDuration,averageViewPercentage,likes,comments,shares,"
                      "subscribersGained", {}),
            "origem": ("views,engagedViews,averageViewPercentage", {"dimensions": "insightTrafficSourceType"}),
            "retencao": ("audienceWatchRatio", {"dimensions": "elapsedVideoTimeRatio"}),
        }.items():
            try:
                linhas = consulta(v["id"], args[0], **args[1])
                saida[nome] = [x["audienceWatchRatio"] for x in linhas] if nome == "retencao" else linhas
            except HttpError as e:
                saida[nome] = f"erro {e.resp.status}: {e.reason[:160]}"
        tudo.append(saida)
    tg.avisar("📊 " + base.NOME + "\n\n" + "\n\n".join(map(resumo, tudo)))
    print(f"[numeros] {len(tudo)} vídeos lidos; resumo no Telegram")
    if chave := os.getenv("MAR_CHAVE"):
        print("CIFRADO " + criptografar(json.dumps(tudo, ensure_ascii=False), chave))
    return 0


if __name__ == "__main__":
    sys.exit(main())
