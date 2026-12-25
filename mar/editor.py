"""Agente 2, o editor: olha o vídeo original, escolhe uma cena para cada frase, corta em 9:16
seguindo o bicho e monta com narração, legenda, profundidade e crédito."""
import re
import subprocess
import textwrap
import urllib.request
import wave
from difflib import SequenceMatcher
from pathlib import Path

from capa import FONTE
from mar.base import NOME, Reprovado, perguntar_com_imagens
from video import _rodar, _tempo_ass, duracao, gerar_legenda, tempos_das_cenas

L, A, FPS = 1080, 1920, 30
ICONE = Path(__file__).with_name("icone.png")
PASSO = 2       # segundos entre os quadros mostrados ao Gemini
POR_FOLHA = 20  # quadros por folha (4 colunas x 5 linhas)

OLHAR = """Estas folhas mostram um vídeo de {total:.0f} s, um quadro a cada {passo} s. O tempo em
segundos está escrito no canto de cada quadro.

O vídeo vai virar um Short vertical. Narração, uma cena por frase:
{frases}

Escolha 1 trecho por frase, na ordem. Cada trecho precisa durar o tempo indicado.
- O bicho DA NARRAÇÃO tem que estar visível e inteiro no trecho todo. A frase 1 fica com a imagem mais forte.
- PROIBIDO: gente, rosto, logotipo, texto na tela, tela de título ou créditos, tela preta, gráfico, mapa,
  robô, equipamento, fundo vazio ou outro bicho.
- Se faltar cena boa, repita uma cena do bicho com outro zoom. Nunca complete com outra coisa.
- Quando a frase cita uma parte do corpo, prefira onde ela aparece.
- x e y: centro do que interessa na cena (a cabeça, quando a frase fala dela), de 0 a 1 (x=0 esquerda, y=0 topo). zoom: 1.0 a 1.8; use
  mais quando o bicho está pequeno, sem cortar o corpo.
- capa: o melhor quadro parado do vídeo pra miniatura, com o bicho grande e nítido (mesmas proibições).
Responda SÓ com JSON: {{"tem_animal": true/false, "cortes": [{{"inicio": s, "x": 0.5, "y": 0.5, "zoom": 1.0}}],
 "capa": {{"inicio": s, "x": 0.5, "y": 0.5, "zoom": 1.2}}}}
{correcao}"""

REVER = """Cada linha desta folha é uma cena de um Short sobre este bicho: {bicho}.
As 3 colunas são o começo, o meio e o fim da cena. O número da cena está no canto.
Reprove a cena em que, em qualquer coluna, o bicho não aparece, está minúsculo ou quase todo cortado, ou é outro
bicho; ou em que aparece texto, logotipo, título, mapa, robô, equipamento, gente ou tela preta.
Responda SÓ com JSON: {{"ruins": [{{"cena": 1, "motivo": "..."}}]}}"""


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


def escolher_cortes(video: Path, bicho: str, frases: list[str], duracoes: list[float], pasta: Path) -> dict:
    imagens = folhas(video, pasta)
    lista = "\n".join(f"{i}. ({d:.1f} s) {f}" for i, (f, d) in enumerate(zip(frases, duracoes), 1))
    correcao = ""
    for _ in range(3):
        r = perguntar_com_imagens(OLHAR.format(total=duracao(video), passo=PASSO, frases=lista,
                                               correcao=correcao), imagens)
        if r.get("tem_animal") is not True:
            raise Reprovado("o vídeo não mostra um animal")
        r["cortes"] = conferir_cortes(r["cortes"], duracoes, duracao(video))
        # a capa é revista junto, como se fosse a última cena
        capa = conferir_cortes([r.get("capa") or r["cortes"][0]], [.1], duracao(video))
        ruins = perguntar_com_imagens(REVER.format(bicho=bicho), [folha_das_cenas(
            video, r["cortes"] + capa, [*duracoes, .1], pasta)])["ruins"]
        if any(int(x["cena"]) == len(duracoes) + 1 for x in ruins):
            print("[editor] capa reprovada; vai um quadro de uma cena aprovada")
            r["capa"] = None
            ruins = [x for x in ruins if int(x["cena"]) <= len(duracoes)]
        if not r.get("capa"):
            aprovadas = [i for i in range(len(duracoes)) if i + 1 not in {int(x["cena"]) for x in ruins}]
            i = max(aprovadas or [0], key=lambda k: (k == 0, duracoes[k]))
            r["capa"] = {**r["cortes"][i], "inicio": r["cortes"][i]["inicio"] + duracoes[i] / 2}
        if not ruins:
            return r
        print(f"[editor] cenas reprovadas: {ruins}")
        if completos := completar(r["cortes"], duracoes, {int(x["cena"]) for x in ruins}):
            print("[editor] troquei as cenas ruins por outras já aprovadas")
            r["cortes"] = completos
            return r
        correcao = "CORRIJA estas cenas da tentativa anterior: " + "; ".join(
            f"cena {x['cena']}, que começava em {r['cortes'][int(x['cena']) - 1]['inicio']:.0f} s: {x['motivo']}"
            for x in ruins if 1 <= int(x["cena"]) <= len(r["cortes"]))
    raise Reprovado("não achou cenas boas do bicho para todas as frases")


def completar(cortes: list[dict], duracoes: list[float], ruins: set[int]) -> list[dict] | None:
    """Troca cena ruim por uma aprovada, com outro enquadramento e, se faltar tempo, mais lenta.
    Só vale quando a abertura e pelo menos metade das cenas foram aprovadas."""
    boas = [i for i in range(len(cortes)) if i + 1 not in ruins]
    if 0 not in boas or len(boas) < max(2, len(cortes) / 2):
        return None
    saida, usos = [dict(c) for c in cortes], {i: 1 for i in boas}
    for i in range(len(cortes)):
        if i in boas:
            continue
        cabem = [b for b in boas if duracoes[i] <= duracoes[b] * 1.6]
        if not cabem:
            return None
        # a menos usada; no empate, a que fica mais longe, pra repetição não saltar aos olhos
        b = min(cabem, key=lambda b: (usos[b], -abs(b - i)))
        usos[b] += 1
        zoom = cortes[b]["zoom"]
        saida[i] = {**cortes[b], "lento": max(1.0, duracoes[i] / duracoes[b]),
                    "zoom": zoom - .15 if zoom >= 1.15 else zoom + .1}
    return saida


def folha_das_cenas(video: Path, cortes: list[dict], duracoes: list[float], pasta: Path) -> Path:
    """Mostra como cada cena vai ficar já cortada: começo, meio e fim."""
    medidas, quadros = tamanho(video), pasta / "cenas"
    quadros.mkdir(exist_ok=True)
    n = 0
    for i, (c, d) in enumerate(zip(cortes, duracoes), 1):
        for t in (.05, d / 2, max(d - .15, .05)):
            _rodar(["ffmpeg", "-y", "-v", "error", "-ss", f"{c['inicio'] + t:.2f}", "-i", str(video), "-frames:v",
                    "1", "-vf", f"{_recorte(c, *medidas)},scale=270:480,drawtext=text='{i}':fontsize=60:"
                    "fontcolor=yellow:box=1:boxcolor=black", str(quadros / f"{n:03d}.jpg")])
            n += 1
    folha = pasta / "cenas.jpg"
    _rodar(["ffmpeg", "-y", "-v", "error", "-i", str(quadros / "%03d.jpg"), "-vf", f"tile=3x{len(cortes)}",
            "-frames:v", "1", "-q:v", "4", str(folha)])
    return folha


def conferir_cortes(cortes: list[dict], duracoes: list[float], total: float) -> list[dict]:
    if len(cortes) != len(duracoes):
        raise Reprovado(f"{len(cortes)} cortes para {len(duracoes)} frases")
    saida = []
    for c, d in zip(cortes, duracoes):
        inicio = float(c["inicio"])
        if inicio < 0 or inicio + d / float(c.get("lento", 1)) > total:
            raise Reprovado(f"o corte em {inicio:.0f} s passa do fim do vídeo")
        def limite(chave, padrao, menor, maior):
            return min(max(float(c.get(chave, padrao)), menor), maior)
        saida.append({"inicio": inicio, "x": limite("x", .5, 0, 1), "y": limite("y", .5, 0, 1),
                      "zoom": limite("zoom", 1, 1, 1.8), "lento": float(c.get("lento", 1))})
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
        "Style: Gancho,DejaVu Sans,96,&H00FFFFFF,&H00FFFFFF,&H00301000,&H00000000,-1,0,0,0,100,100,0,0,1,9,4,8,70,150,960,1\n"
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
    """Miniatura: o bicho em cima, o texto embaixo dele e o ícone do canal centralizado.
    Tudo fica longe do rodapé, que o TikTok corta na grade do perfil."""
    linhas = textwrap.wrap(texto.upper(), 11, break_long_words=False)[:3]
    letra = int(min(170, (L - 120) / (max(map(len, linhas)) * .76), 330 / (len(linhas) * 1.12)))
    # sobe a imagem para o texto não cobrir o bicho; a faixa que sobra embaixo é espelhada
    sobe = int(quadro.get("sobe", 160))
    filtros = [_recorte(quadro, *tamanho(video)), f"crop={L}:{A - sobe}:0:{sobe}", f"pad={L}:{A}",
               f"fillborders=bottom={sobe}:mode=mirror",
               f"eq=gamma={float(quadro.get('gama', 1.6))}:contrast=1.15:saturation=1.3", "unsharp=5:5:0.8"]
    for i, linha in enumerate(linhas):
        arquivo = pasta / f"capa_{i}.txt"
        arquivo.write_text(linha, encoding="utf-8")
        cor = "0xFFE500" if i == len(linhas) - 1 else "white"
        filtros.append(f"drawtext=fontfile={FONTE}:textfile={arquivo}:fontsize={letra}:fontcolor={cor}:"
                       f"borderw=14:bordercolor=black:x=(w-text_w)/2:y={1115 + i * int(letra * 1.12)}")
    capa = pasta / "capa.jpg"
    _rodar(["ffmpeg", "-y", "-ss", f"{quadro['inicio']:.2f}", "-i", str(video), "-i", str(ICONE),
            "-filter_complex", f"[0:v]{','.join(filtros)}[f];[f][1:v]overlay=(W-w)/2:1480[v]",
            "-map", "[v]", "-frames:v", "1", "-q:v", "2", str(capa)])
    return capa


def montar(video: Path, cortes: list[dict], duracoes: list[float], voz: Path, legenda: Path,
           pasta: Path, semente: int) -> Path:
    larg, alt = tamanho(video)
    entradas, filtros = [], []
    for i, (c, d) in enumerate(zip(cortes, duracoes)):
        entradas += ["-ss", f"{c['inicio']:.3f}", "-t", f"{d / c.get('lento', 1) + .1:.3f}", "-i", str(video)]
        filtros.append(
            f"[{i}:v]{_recorte(c, larg, alt)},setpts=PTS*{c.get('lento', 1):.3f},fps={FPS},"
            f"trim=duration={d:.3f},setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
    n, total = len(cortes), sum(duracoes)
    leg = str(legenda.resolve()).replace("\\", "/").replace(":", "\\:")
    filtros.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,"
                   f"eq=contrast=1.08:saturation=1.15,unsharp=5:5:0.5,ass='{leg}'[v]")
    som = trilha(total, pasta / "trilha.wav", semente)
    # só a voz é nivelada; nivelar tudo junto fazia a trilha crescer nas pausas da fala
    filtros.append(f"[{n}:a]loudnorm=I=-14.5:TP=-2:LRA=7,aresample=48000,apad[f];"
                   f"[{n + 1}:a]highpass=f=70,volume=0.05,aresample=48000[m];"
                   f"[f][m]amix=inputs=2:duration=shortest:normalize=0,alimiter=limit=0.84[a]")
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


def com_a_grafia_do_roteiro(texto: str, palavras: list[tuple]) -> list[tuple[str, float, float]]:
    """A legenda usa sempre o texto do roteiro. Do áudio vem só o tempo, porque a transcrição erra
    ("em terra" virou "interra")."""
    limpa = lambda p: re.sub(r"\W", "", p).lower()  # noqa: E731
    certas = texto.split()
    if len(certas) == len(palavras):
        return [(c, i, f) for c, (_, i, f) in zip(certas, palavras)]
    saida = []
    for op, a1, a2, b1, b2 in SequenceMatcher(None, [limpa(p) for p in certas],
                                              [limpa(p[0]) for p in palavras], autojunk=False).get_opcodes():
        if op == "equal":
            saida += [(certas[a1 + k], *palavras[b1 + k][1:]) for k in range(a2 - a1)]
        elif a2 > a1:  # divide entre as palavras certas o tempo que o trecho ocupou
            ini = palavras[b1][1] if b2 > b1 else (palavras[b1 - 1][2] if b1 else 0.0)
            fim = palavras[b2 - 1][2] if b2 > b1 else (palavras[b1][1] if b1 < len(palavras) else ini + .3)
            passo = max(fim - ini, .02) / (a2 - a1)
            saida += [(certas[a1 + k], ini + k * passo, ini + (k + 1) * passo) for k in range(a2 - a1)]
    return saida


def encurtar_pausas(voz: Path, palavras: list[tuple], maior: float = .36, fica: float = .26) -> list[tuple]:
    """As vozes sintéticas param quase 1 s em cada ponto. Corta o miolo dessas pausas."""
    trechos, novas, inicio, tirado = [], [], 0.0, 0.0
    for i, (p, ini, fim) in enumerate(palavras):
        antes = palavras[i - 1][2] if i else 0.0
        if ini - antes > maior:
            trechos.append((inicio, antes + fica / 2))
            inicio = ini - fica / 2
            tirado += inicio - trechos[-1][1]
        novas.append((p, ini - tirado, fim - tirado))
    trechos.append((inicio, duracao(voz)))
    trechos = [(a, b) for a, b in trechos if b - a > .03]
    cortes = "".join(f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.01,"
                     f"afade=t=out:st={b - a - .01:.3f}:d=0.01[p{i}];" for i, (a, b) in enumerate(trechos))
    inteira = voz.with_name("voz_inteira.mp3")
    voz.replace(inteira)
    _rodar(["ffmpeg", "-y", "-v", "error", "-i", str(inteira), "-filter_complex",
            cortes + "".join(f"[p{i}]" for i in range(len(trechos))) + f"concat=n={len(trechos)}:v=0:a=1[a]",
            "-map", "[a]", "-b:a", "192k", str(voz)])
    return novas


def editar(video: dict, roteiro: dict, pasta: Path, escolhas: dict | None = None) -> tuple[Path, Path]:
    from midia import gerar_narracao
    original = pasta / "original.mp4"
    if not original.exists():
        baixar(video["mp4"], original)
    voz = pasta / "voz.mp3"
    # palavra composta comprida não cabe na largura da legenda: "bombardeiro-verde" vira duas
    roteiro = {**roteiro, "frases": [re.sub(r"\b\w{4,}-\w{4,}\b", lambda m: m[0].replace("-", " ") if len(m[0]) > 12
                                            else m[0], f) for f in roteiro["frases"]]}
    fala = " ".join(roteiro["frases"])
    palavras = com_a_grafia_do_roteiro(fala, gerar_narracao(fala, voz))
    palavras = encurtar_pausas(voz, palavras)
    duracoes = tempos_das_cenas([{"narracao": f} for f in roteiro["frases"]], palavras, duracao(voz))
    # termina logo depois da última palavra: o fim emenda no começo
    duracoes[-1] = max(palavras[-1][2] + .15 - sum(duracoes[:-1]), .8)
    total = duracao(original)
    da_fila = bool(escolhas)
    escolhas = escolhas or escolher_cortes(
        original, f"{video['titulo']}. {video['descricao'][:300]}", roteiro["frases"], duracoes, pasta)
    cortes = conferir_cortes(escolhas["cortes"], duracoes, total)
    # sem quadro próprio pra capa, usa o meio da cena de abertura
    quadro = escolhas.get("capa") or {**cortes[0], "inicio": cortes[0]["inicio"] + duracoes[0] / 2}
    if not da_fila:  # escolha do Gemini: garante o bicho inteiro na miniatura
        quadro = {**conferir_cortes([quadro], [.1], total)[0], "zoom": min(float(quadro.get("zoom", 1)), 1.3)}
    capa = fazer_capa(original, quadro, roteiro["tela"], pasta)
    legenda = gerar_legenda(palavras, pasta / "legenda.ass", margem=430)
    _fixos(legenda, roteiro, sum(duracoes), min(duracoes[0] + .3, 3))
    pronto = montar(original, cortes, duracoes, voz, legenda, pasta, sum(map(ord, video["id"])))
    conferir_video(pronto)
    print(f"[editor] pronto: {duracao(pronto):.1f} s")
    return pronto, capa
