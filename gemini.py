"""Chamadas HTTP à API do Gemini (texto e voz), com espera automática no limite grátis."""
import json
import time
import urllib.error
import urllib.request

import config

BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiErro(RuntimeError):
    def __init__(self, msg: str, codigo: int | None = None):
        super().__init__(msg)
        self.codigo = codigo


def _headers() -> dict:
    return {"Content-Type": "application/json", "x-goog-api-key": config.GEMINI_API_KEY}


def get(caminho: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(f"{BASE}/{caminho}", headers=_headers())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def post(caminho: str, corpo: dict, timeout: int = 180, tentativas: int = 3) -> dict:
    req = urllib.request.Request(
        f"{BASE}/{caminho}", data=json.dumps(corpo).encode(), headers=_headers()
    )
    for n in range(1, tentativas + 1):
        inicio = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                dados = json.loads(r.read())
            print(f"[gemini] {caminho.split(':')[0]} respondeu em {time.time() - inicio:.0f}s")
            return dados
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode(errors="ignore")[:600]
            # 429 = limite por minuto da camada grátis; 5xx = servidor ocupado
            if e.code in (429, 500, 502, 503, 504) and n < tentativas:
                print(f"[gemini] erro {e.code}, esperando {30 * n}s...")
                time.sleep(30 * n)
                continue
            raise GeminiErro(f"Gemini erro {e.code}: {detalhe}", e.code) from e
        except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
            print(f"[gemini] sem resposta em {time.time() - inicio:.0f}s ({e})")
            if n < tentativas:
                time.sleep(10)
                continue
            raise GeminiErro(f"Gemini não respondeu: {e}") from e
    raise GeminiErro("Gemini não respondeu")


# fontes que a busca do Google usou na última chamada com google=True
ultimas_fontes: list[str] = []


def _uma_chamada(modelo: str, prompt: str, json_saida: bool, temperatura: float = 1.0,
                 google: bool = False) -> str:
    global ultimas_fontes
    geracao = {"temperature": temperatura, "thinkingConfig": {"thinkingLevel": "low"}}
    if json_saida and not google:  # com a busca ligada, a saída JSON forçada não é aceita
        geracao["responseMimeType"] = "application/json"
    corpo = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
             "generationConfig": geracao}
    if google:
        corpo["tools"] = [{"google_search": {}}]
    try:
        dados = post(f"models/{modelo}:generateContent", corpo,
                     timeout=config.GEMINI_TIMEOUT, tentativas=1)
    except GeminiErro as e:
        if e.codigo != 400:
            raise
        # modelo não aceita o ajuste de raciocínio: tenta sem ele
        geracao.pop("thinkingConfig", None)
        dados = post(f"models/{modelo}:generateContent", corpo,
                     timeout=config.GEMINI_TIMEOUT, tentativas=1)
    candidato = dados["candidates"][0]
    if google:
        pedacos = (candidato.get("groundingMetadata") or {}).get("groundingChunks") or []
        ultimas_fontes = [c["web"].get("title") or c["web"].get("uri", "")
                          for c in pedacos if c.get("web")]
    partes = candidato["content"]["parts"]
    return "".join(p.get("text", "") for p in partes if not p.get("thought"))


def texto(prompt: str, json_saida: bool = True, voltas: int = 2,
          modelos: str | None = None, temperatura: float = 1.0, google: bool = False) -> str:
    """Pede texto ao Gemini. Passa por cada modelo de GEMINI_MODEL (separados por vírgula):
    se um estiver ocupado (503), no limite (429), travado ou fora do ar, vai direto pro próximo.
    Se todos falharem, espera um pouco e dá mais uma volta na lista."""
    modelos = [m.strip() for m in (modelos or config.GEMINI_MODEL).split(",") if m.strip()]
    ultimo = None
    erros: list[GeminiErro | Exception] = []
    for volta in range(1, voltas + 1):
        for modelo in list(modelos):
            try:
                return _uma_chamada(modelo, prompt, json_saida, temperatura, google)
            except (GeminiErro, KeyError, IndexError) as e:
                ultimo = e
                erros.append(e)
                print(f"[gemini] {modelo} falhou ({str(e)[:120].strip()}); indo pro próximo")
                if getattr(e, "codigo", None) == 404:
                    modelos.remove(modelo)  # modelo desligado: nem tenta na próxima volta
        if volta < voltas and modelos:
            print("[gemini] todos os modelos falharam; esperando 60s pra tentar de novo")
            time.sleep(60)
    raise GeminiErro(_resumo_dos_erros(erros, ultimo))


def _resumo_dos_erros(erros: list, ultimo) -> str:
    """Mensagem que explica o motivo de verdade (antes mostrava só o último erro,
    que muitas vezes era um modelo desligado e escondia a sobrecarga)."""
    codigos = [getattr(e, "codigo", None) for e in erros]
    if 503 in codigos or any("não respondeu" in str(e) for e in erros):
        return ("O Gemini está sobrecarregado agora (todos os modelos ocupados ou sem "
                "responder). É do lado do Google: tente de novo daqui a pouco.")
    if 429 in codigos:
        return ("A cota grátis do Gemini de hoje acabou. Ela volta por volta das 5h "
                "(horário de Brasília).")
    if codigos and all(c == 404 for c in codigos):
        return ("Os modelos do Gemini configurados foram desligados pelo Google. "
                f"Atualize GEMINI_MODEL. Detalhe: {ultimo}")
    return f"Nenhum modelo do Gemini respondeu. Último erro: {ultimo}"


PROMPT_IMAGEM = """Esta imagem vai ilustrar uma cena de um vídeo curto de curiosidades.
Cena desejada: {prompt}
Palavras-chave: {busca}

Aprove SOMENTE se as três coisas forem verdade:
1. Mostra o ASSUNTO PRINCIPAL das palavras-chave (o objeto, animal, lugar ou época certos).
   Não exija o mesmo enquadramento, ângulo, iluminação ou "clima" da descrição: é uma foto
   real de acervo, não a cena exata. Reprove só se mostrar OUTRA coisa (ex.: pediu soldados
   e mostra gente jogando cartas; pediu a Lua e mostra Saturno).
2. É uma foto ou ilustração bonita de se ver. Reprove gráfico, diagrama, mapa, tabela,
   captura de tela, documento, foto de laboratório/equipamento ou imagem com texto grande.
3. Não aparece rosto de pessoa real reconhecível. Exceção: a cena pede uma figura histórica
   já falecida pelo nome e a imagem é dela.

Responda SOMENTE com JSON: {{"serve": true ou false, "motivo": "curto"}}"""


def imagem_serve(imagem: bytes, prompt: str, busca: str) -> tuple[bool, str]:
    """Pergunta ao Gemini (modelos de GEMINI_MODEL) se a imagem serve para a cena."""
    import base64
    import subprocess

    # reduz para 512 px antes de mandar: mais rápido e gasta menos cota
    pequena = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", "pipe:0", "-vf", "scale=512:-2", "-frames:v", "1",
         "-f", "image2", "-c:v", "mjpeg", "-q:v", "5", "pipe:1"],
        input=imagem, capture_output=True, check=True,
    ).stdout
    corpo = {
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(pequena).decode()}},
            {"text": PROMPT_IMAGEM.format(prompt=prompt, busca=busca)},
        ]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    ultimo = None
    for modelo in [m.strip() for m in config.GEMINI_MODEL.split(",") if m.strip()]:
        try:
            dados = post(f"models/{modelo}:generateContent", corpo, timeout=60, tentativas=1)
            texto = "".join(p.get("text", "") for p in dados["candidates"][0]["content"]["parts"]
                            if not p.get("thought"))
            r = json.loads(texto[texto.find("{"): texto.rfind("}") + 1])
            return bool(r.get("serve")), str(r.get("motivo", ""))
        except (GeminiErro, KeyError, IndexError, ValueError) as e:
            ultimo = e
    raise GeminiErro(f"Nenhum modelo conferiu a imagem: {ultimo}")
