"""Agente 2, o editor: olha o vídeo original, escolhe uma cena para cada frase, corta em 9:16
seguindo o bicho e monta com narração, legenda, profundidade e crédito."""
import re
import subprocess
import textwrap
import urllib.request
import wave
from pathlib import Path

from capa import FONTE
from mar.base import NOME, Reprovado, perguntar_com_imagens
from video import _rodar, _tempo_ass, duracao, gerar_legenda, tempos_das_cenas

L, A, FPS = 1080, 1920, 30
PASSO = 2       # segundos entre os quadros mostrados ao Gemini
POR_FOLHA = 20  # quadros por folha (4 colunas x 5 linhas)

OLHAR = """Estas folhas mostram um vídeo de {total:.0f} s, um quadro a cada {passo} s. O tempo em
segundos está escrito no canto de cada quadro.

O vídeo vai virar um Short vertical. Narração, uma cena por frase:
{frases}

Escolha 1 trecho por frase, na ordem. Cada trecho precisa durar o tempo indicado.
- O bicho tem que estar visível e inteiro no trecho todo. A frase 1 fica com a imagem mais forte.
- PROIBIDO: gente, rosto, logotipo, texto na tela, tela de título ou créditos, tela preta, gráfico.
- Quando a frase cita uma parte do corpo, prefira onde ela aparece. Não repita trecho.
- x e y: centro do que interessa na cena (a cabeça, quando a frase fala dela), de 0 a 1 (x=0 esquerda, y=0 topo). zoom: 1.0 a 1.5; use
  mais quando o bicho está pequeno, sem cortar o corpo.
- capa: o melhor quadro parado do vídeo pra miniatura, com o bicho grande e nítido (mesmas proibições).
Responda SÓ com JSON: {{"tem_animal": true/false, "cortes": [{{"inicio": s, "x": 0.5, "y": 0.5, "zoom": 1.0}}],
 "capa": {{"inicio": s, "x": 0.5, "y": 0.5, "zoom": 1.2}}}}"""


def baixar(url: str, destino: Path) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as r, open(destino, "wb") as f:
        while pedaco := r.read(1 << 20):
            f.write(pedaco)
    return destino


def tamanho(video: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0:s=x", str(video)],
                       capture_output=True, text=True, check=True).stdout.strip()
    larg, alt = r.split("x")[:2]
    return int(larg), int(alt)


def folhas(video: Path, pasta: Path) -> list[Path]:
    _rodar(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-t", "240", "-vf",
            f"fps=1/{PASSO},scale=480:-2,drawtext=text='%{{pts\\:flt}}':fontsize=34:fontcolor=yellow:"
            f"box=1:boxcolor=black,tile=4x{POR_FOLHA // 4}", "-q:v", "4", str(pasta / "folha_%02d.jpg")])
    return sorted(pasta.glob("folha_*.jpg"))


def escolher_cortes(video: Path, frases: list[str], duracoes: list[float], pasta: Path) -> dict:
    lista = "\n".join(f"{i}. ({d:.1f} s) {f}" for i, (f, d) in enumerate(zip(frases, duracoes), 1))
    r = perguntar_com_imagens(OLHAR.format(total=duracao(video), passo=PASSO, frases=lista),
                              folhas(video, pasta))
    if r.get("tem_animal") is not True:
        raise Reprovado("o vídeo não mostra um animal")
    return r


def conferir_cortes(cortes: list[dict], duracoes: list[float], total: float) -> list[dict]:
    if len(cortes) != len(duracoes):
        raise Reprovado(f"{len(cortes)} cortes para {len(duracoes)} frases")
    saida = []
    for c, d in zip(cortes, duracoes):
        inicio = float(c["inicio"])
        if inicio < 0 or inicio + d > total:
            raise Reprovado(f"o corte em {inicio:.0f} s passa do fim do vídeo")
        def limite(chave, padrao, menor, maior):
            return min(max(float(c.get(chave, padrao)), menor), maior)
        saida.append({"inicio": inicio, "x": limite("x", .5, 0, 1), "y": limite("y", .5, 0, 1),
                      "zoom": limite("zoom", 1, 1, 1.5)})
    return saida


def trilha(segundos: float, destino: Path, semente: int) -> Path:
    """Fundo grave e lento feito em código: cada vídeo ganha outro tom, sem direito autoral."""
    import numpy as np
    sorte, taxa = np.random.default_rng(semente), 44100
    t = np.arange(int(segundos * taxa)) / taxa
    base = 55 * 2 ** (sorte.integers(0, 7) / 12)
    som = np.zeros_like(t)
    for mult, vol in ((1, .5), (1.5, .28), (2, .22), (2.4, .1), (3, .07)):
        lento = .6 + .4 * np.sin(2 * np.pi * sorte.uniform(.04, .11) * t + sorte.uniform(0, 6))
        som += vol * lento * np.sin(2 * np.pi * base * mult * (1 + sorte.uniform(-.002, .002)) * t)
    for inicio in np.arange(3, max(segundos - 2, 3.1), sorte.uniform(6, 8)):  # "ping" de sonar
        n = int(inicio * taxa)
        cauda = t[:len(t) - n]
        som[n:] += .16 * np.exp(-2.2 * cauda) * np.sin(2 * np.pi * base * 12 * cauda)
    som *= np.minimum(1, t / .4) * np.minimum(1, (segundos - t) / .4)
    pcm = (som / np.abs(som).max() * 30000).astype("<i2")
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(taxa)
        w.writeframes(pcm.tobytes())
    return destino


def _fixos(legenda: Path, roteiro: dict, total: float, gancho: float) -> None:
    """Acrescenta à legenda o texto de abertura, a profundidade, o crédito e o nome do canal."""
    estilos = (
        "Style: Gancho,DejaVu Sans,96,&H00FFFFFF,&H00FFFFFF,&H00301000,&H00000000,-1,0,0,0,100,100,0,0,1,9,4,8,70,150,330,1\n"
        "Style: Fundo,DejaVu Sans,46,&H00FFE9B0,&H00FFFFFF,&H00301000,&H00000000,-1,0,0,0,100,100,1,0,1,4,0,7,64,60,214,1\n"
        "Style: Credito,DejaVu Sans,28,&H30FFFFFF,&H00FFFFFF,&H60000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,7,64,200,274,1\n")
    s = legenda.read_text(encoding="utf-8").replace("\n[Events]", estilos + "\n[Events]", 1)
    fim = _tempo_ass(total)
    linhas = [f"Dialogue: 2,0:00:00.00,{_tempo_ass(gancho)},Gancho,,0,0,0,,{roteiro['tela'].upper()}",
              f"Dialogue: 1,0:00:00.00,{fim},Credito,,0,0,0,,Imagens: NOAA Ocean Exploration  ·  {NOME}"]
    if prof := roteiro.get("profundidade_m"):
        linhas.append(f"Dialogue: 1,0:00:00.00,{fim},Fundo,,0,0,0,,▼ {f'{int(prof):,}'.replace(',', '.')} m")
    legenda.write_text(s + "\n".join(linhas) + "\n", encoding="utf-8")


def _recorte(c: dict, larg: int, alt: int) -> str:
    """Janela 9:16 em volta do bicho, que fica acima da legenda."""
    h = min(alt, alt / c["zoom"])
    w = min(larg, h * L / A)
    x = min(max(c["x"] * larg - w / 2, 0), larg - w)
    y = min(max(c["y"] * alt - h * .4, 0), alt - h)
    return f"crop={w:.0f}:{h:.0f}:{x:.0f}:{y:.0f},scale={L}:{A}:flags=lanczos,setsar=1"


def fazer_capa(video: Path, quadro: dict, texto: str, pasta: Path) -> Path:
    """Miniatura: o bicho limpo em cima e o texto de abertura, bem grande, embaixo dele."""
    linhas = textwrap.wrap(texto.upper(), 11, break_long_words=False)[:3]
    letra = int(min(190, (L - 120) / (max(map(len, linhas)) * .76)))
    filtros = [_recorte(quadro, *tamanho(video)), "eq=gamma=1.6:contrast=1.15:saturation=1.3",
               "unsharp=5:5:0.8"]
    for i, linha in enumerate(linhas):
        arquivo = pasta / f"capa_{i}.txt"
        arquivo.write_text(linha, encoding="utf-8")
        cor = "0xFFE500" if i == len(linhas) - 1 else "white"
        filtros.append(f"drawtext=fontfile={FONTE}:textfile={arquivo}:fontsize={letra}:fontcolor={cor}:"
                       f"borderw=14:bordercolor=black:x=(w-text_w)/2:y={1270 + i * int(letra * 1.12)}")
    capa = pasta / "capa.jpg"
    _rodar(["ffmpeg", "-y", "-ss", f"{quadro['inicio']:.2f}", "-i", str(video), "-frames:v", "1",
            "-vf", ",".join(filtros), "-q:v", "2", str(capa)])
    return capa


def montar(video: Path, cortes: list[dict], duracoes: list[float], voz: Path, legenda: Path,
           pasta: Path, semente: int) -> Path:
    larg, alt = tamanho(video)
    entradas, filtros = [], []
    for i, (c, d) in enumerate(zip(cortes, duracoes)):
        entradas += ["-ss", f"{c['inicio']:.3f}", "-t", f"{d + .1:.3f}", "-i", str(video)]
        filtros.append(
            f"[{i}:v]{_recorte(c, larg, alt)},fps={FPS},"
            f"trim=duration={d:.3f},setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
    n, total = len(cortes), sum(duracoes)
    leg = str(legenda.resolve()).replace("\\", "/").replace(":", "\\:")
    filtros.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,"
                   f"eq=contrast=1.08:saturation=1.15,unsharp=5:5:0.5,ass='{leg}'[v]")
    som = trilha(total, pasta / "trilha.wav", semente)
    filtros.append(f"[{n + 1}:a]volume=0.16[m];[{n}:a]apad[f];[f][m]amix=inputs=2:duration=shortest:"
                   f"normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    saida = pasta / "video.mp4"
    _rodar(["ffmpeg", "-y", *entradas, "-i", str(voz), "-i", str(som), "-filter_complex", ";".join(filtros),
            "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium",
            "-crf", "20", "-maxrate", "6M", "-bufsize", "12M", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart", str(saida)])
    return saida


def conferir_video(video: Path) -> None:
    """Última trava antes de postar."""
    seg = duracao(video)
    if not 18 <= seg <= 60:
        raise Reprovado(f"o vídeo ficou com {seg:.0f} s")
    if tamanho(video) != (L, A):
        raise Reprovado("o vídeo não saiu em 1080x1920")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-vf", "blackdetect=d=0.6:pix_th=0.03",
                        "-af", "silencedetect=n=-45dB:d=2", "-f", "null", "-"], capture_output=True, text=True).stderr
    if re.search(r"black_start|silence_start", r):
        raise Reprovado("o vídeo tem trecho preto ou mudo")


def editar(video: dict, roteiro: dict, pasta: Path, escolhas: dict | None = None) -> tuple[Path, Path]:
    from midia import gerar_narracao
    original = pasta / "original.mp4"
    if not original.exists():
        baixar(video["mp4"], original)
    voz = pasta / "voz.mp3"
    palavras = gerar_narracao(" ".join(roteiro["frases"]), voz, "calm, curious, slightly mysterious")
    duracoes = tempos_das_cenas([{"narracao": f} for f in roteiro["frases"]], palavras, duracao(voz))
    # termina logo depois da última palavra: o fim emenda no começo
    duracoes[-1] = max(palavras[-1][2] + .15 - sum(duracoes[:-1]), .8)
    total = duracao(original)
    escolhas = escolhas or escolher_cortes(original, roteiro["frases"], duracoes, pasta)
    cortes = conferir_cortes(escolhas["cortes"], duracoes, total)
    # sem quadro próprio pra capa, usa o meio da cena de abertura
    quadro = escolhas.get("capa") or {**cortes[0], "inicio": cortes[0]["inicio"] + duracoes[0] / 2}
    capa = fazer_capa(original, conferir_cortes([quadro], [.1], total)[0], roteiro["tela"], pasta)
    legenda = gerar_legenda(palavras, pasta / "legenda.ass", margem=430)
    _fixos(legenda, roteiro, sum(duracoes), min(duracoes[0] + .3, 3))
    pronto = montar(original, cortes, duracoes, voz, legenda, pasta, sum(map(ord, video["id"])))
    conferir_video(pronto)
    print(f"[editor] pronto: {duracao(pronto):.1f} s")
    return pronto, capa
