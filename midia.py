"""Imagens e narração (com o tempo de cada palavra, para legenda e troca de cena).

Modo grátis (padrão):
  - Imagens: fotos reais (NASA, Wikimedia), IA da Cloudflare (FLUX), Pexels e Pixabay,
    na ordem de IMAGE_PROVIDER (se uma falhar, tenta a próxima)
  - Narração: Gemini TTS (reserva: edge-tts)
Modo pago (opcional): OpenAI para imagem e/ou voz.
"""
import re
import asyncio
import base64
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import config

ESTILO_IMAGEM = (
    " Vertical 9:16 composition, cinematic lighting, highly detailed, vibrant colors, "
    "no text, no letters, no watermark, no logos."
)

_ultima_pollinations = 0.0


def _com_retry(func, *args, tentativas: int = 3, **kwargs):
    for n in range(1, tentativas + 1):
        try:
            return func(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            codigo = getattr(e, "code", None)
            # cota do dia acabou: esperar 20 s não adianta, passa direto pra próxima fonte
            sem_credito = codigo == "insufficient_quota" or cota_esgotada(e)
            definitivo = isinstance(codigo, int) and 400 <= codigo < 500 and codigo != 429
            if n == tentativas or sem_credito or definitivo:
                raise
            espera = 20 * n
            print(f"[midia] erro ({e}); tentando de novo em {espera}s")
            time.sleep(espera)


# ---------------------------------------------------------------- imagens
def _imagem_pollinations(prompt: str, destino: Path) -> Path:
    global _ultima_pollinations
    # sem chave o limite é ~1 imagem a cada 15s
    if not config.POLLINATIONS_KEY:
        espera = 16 - (time.time() - _ultima_pollinations)
        if espera > 0:
            time.sleep(espera)

    texto = urllib.parse.quote(prompt + ESTILO_IMAGEM, safe="")
    params = {"width": 1080, "height": 1920, "model": config.POLLINATIONS_MODEL,
              "nologo": "true", "seed": int(time.time() * 1000) % 1_000_000}
    if config.POLLINATIONS_KEY:
        params["key"] = config.POLLINATIONS_KEY
        url = f"https://gen.pollinations.ai/image/{texto}?{urllib.parse.urlencode(params)}"
    else:
        url = f"https://image.pollinations.ai/prompt/{texto}?{urllib.parse.urlencode(params)}"

    req = urllib.request.Request(url, headers={"User-Agent": "curiosidades-shorts/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            dados = r.read()
            tipo = r.headers.get("Content-Type", "")
    finally:
        _ultima_pollinations = time.time()
    if not tipo.startswith("image/") or len(dados) < 5000:
        raise RuntimeError(f"Pollinations não devolveu imagem ({tipo})")
    destino.write_bytes(dados)
    return destino


def _imagem_openai(prompt: str, destino: Path) -> Path:
    from openai import OpenAI

    client = OpenAI(api_key=config.OPENAI_API_KEY)
    r = client.images.generate(
        model=config.OPENAI_IMAGE_MODEL,
        prompt=prompt + ESTILO_IMAGEM,
        size="1024x1536",
        quality=config.OPENAI_IMAGE_QUALITY,
        n=1,
    )
    item = r.data[0]
    if getattr(item, "b64_json", None):
        destino.write_bytes(base64.b64decode(item.b64_json))
    else:
        urllib.request.urlretrieve(item.url, destino)
    return destino


def _baixar(url: str, headers: dict | None = None, timeout: int = 120) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "curiosidades-shorts/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


FLUX1_SCHNELL = "@cf/black-forest-labs/flux-1-schnell"


def _imagem_cloudflare(prompt: str, destino: Path, busca: str | None = None) -> Path:
    """Imagem de IA na Cloudflare Workers AI (cota grátis diária). Usa o FLUX.2 [klein] 4B,
    bem melhor que o FLUX.1 schnell; se ele der erro (que não seja cota), cai pro schnell."""
    modelo = config.CLOUDFLARE_IMAGE_MODEL
    try:
        return _cloudflare_modelo(modelo, prompt, destino)
    except Exception as e:  # noqa: BLE001
        if modelo == FLUX1_SCHNELL or cota_esgotada(e):
            raise
        print(f"[midia] {modelo.split('/')[-1]} falhou ({config.ocultar(e)[:150]}); usando o FLUX.1 schnell")
        return _cloudflare_modelo(FLUX1_SCHNELL, prompt, destino)


def _cloudflare_modelo(modelo: str, prompt: str, destino: Path) -> Path:
    import json

    url = (f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}"
           f"/ai/run/{modelo}")
    texto = (prompt + ESTILO_IMAGEM)[:2048]
    if "flux-2" in modelo:
        # os modelos FLUX.2 só aceitam multipart/form-data, mesmo só com o prompt
        return _cloudflare_multipart(url, texto, destino)
    # o FLUX.1 schnell só aceita "prompt" e "steps"; qualquer campo a mais dá erro 400
    corpo = json.dumps({"prompt": texto, "steps": 6}).encode()
    req = urllib.request.Request(url, data=corpo, headers={
        "Authorization": f"Bearer {config.CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
        "User-Agent": "curiosidades-shorts/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            dados, tipo = r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        # a Cloudflare explica o motivo no corpo da resposta
        try:
            erros = json.loads(e.read()).get("errors", [])
            motivo = "; ".join(f"{x.get('code')}: {x.get('message')}" for x in erros) or e.reason
        except Exception:  # noqa: BLE001
            motivo = e.reason
        erro = RuntimeError(f"Cloudflare {e.code}: {motivo}")
        erro.code = e.code
        raise erro from e
    if tipo.startswith("image/"):
        destino.write_bytes(dados)
        return destino
    resposta = json.loads(dados)
    imagem = (resposta.get("result") or {}).get("image")
    if not imagem:
        raise RuntimeError(f"Cloudflare sem imagem: {str(resposta)[:300]}")
    destino.write_bytes(base64.b64decode(imagem))
    return destino


def _cloudflare_multipart(url: str, texto: str, destino: Path) -> Path:
    import requests

    # 768x1344 (em pé, múltiplo de 16): ~105 neurons por imagem, ~90 imagens/dia na cota grátis
    campos = {"prompt": (None, texto), "width": (None, "768"), "height": (None, "1344")}
    r = requests.post(url, files=campos, timeout=120, headers={
        "Authorization": f"Bearer {config.CLOUDFLARE_API_TOKEN}",
        "User-Agent": "curiosidades-shorts/1.0",
    })
    try:
        resposta = r.json()
    except ValueError:
        resposta = {}
    if r.status_code >= 400 or not resposta.get("success", True):
        erros = resposta.get("errors") or []
        motivo = "; ".join(f"{x.get('code')}: {x.get('message')}" for x in erros) or r.reason
        erro = RuntimeError(f"Cloudflare {r.status_code}: {motivo}")
        erro.code = r.status_code
        raise erro
    imagem = (resposta.get("result") or {}).get("image")
    if not imagem:
        raise RuntimeError(f"Cloudflare sem imagem: {str(resposta)[:300]}")
    destino.write_bytes(base64.b64decode(imagem))
    return destino


_pexels_usadas: set[int] = set()


def _imagem_pexels(prompt: str, destino: Path, busca: str | None = None) -> Path:
    """Foto real do Pexels (grátis), buscada pelas palavras-chave da cena."""
    import json
    import random

    termo = busca or " ".join(prompt.replace(",", " ").split()[:4])
    url = ("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": termo, "orientation": "portrait", "per_page": 15}))
    dados, _ = _baixar(url, {"Authorization": config.PEXELS_API_KEY}, timeout=30)
    fotos = [f for f in json.loads(dados).get("photos", []) if f["id"] not in _pexels_usadas]
    if not fotos:
        raise RuntimeError(f"Pexels sem foto para '{termo}'")
    foto = random.choice(fotos[:5])
    _pexels_usadas.add(foto["id"])
    imagem, _ = _baixar(foto["src"]["large2x"])
    destino.write_bytes(imagem)
    return destino


# ------------------------------------------------- imagens reais do tema (grátis, sem chave)
# Créditos das imagens com licença que pede atribuição (vão para a descrição do vídeo)
creditos: list[str] = []
_reais_usadas: set[str] = set()
_trava_reais = __import__("threading").Lock()
_UA_WIKI = "curiosidades-shorts/1.0 (https://github.com/luuuuan/curiosidades-shorts)"
# arquivos que quase nunca ficam bons como cena de vídeo
_EVITAR = re.compile(r"\b(map|mapa|flag|logo|coat of arms|diagram|chart|graph|signature|icon|"
                     r"seal|stamp|banknote|coin|plan|scheme|svg|text|page|document)\b", re.I)
# NASA: o acervo tem muita foto de evento, gente, laboratório e gráfico; nada disso serve
_EVITAR_NASA = re.compile(
    r"\b(administrator|ceremony|award|premiere|visit|visits|event|tour|briefing|conference|"
    r"speaks|speech|meeting|interview|hearing|portrait|headshot|crew|team|employees|students|"
    r"guests?|celebrity|actor|actress|lab|laboratory|test|testing|facility|engineer|technician|"
    r"plot|data|illustration of data|poster|press|panel|signing|reception)\b", re.I)
MAX_CHECAGENS = 3  # imagens conferidas pelo Gemini por cena e por fonte (poupa a cota grátis)
_LICENCAS_LIVRES = re.compile(r"^(public domain|pd|cc0|cc by(-sa)? [\d.]+|cc by(-sa)?)", re.I)


def _nao_achou(msg: str) -> RuntimeError:
    """Erro de "não tem foto": não adianta tentar de novo, passa direto pra próxima fonte."""
    erro = RuntimeError(msg)
    erro.code = 404
    return erro


def _termos(busca: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", busca.lower()) if len(t) > 2]


def _relevante(texto: str, termos: list[str]) -> bool:
    """Pelo menos metade das palavras da busca aparecem no título/descrição do arquivo."""
    texto = texto.lower()
    acertos = sum(1 for t in termos if t in texto)
    return bool(termos) and acertos >= max(1, (len(termos) + 1) // 2)


def _todos_no_titulo(titulo: str, termos: list[str]) -> bool:
    titulo = titulo.lower()
    return bool(termos) and all(t in titulo for t in termos)


def _aprovada(imagem: bytes, prompt: str, busca: str) -> bool:
    """O Gemini olha a imagem e diz se ela combina com a cena (e não é gráfico nem
    rosto de gente real). Se a checagem falhar, a imagem é descartada por segurança."""
    import gemini

    try:
        ok, motivo = gemini.imagem_serve(imagem, prompt, busca)
    except Exception as e:  # noqa: BLE001
        print(f"[midia] não consegui conferir a imagem ({str(e)[:100]}); descartando")
        return False
    if not ok:
        print(f"[midia] imagem recusada para '{busca}': {motivo[:120]}")
    return ok


def _sem_html(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", texto or "")).strip()


def _imagem_wikimedia(prompt: str, destino: Path, busca: str | None = None) -> Path:
    """Foto real do Wikimedia Commons (acervo da Wikipédia), só com licença livre."""
    import json

    if not busca:
        raise _nao_achou("cena sem 'busca'")
    termos = _termos(busca)
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:bitmap {busca}", "gsrnamespace": 6, "gsrlimit": 25,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1440,
    })
    dados, _ = _baixar(url, {"User-Agent": _UA_WIKI}, timeout=30)
    paginas = sorted((json.loads(dados).get("query") or {}).get("pages", {}).values(),
                     key=lambda p: p.get("index", 999))
    checagens = 0
    for p in paginas:
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        titulo = p.get("title", "")
        licenca = _sem_html((meta.get("LicenseShortName") or {}).get("value", ""))
        descricao = _sem_html((meta.get("ImageDescription") or {}).get("value", ""))[:300]
        if (info.get("mime") not in ("image/jpeg", "image/png")
                or min(info.get("width", 0), info.get("height", 0)) < 900
                or _EVITAR.search(titulo)
                or not _LICENCAS_LIVRES.match(licenca)
                or not _relevante(f"{titulo} {descricao}", termos)):
            continue
        with _trava_reais:
            if titulo in _reais_usadas:
                continue
            _reais_usadas.add(titulo)
        imagem, tipo = _baixar(info.get("thumburl") or info["url"], {"User-Agent": _UA_WIKI})
        if not tipo.startswith("image/"):
            continue
        checagens += 1
        if not _aprovada(imagem, prompt, busca):
            if checagens >= MAX_CHECAGENS:
                break
            continue
        destino.write_bytes(imagem)
        if not re.match(r"^(public domain|pd|cc0)", licenca, re.I):
            autor = _sem_html((meta.get("Artist") or {}).get("value", ""))
            if not autor or autor.lower().startswith(("file:", "arquivo:")) or len(autor) > 60:
                # obra derivada ou autor sem nome: credita pelo link do arquivo
                pagina = "commons.wikimedia.org/wiki/" + urllib.parse.quote(titulo.replace(" ", "_"))
                credito = f"{pagina} ({licenca})"
            else:
                credito = f"{autor} ({licenca}), via Wikimedia Commons"
            with _trava_reais:
                creditos.append(credito)
        print(f"[midia] Wikimedia: {titulo} [{licenca}] para '{busca}'")
        return destino
    raise _nao_achou(f"Wikimedia sem foto boa para '{busca}'")


def _imagem_nasa(prompt: str, destino: Path, busca: str | None = None) -> Path:
    """Foto da NASA (domínio público). Só serve para temas de espaço; nos outros não acha nada."""
    import json

    if not busca:
        raise _nao_achou("cena sem 'busca'")
    termos = _termos(busca)
    url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode(
        {"q": busca, "media_type": "image", "page_size": 25})
    dados, _ = _baixar(url, timeout=30)
    checagens = 0
    for item in (json.loads(dados).get("collection") or {}).get("items", []):
        info = (item.get("data") or [{}])[0]
        titulo = info.get("title", "")
        texto = f"{titulo} {info.get('description', '')[:400]}"
        nasa_id = info.get("nasa_id", "")
        # todas as palavras da busca no TÍTULO (as keywords da NASA são soltas demais)
        if (not nasa_id or not _todos_no_titulo(titulo, termos)
                or _EVITAR.search(titulo) or _EVITAR_NASA.search(texto)):
            continue
        with _trava_reais:
            if nasa_id in _reais_usadas:
                continue
            _reais_usadas.add(nasa_id)
        # versão grande da foto (a lista traz só a miniatura)
        arquivos, _ = _baixar(f"https://images-api.nasa.gov/asset/{urllib.parse.quote(nasa_id)}",
                              timeout=30)
        links = [i["href"] for i in json.loads(arquivos)["collection"]["items"]]
        link = next((l for sufixo in ("~large.jpg", "~medium.jpg", "~orig.jpg")
                     for l in links if l.endswith(sufixo)), None)
        if not link:
            continue
        imagem, tipo = _baixar(link.replace("http://", "https://"))
        if not tipo.startswith("image/") or len(imagem) < 30_000:
            continue
        checagens += 1
        if not _aprovada(imagem, prompt, busca):
            if checagens >= MAX_CHECAGENS:
                break
            continue
        destino.write_bytes(imagem)
        print(f"[midia] NASA: {info.get('title')} para '{busca}'")
        return destino
    raise _nao_achou(f"NASA sem foto para '{busca}'")


def _imagem_pixabay(prompt: str, destino: Path, busca: str | None = None) -> Path:
    """Foto do Pixabay (grátis, sem crédito obrigatório), com a mesma chave dos clipes."""
    import json
    import random

    termo = busca or " ".join(prompt.replace(",", " ").split()[:4])
    url = "https://pixabay.com/api/?" + urllib.parse.urlencode({
        "key": config.PIXABAY_API_KEY, "q": termo[:100], "image_type": "photo",
        "orientation": "vertical", "per_page": 20, "safesearch": "true",
    })
    dados, _ = _baixar(url, timeout=30)
    with _trava_reais:
        fotos = [h for h in json.loads(dados).get("hits", [])
                 if f"pixabay-{h['id']}" not in _reais_usadas]
        if not fotos:
            raise _nao_achou(f"Pixabay sem foto para '{termo}'")
        foto = random.choice(fotos[:5])
        _reais_usadas.add(f"pixabay-{foto['id']}")
    imagem, _ = _baixar(foto["largeImageURL"])
    destino.write_bytes(imagem)
    print(f"[midia] Pixabay foto #{foto['id']} para '{termo}'")
    return destino


# ---------------------------------------------------------------- clipes de vídeo
_pixabay_usados: set = set()
_trava_pixabay = __import__("threading").Lock()


def buscar_clipe(busca: str, destino: Path) -> Path:
    """Baixa um clipe real do Pixabay (grátis) para a cena. Levanta erro se não achar."""
    import json
    import random

    if not config.PIXABAY_API_KEY:
        raise RuntimeError("sem PIXABAY_API_KEY")
    url = "https://pixabay.com/api/videos/?" + urllib.parse.urlencode({
        "key": config.PIXABAY_API_KEY, "q": busca[:100], "per_page": 20,
        "safesearch": "true", "video_type": "film",
    })
    dados, _ = _baixar(url, timeout=30)
    hits = [h for h in json.loads(dados).get("hits", []) if h.get("duration", 0) >= 4]
    # só aceita clipe cujas tags tenham alguma palavra da busca (evita clipe aleatório)
    termos = [t for t in re.findall(r"[a-z]+", busca.lower()) if len(t) > 3]
    if termos:
        hits = [h for h in hits if any(t in h.get("tags", "").lower() for t in termos)]
    with _trava_pixabay:
        livres = [h for h in hits if h["id"] not in _pixabay_usados]
        if not livres:
            raise RuntimeError(f"Pixabay sem clipe para '{busca}'")
        # a ordem do Pixabay já é por relevância: fica entre os 3 primeiros,
        # preferindo os em pé (ficam melhores em 9:16)
        topo = livres[:3]
        em_pe = [h for h in topo if h["videos"]["medium"]["height"] > h["videos"]["medium"]["width"]]
        hit = random.choice(em_pe or topo)
        _pixabay_usados.add(hit["id"])
    versoes = hit["videos"]
    escolha = next((versoes[k] for k in ("large", "medium", "small")
                    if versoes.get(k, {}).get("url") and versoes[k].get("size", 0) < 60_000_000), None)
    if not escolha:
        raise RuntimeError("clipe do Pixabay sem versão baixável")
    conteudo, _ = _baixar(escolha["url"], timeout=120)
    destino.write_bytes(conteudo)
    print(f"[midia] clipe Pixabay #{hit['id']} para '{busca}' ({escolha['width']}x{escolha['height']})")
    return destino


def visual_da_cena(cena: dict, pasta: Path, n: int) -> Path:
    """Clipe real quando a cena pede vídeo e o Pixabay tem; senão, imagem de IA."""
    if cena.get("visual") == "video" and config.PIXABAY_API_KEY and cena.get("busca"):
        try:
            return _com_retry(buscar_clipe, cena["busca"], pasta / f"cena_{n:02d}.mp4", tentativas=2)
        except Exception as e:  # noqa: BLE001
            print(f"[midia] cena {n}: sem clipe ({config.ocultar(e)[:120]}); usando imagem")
    return gerar_imagem(cena["prompt_imagem"], pasta / f"cena_{n:02d}.png", cena.get("busca"))


def _provedores_imagem() -> list:
    disponiveis = {
        "nasa": (_imagem_nasa, True),
        "wikimedia": (_imagem_wikimedia, True),
        "cloudflare": (_imagem_cloudflare, bool(config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN)),
        "pexels": (_imagem_pexels, bool(config.PEXELS_API_KEY)),
        "pixabay": (_imagem_pixabay, bool(config.PIXABAY_API_KEY)),
        "openai": (lambda p, d, b=None: _imagem_openai(p, d), bool(config.OPENAI_API_KEY)),
        "pollinations": (lambda p, d, b=None: _imagem_pollinations(p, d), True),
    }
    ordem = [n.strip() for n in config.IMAGE_PROVIDER.split(",") if n.strip()]
    lista = [(n, disponiveis[n][0]) for n in ordem
             if n in disponiveis and disponiveis[n][1] and n not in _esgotadas]
    if not lista:
        raise RuntimeError(
            "Nenhuma fonte de imagem disponível (a cota do dia pode ter acabado). Configure "
            "CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN, PEXELS_API_KEY ou PIXABAY_API_KEY."
        )
    return lista


usou_pexels = False
# True quando alguma cena usou imagem criada por IA (fotorrealista). Decide o selo
# "conteúdo alterado ou sintético" do YouTube, que é obrigatório nesse caso.
usou_ia = False
FONTES_IA = {"openai", "cloudflare", "pollinations"}


_esgotadas: set[str] = set()  # fontes cuja cota do dia acabou: nem tenta de novo nesta execução


def cota_esgotada(erro) -> bool:
    texto = str(erro).lower()
    return any(p in texto for p in ("daily free allocation", "quota", "insufficient_quota",
                                    "credits"))


def gerar_imagem(prompt: str, destino: Path, busca: str | None = None) -> Path:
    """Tenta cada fonte de imagem em ordem (IMAGE_PROVIDER); se uma falhar, usa a próxima."""
    global usou_pexels, usou_ia
    ultimo = None
    for nome, func in _provedores_imagem():
        try:
            resultado = _com_retry(func, prompt, destino, busca, tentativas=2)
            if nome == "pexels":
                usou_pexels = True
            if nome in FONTES_IA:
                usou_ia = True
            return resultado
        except Exception as e:  # noqa: BLE001
            ultimo = e
            if cota_esgotada(e):
                _esgotadas.add(nome)
                print(f"[midia] cota do dia de {nome} acabou; pulando essa fonte até a próxima execução")
            print(f"[midia] imagem via {nome} falhou ({config.ocultar(e)[:150]}); tentando a próxima fonte")
    raise RuntimeError(f"Nenhuma fonte de imagem funcionou. Último erro: {config.ocultar(ultimo)}")


# ---------------------------------------------------------------- narração
async def _edge_async(texto: str, destino: Path) -> list[tuple[str, float, float]]:
    import edge_tts

    com = edge_tts.Communicate(texto, config.EDGE_VOICE, rate=config.EDGE_RATE,
                               boundary="WordBoundary")
    palavras = []
    with open(destino, "wb") as f:
        async for parte in com.stream():
            if parte["type"] == "audio":
                f.write(parte["data"])
            elif parte["type"] == "WordBoundary":
                inicio = parte["offset"] / 10_000_000
                fim = inicio + parte["duration"] / 10_000_000
                palavras.append((parte["text"], inicio, fim))
    return palavras


def _narracao_edge(texto: str, destino: Path) -> list[tuple[str, float, float]]:
    palavras = asyncio.run(_edge_async(texto, destino))
    if not palavras:
        raise RuntimeError("edge-tts não devolveu os tempos das palavras")
    return palavras


def _narracao_openai(texto: str, destino: Path) -> list[tuple[str, float, float]]:
    from openai import OpenAI

    client = OpenAI(api_key=config.OPENAI_API_KEY)
    extras = {"instructions": config.TTS_INSTRUCOES} if config.TTS_MODEL.startswith("gpt-4o") else {}
    with client.audio.speech.with_streaming_response.create(
        model=config.TTS_MODEL, voice=config.TTS_VOICE, input=texto,
        response_format="mp3", **extras,
    ) as resp:
        resp.stream_to_file(destino)
    with open(destino, "rb") as f:
        r = client.audio.transcriptions.create(
            model="whisper-1", file=f, language="pt",
            response_format="verbose_json", timestamp_granularities=["word"],
        )
    return [(w.word, float(w.start), float(w.end)) for w in r.words]


def _narracao_gemini(texto: str, destino: Path, estilo: str | None = None) -> list[tuple[str, float, float]]:
    import gemini

    audios, ultimo = [], None
    for modelo in [m.strip() for m in config.GEMINI_TTS_MODEL.split(",") if m.strip()]:
        corpo = {
            "model": modelo,
            "input": [{
                "type": "user_input",
                "content": [{
                    "type": "text",
                    "text": texto,
                    "annotations": [{"type": "speech_metadata",
                                     "style": f"{config.GEMINI_TTS_STYLE} {estilo or ''}".strip()}],
                }],
            }],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": config.GEMINI_TTS_VOICE}]},
        }
        try:
            dados = gemini.post("interactions", corpo, tentativas=1)
        except gemini.GeminiErro as e:
            ultimo = e
            print(f"[midia] voz {modelo} falhou ({str(e)[:120].strip()}); indo pro próximo")
            continue
        audios = [
            c["data"]
            for passo in dados.get("steps", []) if passo.get("type") == "model_output"
            for c in passo.get("content", []) if c.get("type") == "audio" and c.get("data")
        ]
        if audios:
            print(f"[midia] narração com {modelo}, voz {config.GEMINI_TTS_VOICE}")
            break
        ultimo = RuntimeError(f"{modelo} sem áudio: {str(dados)[:200]}")
    if not audios:
        raise RuntimeError(f"Nenhum modelo de voz do Gemini funcionou: {ultimo}")
    bruto = base64.b64decode(audios[-1])

    wav = destino.with_suffix(".wav")
    if bruto[:4] == b"RIFF":
        wav.write_bytes(bruto)
    else:  # PCM puro: 24 kHz, mono, 16 bits
        import wave
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(bruto)
    # o Gemini às vezes faz pausas dramáticas de mais de 1 s (o público sai nessa hora):
    # pausas acima de 0,45 s viram 0,3 s
    encurtar = ("silenceremove=start_periods=1:start_threshold=-45dB:stop_periods=-1:"
                "stop_duration=0.45:stop_threshold=-40dB:stop_silence=0.3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", encurtar,
                    "-c:a", "libmp3lame", "-b:a", "160k", "-ar", "48000", str(destino)],
                   check=True)
    return _tempos_por_audio(destino, texto)


def transcrever(arquivo: Path, idioma: str | None = "pt", vad: bool = False) -> list[tuple[str, float, float]]:
    """Transcreve áudio ou vídeo com o Whisper local: [(palavra, início, fim), ...]."""
    import numpy as np
    from faster_whisper import WhisperModel

    # decodifica com o ffmpeg (16 kHz mono) em vez de deixar o Whisper abrir o arquivo:
    # versões novas do PyAV quebram a leitura interna do faster-whisper
    pcm = subprocess.run(
        ["ffmpeg", "-v", "quiet", "-i", str(arquivo), "-vn", "-f", "s16le", "-ac", "1",
         "-ar", "16000", "-"],
        capture_output=True, check=True,
    ).stdout
    amostras = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    modelo = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
    segmentos, _ = modelo.transcribe(amostras, language=idioma, word_timestamps=True,
                                     vad_filter=vad)
    return [(w.word.strip(), w.start, w.end) for s in segmentos for w in (s.words or [])]


def _tempos_por_audio(audio: Path, texto: str) -> list[tuple[str, float, float]]:
    """Marca o tempo das palavras com Whisper local; sem ele, faz uma estimativa."""
    try:
        palavras = transcrever(audio)
    except Exception as e:  # noqa: BLE001
        print(f"[midia] Whisper falhou ({e}); legenda com tempo estimado")
        palavras = []
    return palavras or _tempos_estimados(audio, texto)


def _tempos_estimados(audio: Path, texto: str) -> list[tuple[str, float, float]]:
    """Divide a duração pelas palavras, proporcional ao tamanho e às pausas."""
    from video import duracao

    total = duracao(audio)
    palavras = texto.split()
    pesos = []
    for p in palavras:
        peso = len(p) + 2
        if p.endswith((".", "!", "?")):
            peso += 7
        elif p.endswith((",", ":", ";")):
            peso += 3
        pesos.append(peso)
    escala = total / sum(pesos)
    tempos, t = [], 0.0
    for p, peso in zip(palavras, pesos):
        dur = peso * escala
        tempos.append((p, t, t + dur * 0.85))
        t += dur
    return tempos


def gerar_narracao(texto: str, destino: Path, estilo: str | None = None) -> list[tuple[str, float, float]]:
    """Gera o áudio e devolve [(palavra, início, fim), ...]."""
    if config.TTS_PROVIDER == "openai":
        palavras = _com_retry(_narracao_openai, texto, destino)
    elif config.TTS_PROVIDER == "gemini":
        try:
            palavras = _narracao_gemini(texto, destino, estilo)
        except Exception as e:  # noqa: BLE001
            print(f"[midia] Gemini TTS falhou ({e}); usando edge-tts")
            palavras = _com_retry(_narracao_edge, texto, destino)
    else:
        palavras = _com_retry(_narracao_edge, texto, destino)

    # a legenda usa sempre a grafia do roteiro (com pontuação); o Whisper só dá o tempo
    return alinhar_ao_roteiro(texto.split(), palavras)


def _normal(w: str) -> str:
    import unicodedata
    w = unicodedata.normalize("NFKD", w.lower())
    return "".join(c for c in w if c.isalnum())


def alinhar_ao_roteiro(originais: list[str], palavras: list[tuple]) -> list[tuple]:
    """Troca o que o Whisper ouviu pelas palavras do roteiro, mantendo os tempos.

    Antes só trocava quando a contagem batia certinho; um nome difícil (ex.: 'Poisson'
    ouvido como 'Poaçon') fazia a legenda inteira sair com o erro do Whisper."""
    import difflib

    if not palavras:
        return palavras
    # Sempre alinha palavra a palavra. (Antes, quando a CONTAGEM batia, pareava pela posição:
    # se o Whisper juntava '380' numa palavra só e partia 'geo-coroa' em duas, a contagem
    # empatava e a legenda inteira do meio ficava deslocada até 2 s da fala.)
    sm = difflib.SequenceMatcher(None, [_normal(o) for o in originais],
                                 [_normal(w) for w, _, _ in palavras], autojunk=False)
    saida: list[tuple] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        n = i2 - i1
        if tag == "insert":  # o Whisper ouviu algo a mais: some da legenda
            continue
        if tag == "equal" or (tag == "replace" and n == j2 - j1):
            saida += [(originais[i1 + k], palavras[j1 + k][1], palavras[j1 + k][2])
                      for k in range(n)]
            continue
        if tag == "replace":  # contagens diferentes: espalha no mesmo intervalo
            ini, fim = palavras[j1][1], palavras[j2 - 1][2]
        else:  # "delete": o Whisper não ouviu; encaixa entre a anterior e a próxima
            ini = saida[-1][2] if saida else 0.0
            fim = palavras[j1][1] if j1 < len(palavras) else ini + 0.3 * n
            fim = max(fim, ini + 0.05 * n)
        passo = (fim - ini) / n
        saida += [(originais[i1 + k], ini + k * passo, ini + (k + 1) * passo)
                  for k in range(n)]
    return saida
