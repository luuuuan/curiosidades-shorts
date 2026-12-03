"""Provas para a checagem de fatos, buscadas por nós mesmos (grátis).

A busca do Google dentro do Gemini (grounding) é paga nos modelos Gemini 3 em diante. Então
o robô busca as provas sozinho e o Gemini (sem busca, que é grátis) só julga o roteiro com
os trechos na mão:

  1. o Gemini sugere o que buscar (nomes de artigos, em português e inglês);
  2. Wikipédia (pt e en): API grátis e sem chave, ótima para curiosidades;
  3. Tavily (opcional, TAVILY_API_KEY, ~1.000 buscas/mês grátis): pra o que não está na Wikipédia.

Dos artigos, só vão para o Gemini os parágrafos que falam do que o roteiro afirma.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import config

UA = "curiosidades-shorts/1.0 (https://github.com/luuuuan/curiosidades-shorts)"
MAX_BUSCAS = 5             # assuntos buscados por roteiro
MAX_ARTIGOS = 8            # artigos da Wikipédia lidos (pt + en)
CHARS_POR_ARTIGO = 1800    # trecho mais relevante de cada artigo
PARAGRAFOS_POR_ARTIGO = 4
MIN_TERMOS = 2             # artigo sem nenhum parágrafo com 2 termos do roteiro é descartado

PROMPT_BUSCAS = """Vou conferir os fatos do roteiro abaixo na Wikipédia. Diga o que buscar:
de 3 a {maximo} assuntos, um por busca, cobrindo as afirmações principais (números, datas,
recordes, mecanismos). Use o nome provável do artigo (ex.: 'Ornitorrinco', 'Tardígrado',
'Grande Muralha da China'), não frases.

Roteiro:
{roteiro}

Responda SOMENTE com JSON: {{"buscas": [{{"pt": "assunto em português", "en": "subject in English"}}]}}"""

# fica guardado por tema: a correção e a nova checagem do mesmo roteiro não buscam de novo
_cache: dict[str, tuple[str, list[str]]] = {}


class SemProvas(ValueError):
    """Não achamos nada pra conferir o roteiro: melhor escolher outro fato."""


def _get_json(url: str, headers: dict | None = None, dados: bytes | None = None,
              timeout: int = 20) -> dict:
    req = urllib.request.Request(url, data=dados, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ------------------------------------------------------------------ o que buscar
def _texto_do_roteiro(roteiro: dict) -> str:
    narracao = " ".join(c.get("narracao", "") for c in roteiro.get("cenas", []))
    return f"Tema: {roteiro.get('tema', '')}\nFonte citada: {roteiro.get('fonte', '')}\n{narracao}"


def sugerir_buscas(roteiro: dict) -> list[dict]:
    """Assuntos para buscar. Se o Gemini falhar, usa o tema do roteiro."""
    import gemini

    reserva = [{"pt": roteiro.get("tema", ""), "en": ""}]
    try:
        texto = gemini.texto(PROMPT_BUSCAS.format(maximo=MAX_BUSCAS,
                                                  roteiro=_texto_do_roteiro(roteiro)),
                             temperatura=0.2, voltas=1)
        buscas = json.loads(texto[texto.find("{"): texto.rfind("}") + 1]).get("buscas") or []
        buscas = [b for b in buscas if isinstance(b, dict) and (b.get("pt") or b.get("en"))]
        return buscas[:MAX_BUSCAS] or reserva
    except Exception as e:  # noqa: BLE001
        print(f"[fontes] não consegui as buscas pelo Gemini ({str(e)[:120]}); usando o tema")
        return reserva


# ------------------------------------------------------------------ Wikipédia
def _wiki_titulo(lingua: str, busca: str) -> str | None:
    url = f"https://{lingua}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": busca, "srlimit": 1,
        "format": "json", "srnamespace": 0,
    })
    achados = (_get_json(url).get("query") or {}).get("search") or []
    return achados[0]["title"] if achados else None


def _wiki_texto(lingua: str, titulo: str) -> str:
    url = f"https://{lingua}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "prop": "extracts", "explaintext": 1, "titles": titulo,
        "redirects": 1, "format": "json",
    })
    paginas = (_get_json(url).get("query") or {}).get("pages") or {}
    return next(iter(paginas.values()), {}).get("extract", "") if paginas else ""


def _termos(texto: str) -> set[str]:
    """Palavras e números que importam (para achar os parágrafos certos)."""
    # números com 2+ dígitos (anos, medidas); dígito sozinho aparece em qualquer texto
    palavras = re.findall(r"[a-záéíóúâêôãõçà]{4,}|\d[\d.,]*\d", texto.lower())
    return {p.strip(".,") for p in palavras}


def melhores_paragrafos(texto: str, termos: set[str], limite: int = CHARS_POR_ARTIGO) -> str:
    """Os parágrafos do artigo que mais falam do roteiro (na ordem original), até o limite.
    O 1º parágrafo (o resumo do artigo) sempre entra."""
    paragrafos = [p.strip() for p in texto.split("\n") if len(p.strip()) > 80
                  and not p.strip().startswith("==")]
    if not paragrafos:
        return ""
    pontos = [(len(termos & _termos(p)), i) for i, p in enumerate(paragrafos)]
    if max(pontos)[0] < MIN_TERMOS:
        return ""  # o artigo não fala do que o roteiro afirma (ex.: busca genérica demais)
    escolhidos = {0} | {i for n, i in sorted(pontos, reverse=True)[:PARAGRAFOS_POR_ARTIGO - 1] if n}
    saida = ""
    for i in sorted(escolhidos):
        if len(saida) + len(paragrafos[i]) > limite:
            resto = limite - len(saida)
            if resto > 200:
                saida += paragrafos[i][:resto] + "…\n"
            break
        saida += paragrafos[i] + "\n"
    return saida.strip()


def _wikipedia(buscas: list[dict], termos: set[str]) -> list[tuple[str, str, str]]:
    """[(nome da fonte, link, trecho)] dos artigos achados, sem repetir."""
    pedidos = [(lingua, b[lingua]) for b in buscas for lingua in ("pt", "en") if b.get(lingua)]

    def um(pedido):
        lingua, busca = pedido
        try:
            titulo = _wiki_titulo(lingua, busca)
            if not titulo:
                return None
            trecho = melhores_paragrafos(_wiki_texto(lingua, titulo), termos)
            link = f"https://{lingua}.wikipedia.org/wiki/" + urllib.parse.quote(titulo.replace(" ", "_"))
            return (f"Wikipédia ({lingua}): {titulo}", link, trecho) if trecho else None
        except Exception as e:  # noqa: BLE001
            print(f"[fontes] Wikipédia {lingua} '{busca}' falhou ({str(e)[:100]})")
            return None

    with ThreadPoolExecutor(max_workers=4) as ex:
        achados = [a for a in ex.map(um, pedidos) if a]
    unicos = list({link: (nome, link, trecho) for nome, link, trecho in achados}.values())
    return unicos[:MAX_ARTIGOS]


# ------------------------------------------------------------------ Tavily (opcional)
def _tavily(buscas: list[dict]) -> list[tuple[str, str, str]]:
    if not config.TAVILY_API_KEY:
        return []
    achados = []
    for b in buscas[:3]:  # cada busca gasta 1 crédito dos ~1.000 grátis do mês
        consulta = b.get("en") or b.get("pt")
        try:
            r = _get_json("https://api.tavily.com/search",
                          {"Authorization": f"Bearer {config.TAVILY_API_KEY}",
                           "Content-Type": "application/json"},
                          json.dumps({"query": consulta, "max_results": 2,
                                      "search_depth": "basic"}).encode(), timeout=30)
            for item in r.get("results", []):
                if item.get("content"):
                    achados.append((item.get("title") or item["url"], item["url"],
                                    item["content"][:CHARS_POR_ARTIGO]))
        except Exception as e:  # noqa: BLE001
            print(f"[fontes] Tavily '{consulta}' falhou ({config.ocultar(e)[:100]})")
    return achados


# ------------------------------------------------------------------ juntando tudo
def formatar(achados: list[tuple[str, str, str]]) -> str:
    return "\n\n".join(f"[{n}] {nome} — {link}\n{trecho}"
                       for n, (nome, link, trecho) in enumerate(achados, 1))


def provas(roteiro: dict) -> tuple[str, list[str]]:
    """Texto com os trechos das fontes (numerados) e a lista com o nome de cada fonte.
    Levanta SemProvas se não achar nada sobre o tema."""
    chave = roteiro.get("tema") or roteiro.get("titulo", "")
    if chave in _cache:
        return _cache[chave]
    buscas = sugerir_buscas(roteiro)
    termos = _termos(_texto_do_roteiro(roteiro)) | {
        t for b in buscas for v in b.values() for t in _termos(str(v))}
    achados = _wikipedia(buscas, termos) + _tavily(buscas)
    print(f"[fontes] {len(achados)} fonte(s) para '{chave}': "
          + "; ".join(nome for nome, _, _ in achados)[:300])
    if not achados:
        raise SemProvas(f"Sem fontes pra conferir '{chave}' (Wikipédia não tem o assunto)")
    _cache[chave] = (formatar(achados), [nome for nome, _, _ in achados])
    return _cache[chave]
