"""Capa do vídeo: imagem da cena mais forte + título grande, no padrão do canal.

Ela NÃO entra no vídeo: vai separada pro Telegram junto com ele e, quando você aprova,
é enviada como miniatura no YouTube.
"""
import subprocess
import textwrap
from pathlib import Path

LARGURA, ALTURA = 1080, 1920
FONTE = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"
LARGURA_LOGO, Y_LOGO = 380, 1330  # embaixo e centralizada, acima da faixa do YouTube
AMARELO = "0xFFE500"


def _quadro(origem: Path, destino: Path) -> Path:
    """Pega um quadro (de imagem ou vídeo) já no formato vertical 1080x1920."""
    entrada = ["-ss", "1", "-i", str(origem)] if origem.suffix.lower() in (
        ".mp4", ".mov", ".webm") else ["-i", str(origem)]
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *entrada, "-frames:v", "1", "-vf",
         f"scale={LARGURA}:{ALTURA}:force_original_aspect_ratio=increase,"
         f"crop={LARGURA}:{ALTURA},setsar=1", str(destino)],
        check=True,
    )
    return destino


def _linhas(titulo: str) -> list[str]:
    """Quebra o título em até 4 linhas curtas (cabe em letra grande)."""
    texto = " ".join(titulo.upper().split())
    for largura in (14, 16, 18, 22):
        linhas = textwrap.wrap(texto, largura)
        if len(linhas) <= 4:
            return linhas
    return textwrap.wrap(texto, 22)[:4]


def gerar_capa(origem: Path, titulo: str, destino: Path) -> Path:
    base = _quadro(origem, destino.with_name("capa_base.png"))
    linhas = _linhas(titulo)
    # letra o maior possível sem a linha mais comprida passar das margens (60 px)
    maior = max(len(l) for l in linhas)
    tamanho = int(min(120, (LARGURA - 120) / (maior * 0.74)))
    altura_linha = int(tamanho * 1.22)
    topo = int(ALTURA * 0.40) - (len(linhas) * altura_linha) // 2

    filtros = [
        # escurece um pouco e mais embaixo, para o título saltar da imagem
        "eq=brightness=-0.06:saturation=1.15",
        "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.25:t=fill",
    ]
    for i, linha in enumerate(linhas):
        arquivo = destino.with_name(f"capa_linha_{i}.txt")
        arquivo.write_text(linha, encoding="utf-8")
        cor = AMARELO if i == len(linhas) - 1 and len(linhas) > 1 else "white"
        filtros.append(
            f"drawtext=fontfile={FONTE}:textfile={arquivo}:fontsize={tamanho}:"
            f"fontcolor={cor}:borderw=10:bordercolor=black:"
            f"shadowx=0:shadowy=8:shadowcolor=black@0.6:"
            f"x=(w-text_w)/2:y={topo + i * altura_linha}"
        )
    if LOGO.exists():
        # logo do canal na capa (antes a miniatura do YouTube saía sem ela)
        grafo = (f"[0:v]{','.join(filtros)}[fundo];"
                 f"[1:v]scale={LARGURA_LOGO}:-1,format=rgba[logo];"
                 f"[fundo][logo]overlay=(W-w)/2:{Y_LOGO}")
        comando = ["ffmpeg", "-y", "-v", "error", "-i", str(base), "-i", str(LOGO),
                   "-filter_complex", grafo]
    else:
        comando = ["ffmpeg", "-y", "-v", "error", "-i", str(base), "-vf", ",".join(filtros)]
    subprocess.run([*comando, "-frames:v", "1", "-q:v", "3", str(destino)], check=True)
    return destino


def escolher_origem(visuais: list[Path]) -> Path:
    """A capa usa a 1ª imagem (cena do gancho); se a cena for vídeo, um quadro dele."""
    for v in visuais[:3]:
        if v.suffix.lower() not in (".mp4", ".mov", ".webm"):
            return v
    return visuais[0]


def capa_do_video(video: Path, destino: Path) -> Path:
    """Tira a capa de volta de um vídeo pronto (ela é o primeiro instante dele)."""
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", "0.1", "-i", str(video), "-frames:v", "1",
         "-q:v", "3", str(destino)],
        check=True,
    )
    return destino
