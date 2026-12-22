"""Monta mar/catalogo.json: todos os vídeos do acervo da NOAA Ocean Exploration que são
domínio público e têm MP4 para baixar.

    python -m mar.catalogo        (leva uns minutos; rode de novo a cada poucos meses)

Só entra vídeo cujo crédito é exclusivamente da NOAA. O site também hospeda material de
parceiros (universidades, institutos, estúdios), que pode ter direitos: esses ficam fora.
"""
import html
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SITE = "https://oceanexplorer.noaa.gov"
ARQUIVO = Path(__file__).with_name("catalogo.json")
AGENTE = {"User-Agent": "Mozilla/5.0 (catalogo de videos de dominio publico)"}
# Nome de terceiro no crédito = fora
TERCEIROS = re.compile(
    r"\b(courtesy of (?!the noaa|noaa)|copyright|©|mbari|monterey bay aquarium|schmidt|whoi|woods hole|"
    r"ocean exploration trust|nautilus|university|universit|institut|national geographic|"
    r"bbc|silvergate|museum|aquarium|foundation|gfoe|global foundation|inc\b|llc|"
    r"productions?|films?|society|center for|college|lab\b|laborator|photograph)", re.I)


def _baixar(url: str) -> str:
    req = urllib.request.Request(url, headers=AGENTE)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "ignore")


def _texto(trecho: str) -> str:
    trecho = re.sub(r"<(script|style).*?</\1>", " ", trecho, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", trecho))).strip()


def ler_pagina(url: str, pagina: str) -> dict | None:
    mp4 = sorted(set(re.findall(r"https?://[^\"' <>]+\.mp4", pagina)))
    if not mp4:
        return None
    corpo = _texto(pagina[max(pagina.find("<main"), 0):])
    corpo = re.split(r"Related Content|Back to top", corpo)[0]
    partes = re.split(r"\bCredit\b", corpo)
    credito = re.split(r"\bDownload\b", partes[-1])[0].strip() if len(partes) > 1 else ""
    titulo = _texto((re.search(r"<title>(.*?)</title>", pagina, re.S) or [0, ""])[1])
    titulo = re.split(r" [-–|] NOAA Ocean", titulo)[0].strip()
    descricao = re.split(r"For More Information|Learn more", partes[0])[0].strip()
    descricao = re.sub(r"^video\s+", "", descricao, flags=re.I).removeprefix(titulo).strip()

    def altura(u: str) -> int:
        m = re.search(r"(\d{3,4})x(\d{3,4})", u)
        return int(m[2]) if m else 0
    return {"id": url.rstrip("/").rsplit("/", 1)[-1], "pagina": url, "titulo": titulo,
            "descricao": descricao, "credito": credito, "mp4": max(mp4, key=altura)}


def liberado(v: dict) -> bool:
    c = v["credito"]
    return "NOAA" in c and not TERCEIROS.search(c) and len(v["descricao"]) >= 120


def main() -> None:
    indice = _baixar(f"{SITE}/sitemap_index.xml")
    mapas = [m for m in re.findall(r"<loc>([^<]+)", indice) if "multimedia-sitemap" in m]
    urls = sorted({u for m in mapas for u in re.findall(r"<loc>([^<]+)", _baixar(m))
                   if "/multimedia/" in u})
    print(f"{len(urls)} páginas para ler")

    def uma(u: str):
        for _ in range(2):
            try:
                return ler_pagina(u, _baixar(u))
            except Exception:  # noqa: BLE001  (página fora do ar não derruba o catálogo)
                continue
        return None
    with ThreadPoolExecutor(6) as ex:
        videos = [v for v in ex.map(uma, urls) if v]
    bons = [v for v in videos if liberado(v)]
    ARQUIVO.write_text(json.dumps(bons, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(videos)} têm MP4; {len(bons)} liberados no catálogo")


if __name__ == "__main__":
    main()
