"""Cortes: pega um vídeo longo, a IA escolhe os melhores trechos e vira Shorts 9:16.

Fontes aceitas:
  - busca automática no YouTube, SÓ vídeos com licença Creative Commons (CC BY),
    que permitem reutilizar desde que o autor receba o crédito;
  - um link do YouTube que você mandar (também precisa ser Creative Commons);
  - um arquivo seu no PC (vídeo seu ou de quem te autorizou):
        py main.py cortes C:\\caminho\\video.mp4 "Crédito: Fulano"
"""
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import config
import estado
import gemini
from roteiro import _extrair_json
from video import ALTURA, LARGURA, _limitar_tamanho, _rodar, duracao, gerar_legenda

FONTES = estado.PASTA / "fontes"
MAX_MINUTOS = 25  # vídeos maiores demoram demais pra transcrever no GitHub

PROMPT_CORTES = """Você é editor de um canal de CORTES no YouTube Shorts em português.
Abaixo está a transcrição de um vídeo, com o tempo (em segundos) no começo de cada linha.

Vídeo: {titulo}

Escolha os {qtd} MELHORES trechos para virar Shorts:
- Cada trecho entre 25 e 58 segundos, com começo e fim em frases completas.
- O trecho precisa fazer sentido sozinho, sem depender do resto do vídeo.
- Comece num momento forte: uma afirmação surpreendente, uma pergunta, uma revelação.
- Prefira momentos curiosos, engraçados, polêmicos (sem ofender) ou muito informativos.
- Trechos diferentes entre si, sem sobreposição.
{extras}
Transcrição:
{transcricao}

Responda SOMENTE com JSON válido:
{{"cortes": [{{
  "inicio": segundos de início (número),
  "fim": segundos de fim (número),
  "titulo": "título chamativo em português, até 70 caracteres, sem hashtag",
  "chamada": "frase curtíssima (até 6 palavras) que aparece no topo do vídeo",
  "descricao": "1 ou 2 frases sobre o trecho",
  "tags": ["tag1", "tag2", "tag3", "tag4"]
}}]}}"""


# ------------------------------------------------------------ YouTube (fonte)
def _id_do_link(link: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})", link)
    return m.group(1) if m else None


def _minutos(iso: str) -> float:
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 1440 + h * 60 + mi + s / 60


def _dados_video(yt, video_id: str) -> dict | None:
    r = yt.videos().list(part="snippet,status,contentDetails", id=video_id).execute()
    if not r.get("items"):
        return None
    v = r["items"][0]
    return {
        "id": video_id,
        "titulo": v["snippet"]["title"],
        "canal": v["snippet"]["channelTitle"],
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "licenca": v["status"].get("license"),
        "minutos": _minutos(v["contentDetails"].get("duration")),
    }


def fonte_do_link(yt, link: str) -> dict:
    video_id = _id_do_link(link)
    if not video_id:
        raise ValueError("Não reconheci esse link do YouTube.")
    dados = _dados_video(yt, video_id)
    if not dados:
        raise ValueError("Vídeo não encontrado (privado ou removido?).")
    if dados["licenca"] != "creativeCommon":
        raise ValueError(
            "Esse vídeo não tem licença Creative Commons, então não posso cortar: daria "
            "strike de direitos autorais. Mande um vídeo CC, um vídeo seu, ou use /cortes "
            "pra eu procurar um."
        )
    if dados["minutos"] > MAX_MINUTOS:
        raise ValueError(f"Vídeo com {dados['minutos']:.0f} min; o limite é {MAX_MINUTOS} min.")
    return dados


def buscar_fonte(yt) -> dict:
    """Procura no YouTube um vídeo Creative Commons ainda não usado."""
    temas = [t.strip() for t in config.CORTES_TEMAS.split(",") if t.strip()]
    random.shuffle(temas)
    for tema in temas[:4]:  # cada busca gasta 100 da cota diária de 10.000
        r = yt.search().list(
            part="id", q=tema, type="video", videoLicense="creativeCommon",
            videoDuration="medium", relevanceLanguage="pt", regionCode="BR",
            safeSearch="strict", maxResults=15,
        ).execute()
        ids = [i["id"]["videoId"] for i in r.get("items", [])
               if not (FONTES / f"{i['id']['videoId']}.json").exists()]
        random.shuffle(ids)
        for video_id in ids[:5]:
            dados = _dados_video(yt, video_id)
            if dados and dados["licenca"] == "creativeCommon" and 4 <= dados["minutos"] <= MAX_MINUTOS:
                print(f"[cortes] fonte: {dados['titulo']} ({dados['canal']}) — busca '{tema}'")
                return dados
    raise RuntimeError("Não achei vídeo Creative Commons novo. Tente mudar CORTES_TEMAS.")


def baixar_fonte(fonte: dict, pasta: Path) -> Path:
    if fonte.get("arquivo"):
        return Path(fonte["arquivo"])
    destino = pasta / "fonte.mp4"
    r = subprocess.run(
        # roda pelo próprio Python: funciona mesmo se o yt-dlp.exe não estiver no PATH
        [sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "--no-playlist",
         "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
         "--merge-output-format", "mp4", "-o", str(destino), fonte["url"]],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not destino.exists():
        erro = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["sem detalhes"]
        if "bot" in erro[0].lower() or "sign in" in erro[0].lower():
            raise RuntimeError("O YouTube bloqueou o download pelo servidor do GitHub. "
                               "Rode no seu PC: dois cliques no fazer_cortes.bat (pasta do "
                               f"projeto) e cole este link: {fonte['url']}")
        raise RuntimeError(f"Falha ao baixar o vídeo: {erro[0]}")
    return destino


# ------------------------------------------------------------ transcrição
def transcricao(fonte: dict, video: Path) -> list:
    """Transcreve (ou reaproveita a transcrição salva dessa fonte)."""
    arquivo = FONTES / f"{fonte['id']}.json"
    if arquivo.exists():
        salvo = json.loads(arquivo.read_text(encoding="utf-8"))
        if salvo.get("palavras"):
            return [tuple(p) for p in salvo["palavras"]]
    import midia

    print("[cortes] transcrevendo (pode levar alguns minutos)...")
    palavras = midia.transcrever(video, idioma=None, vad=True)
    if len(palavras) < 40:
        raise RuntimeError("O vídeo quase não tem fala; não dá pra cortar.")
    FONTES.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps(
        {**{k: v for k, v in fonte.items() if k != "arquivo"},
         "palavras": [[w, round(a, 2), round(b, 2)] for w, a, b in palavras]},
        ensure_ascii=False), encoding="utf-8")
    return palavras


def _texto_com_tempos(palavras: list) -> str:
    linhas, atual, inicio = [], [], None
    for w, a, _ in palavras:
        if inicio is None:
            inicio = a
        atual.append(w)
        if len(atual) >= 14 or w.endswith((".", "?", "!")):
            linhas.append(f"[{inicio:.0f}] {' '.join(atual)}")
            atual, inicio = [], None
    if atual:
        linhas.append(f"[{inicio:.0f}] {' '.join(atual)}")
    return "\n".join(linhas)


# ------------------------------------------------------------ escolha dos trechos
def _ajustar(corte: dict, palavras: list, total: float) -> dict | None:
    """Encaixa o trecho no começo/fim de palavras e confere a duração."""
    try:
        ini, fim = float(corte["inicio"]), float(corte["fim"])
    except (KeyError, TypeError, ValueError):
        return None
    dentro = [p for p in palavras if p[1] >= ini - 0.5 and p[2] <= fim + 1.5]
    if not dentro:
        return None
    ini = max(dentro[0][1] - 0.15, 0)
    fim = min(dentro[-1][2] + 0.35, total)
    if not 15 <= fim - ini <= 65:
        return None
    return {**corte, "inicio": round(ini, 2), "fim": round(fim, 2)}


def escolher(fonte: dict, palavras: list, total: float, qtd: int,
             evitar: list | None = None, feedback: str | None = None) -> list[dict]:
    extras = ""
    if evitar:
        extras += "\nNÃO use estes trechos (já foram usados): " + ", ".join(
            f"{a:.0f}s-{b:.0f}s" for a, b in evitar) + "\n"
    if feedback:
        extras += f"\nPedido da dona do canal para este corte: {feedback}\n"
    regras = estado.diretrizes()
    if regras:
        extras += "\nRegras do canal:\n" + regras + "\n"
    prompt = PROMPT_CORTES.format(titulo=fonte["titulo"], qtd=qtd, extras=extras,
                                  transcricao=_texto_com_tempos(palavras)[:60000])
    for tentativa in range(3):
        try:
            bruto = _extrair_json(gemini.texto(prompt)).get("cortes", [])
        except ValueError as e:  # resposta torta: pede de novo
            print(f"[cortes] tentativa {tentativa + 1}: {e}")
            continue
        cortes = [c for c in (_ajustar(c, palavras, total) for c in bruto) if c]
        if cortes:
            return cortes[:qtd]
        print(f"[cortes] tentativa {tentativa + 1}: nenhum trecho válido")
    raise RuntimeError("A IA não achou trechos bons nesse vídeo.")


# ------------------------------------------------------------ montagem
def _ass_texto(t: str) -> str:
    return t.replace("{", "").replace("}", "").replace("\n", " ").upper()


def renderizar(video: Path, corte: dict, palavras: list, pasta: Path, n: int) -> Path:
    ini, fim = corte["inicio"], corte["fim"]
    dur = fim - ini
    trecho = [(w, a - ini, b - ini) for w, a, b in palavras if a >= ini and b <= fim + 0.3]
    legenda = gerar_legenda(trecho, pasta / f"corte_{n}.ass", margem=470)

    # título fixo no topo
    texto = legenda.read_text(encoding="utf-8")
    texto = texto.replace(
        "\n\n[Events]",
        "\nStyle: Chamada,DejaVu Sans,74,&H0000E5FF,&H00FFFFFF,&H00000000,&HA0000000,"
        "-1,0,0,0,100,100,0,0,3,14,0,8,70,70,300,1\n\n[Events]", 1)
    chamada = _ass_texto(corte.get("chamada") or corte["titulo"])
    texto += f"Dialogue: 1,0:00:00.00,0:{int(dur // 60):02d}:{dur % 60:05.2f},Chamada,,0,0,0,,{chamada}\n"
    legenda.write_text(texto, encoding="utf-8")
    legenda_esc = str(legenda.resolve()).replace("\\", "/").replace(":", "\\:")

    # vídeo original no meio, fundo desfocado em 9:16
    filtro = (
        f"[0:v]split[a][b];"
        f"[a]scale={LARGURA}:{ALTURA}:force_original_aspect_ratio=increase,"
        f"crop={LARGURA}:{ALTURA},boxblur=24:4,eq=brightness=-0.12[fundo];"
        f"[b]scale={LARGURA}:-2[frente];"
        f"[fundo][frente]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,ass='{legenda_esc}'[v]"
    )
    destino = pasta / f"corte_{n}.mp4"
    _rodar([
        "ffmpeg", "-y", "-ss", f"{ini:.2f}", "-t", f"{dur:.2f}", "-i", str(video),
        "-filter_complex", filtro, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(destino),
    ])
    return _limitar_tamanho(destino, pasta, limite_mb=18)


def credito(fonte: dict) -> str:
    if fonte.get("url"):
        return (f"Trecho de: {fonte['titulo']} — {fonte['canal']}\n{fonte['url']}\n"
                "Licença Creative Commons (CC BY). Vídeo recortado e legendado.")
    return fonte.get("credito") or ""


def produzir(fonte: dict, pasta: Path, qtd: int, evitar=None, feedback=None):
    """Baixa, transcreve, escolhe e monta. Devolve [(dados, video), ...]."""
    video = baixar_fonte(fonte, pasta)
    palavras = transcricao(fonte, video)
    total = duracao(video)
    resultado = []
    for n, c in enumerate(escolher(fonte, palavras, total, qtd, evitar, feedback)):
        print(f"[cortes] corte {n + 1}: {c['inicio']:.0f}s-{c['fim']:.0f}s {c['titulo']}")
        dados = {
            "tipo": "corte",
            "canal_sugerido": 2,
            "titulo": c["titulo"],
            "descricao": (c.get("descricao", "") + "\n\n" + credito(fonte)).strip(),
            "tags": c.get("tags", []),
            "chamada": c.get("chamada"),
            "inicio": c["inicio"],
            "fim": c["fim"],
            "fonte": {k: v for k, v in fonte.items() if k != "palavras"},
        }
        resultado.append((dados, renderizar(video, c, palavras, pasta, n)))
    return resultado
