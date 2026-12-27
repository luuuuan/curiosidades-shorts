"""Agente 1, o pesquisador: vê o que está bombando no nicho, escolhe um vídeo do acervo e
escreve o roteiro usando só o que os cientistas da NOAA escreveram sobre ele."""
import json
import random
import re
from datetime import datetime, timedelta, timezone

from mar.base import CATALOGO, Reprovado, fila, historico, numeros, perguntar

BUSCAS = ["criaturas do fundo do mar", "animal do oceano profundo", "deep sea creature"]
# vídeo de equipe, tecnologia ou resumo de expedição: tem gente falando, não é bicho
NAO_E_BICHO = re.compile(
    r"\b(recap|interview|meet the|career|intern|webinar|highlights|mapping|sonar|dialogues|"
    r"explorer-in-training|technology|overview|trailer|introduc\w+|join \w+|explains?|discuss\w*|"
    r"shipwreck|wreck|crew|scientists? (?:talk|describe|share)\w*|expedition:|eDNA)\b", re.I)


def em_alta(yt, limite: int = 12) -> list[dict]:
    """Shorts do nicho nos últimos 30 dias, ordenados por views ÷ inscritos do canal: um canal
    pequeno que estourou diz mais sobre o tema do que um canal gigante."""
    desde = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in BUSCAS:
        r = yt.search().list(part="id", q=q, type="video", videoDuration="short", maxResults=25,
                             order="viewCount", publishedAfter=desde).execute()
        ids += [i["id"]["videoId"] for i in r.get("items", [])]
    videos = []
    for i in range(0, len(ids), 50):
        videos += yt.videos().list(part="snippet,statistics", id=",".join(ids[i:i + 50])).execute()["items"]
    canais = {v["snippet"]["channelId"] for v in videos}
    inscritos = {}
    for i in range(0, len(canais), 50):
        for c in yt.channels().list(part="statistics", id=",".join(list(canais)[i:i + 50])).execute()["items"]:
            inscritos[c["id"]] = int(c["statistics"].get("subscriberCount", 0))
    saida = {v["snippet"]["title"]: {
        "titulo": v["snippet"]["title"], "views": int(v["statistics"].get("viewCount", 0)),
        "vezes": round(int(v["statistics"].get("viewCount", 0))
                       / max(inscritos.get(v["snippet"]["channelId"], 0), 1000), 1)} for v in videos}
    return sorted(saida.values(), key=lambda x: -x["vezes"])[:limite]


def desempenho(yt) -> list[dict]:
    """Views dos últimos vídeos do próprio canal, para puxar o que já funcionou."""
    itens = [h for h in historico() if h.get("video_id")][-25:]
    if not itens:
        return []
    r = yt.videos().list(part="statistics", id=",".join(h["video_id"] for h in itens)).execute()
    views = {v["id"]: int(v["statistics"].get("viewCount", 0)) for v in r["items"]}
    return sorted(({"titulo": h["titulo"], "views": views.get(h["video_id"], 0)} for h in itens),
                  key=lambda x: -x["views"])


def candidatos(evitar: set[str], quantos: int = 45) -> list[dict]:
    usados = {h["acervo_id"] for h in historico()} | {d["id"] for d in fila()} | evitar
    livres = [v for v in json.loads(CATALOGO.read_text(encoding="utf-8"))
              if v["id"] not in usados and not NAO_E_BICHO.search(f"{v['titulo']} {v['descricao'][:400]}")]
    return random.sample(livres, min(quantos, len(livres)))


ESCOLHER = """Você escolhe a pauta de um canal brasileiro de Shorts sobre criaturas do fundo do mar.

ACERVO (vídeos que podemos usar):
{acervo}

O QUE ESTÁ BOMBANDO NO NICHO (vezes = views ÷ inscritos do canal):
{alta}

NOSSOS ÚLTIMOS VÍDEOS, do mais visto pro menos visto (não repita bicho nem gancho):
{nossos}

Escolha 1 vídeo do acervo em que:
- aparece um ANIMAL (não gente, navio, equipamento, rocha ou mapa);
- a descrição traz pelo menos 2 fatos concretos e estranhos sobre ele;
- dá uma pergunta que faz a pessoa ficar até o fim.
Use a lista de cima só como sinal de tema e formato. Não copie título de ninguém.
Responda SÓ com JSON: {{"id": "...", "por_que": "1 frase"}}"""

ESCREVER = """Escreva a narração de um Short em português do Brasil sobre este vídeo.

TÍTULO: {titulo}
TEXTO DOS CIENTISTAS (sua ÚNICA fonte de fatos):
{descricao}

REGRAS DE FATO
- Só afirme o que está no texto acima. Nada de memória, nada de completar com o que "deve ser".
- Se o texto diz "parece" ou "pode", você também diz. Não aumente número nem superlativo.
- "fontes": para cada frase, copie em inglês o trecho do texto que a sustenta. Pergunta,
  convite ou frase de ligação sem fato: "sem fato".

REGRAS DE ESCRITA
- 6 ou 7 frases, {minimo} a {maximo} palavras no total. Cada frase vira uma cena.
- Escreva pra ser OUVIDO, como quem conta um caso pra um amigo. Uma frase puxa a outra, com
  "só que", "aí", "enquanto", "porque". Frases de 10 a 16 palavras, com uma ou duas
  curtas de impacto. Acima de 17 palavras a cena fica longa e as pessoas saem. Uma lista de frases curtas e soltas soa como robô.
- A 2ª frase já traz outra coisa estranha do bicho. Lugar, data e profundidade só no fim, ou nem
  entram: contar isso no começo foi onde mais gente saiu.
- Corte o óbvio ("nadando na água") e o que não ajuda a história (quem achou, como identificou).
- Confira concordância e leia em voz alta: "bombas verdes", nunca "bombas verde".
- Exemplo do tom: "Mas experimenta incomodar. Aí ele solta uma dessas bombas, que acende em verde,
  e enquanto o predador olha pro clarão, o verme escapa."
- Frase 1: no máximo 8 palavras, o fato mais estranho DESTE bicho, que não serviria pra nenhum
  outro. Bom: "Esse verme anda armado com bombas." / "Esse peixe parece não ter cara."
  Ruim: "Olha que bicho estranho." Sem "você sabia".
- Abra uma pergunta até a 3ª frase e só responda perto do fim. Use "mas" e "então" pra dar tensão.
- Última frase emenda na primeira, pro vídeo parecer que não acabou. Ex.: "Então, se cruzar com
  ele, já sabe:" e volta em "Esse verme anda armado". Não termine em "porque...": a voz lê como pergunta.
- Fale como gente: palavra do dia a dia, metros em vez de pés. Nada de "fascinante",
  "incrível", "mergulhe", "nas profundezas", nem pedir like ou inscrição.

Responda SÓ com JSON:
{{"titulo": "até 60 caracteres, pergunta ou afirmação que o vídeo cumpre, 1 emoji, sem hashtag",
 "tela": "2 a 5 palavras em maiúsculas que dão curiosidade (CADÊ OS OLHOS?, NÃO MEXA COM ELE), nunca só o nome do bicho",
 "frases": ["..."], "fontes": ["..."],
 "profundidade_m": número exato do texto em metros, ou null se não houver ou se for uma faixa ("entre X e Y"),
 "descricao": "2 parágrafos curtos em português natural, só com fatos do texto",
 "legenda_tiktok": "1 ou 2 frases terminando com uma pergunta pra comentar",
 "tags": ["8 a 12 tags em português, sem #"]}}
{correcao}"""

CONFERIR = """Você é o checador. Compare cada frase com o TEXTO e reprove a que afirma algo que o
texto não diz, exagera, ou troca "parece", "pode" ou "provavelmente" por certeza. Reprove também erro
de português e frase que não se liga com a anterior. Tradução livre e linguagem popular são
permitidas. Pergunta e frase de ligação sem fato passam.
A última frase fica aberta de propósito ("já sabe:"), porque o vídeo recomeça na primeira: não reprove isso.

TEXTO: {descricao}

FRASES:
{frases}

TÍTULO: {titulo}
DESCRIÇÃO: {resumo}

Responda SÓ com JSON: {{"aprovado": true/false, "problemas": ["frase: o que está errado"]}}"""

MINIMO, MAXIMO = 60, 115
PEDIDO = 80  # os modelos escrevem menos do que se pede


def problemas_do_roteiro(r: dict, video: dict) -> list[str]:
    """Checagens de código, que não dependem da opinião de nenhum modelo."""
    erros = []
    palavras = sum(len(f.split()) for f in r["frases"])
    if not MINIMO <= palavras <= MAXIMO:
        erros.append(f"tem {palavras} palavras; precisa ficar entre {MINIMO} e {MAXIMO}")
    if palavras / len(r["frases"]) < 9:
        erros.append("frases curtas e soltas demais: junte ideias, uma puxando a outra")
    if len(r["frases"][0].split()) > 8:
        erros.append("a primeira frase passa de 8 palavras")
    if r["fontes"] and r["fontes"][0].strip().lower() == "sem fato":
        erros.append("a primeira frase é genérica: comece com o fato mais estranho deste bicho, com fonte")
    if len(r["titulo"]) > 70:
        erros.append("título longo demais")
    if len(r["fontes"]) != len(r["frases"]):
        erros.append("cada frase precisa de uma fonte")
    original = re.sub(r"\W+", " ", video["descricao"]).lower()
    for f, fonte in zip(r["frases"], r["fontes"]):
        if fonte.strip().lower() != "sem fato" and re.sub(r"\W+", " ", fonte).strip().lower() not in original:
            erros.append(f"o trecho citado não existe no texto: '{fonte[:60]}'")
    falado = " ".join([*r["frases"], r["titulo"], r["descricao"], str(r.get("profundidade_m") or "")])
    inventados = numeros(falado) - numeros(f"{video['titulo']} {video['descricao']} {video.get('na_tela', '')}")
    if inventados:
        erros.append(f"números que não estão no texto: {', '.join(sorted(inventados))}")
    return erros


def profundidade_exata(r: dict, video: dict) -> int | None:
    """Só mostra na tela uma profundidade que o texto crava; faixa ("409-566 m") fica fora."""
    texto = re.sub(r"(?<=\d),(?=\d{3})", "", f"{video['descricao']} {video.get('na_tela', '')}")
    faixa = re.search(r"\d\s*(?:-|–|to|and)\s*\d[\d.]*\s*(?:meters|m\b)", texto)
    return None if faixa or not r.get("profundidade_m") else int(float(r["profundidade_m"]))


def escolher(alta: list[dict], nossos: list[dict], evitar: set[str]) -> dict:
    lista = candidatos(evitar)
    if not lista:
        raise RuntimeError("Acervo esgotado: rode python -m mar.catalogo para atualizar")
    acervo = "\n".join(f"- id={v['id']} | {v['titulo']}: {v['descricao'][:420]}" for v in lista)
    r = perguntar(ESCOLHER.format(acervo=acervo, alta=json.dumps(alta, ensure_ascii=False),
                                  nossos=json.dumps(nossos[:15], ensure_ascii=False)))
    video = next((v for v in lista if v["id"] == r.get("id")), None)
    if not video:
        raise Reprovado("escolheu um vídeo que não está na lista")
    print(f"[pesquisador] {video['titulo']}: {r.get('por_que')}")
    return video


def escrever(video: dict, tentativas: int = 3) -> dict:
    correcao = ""
    for n in range(1, tentativas + 1):
        r = perguntar(ESCREVER.format(titulo=video["titulo"], descricao=video["descricao"],
                                      minimo=PEDIDO, maximo=MAXIMO, correcao=correcao), fortes=True)
        erros = problemas_do_roteiro(r, video)
        if not erros:
            veredito = perguntar(CONFERIR.format(
                descricao=video["descricao"], frases="\n".join(r["frases"]), titulo=r["titulo"],
                resumo=r["descricao"]), fortes=True, temperatura=0)
            if veredito.get("aprovado") is True:
                r["profundidade_m"] = profundidade_exata(r, video)
                return r
            erros = veredito.get("problemas") or ["o checador reprovou"]
        print(f"[pesquisador] roteiro {n} reprovado: {erros}")
        correcao = "CORRIJA (a versão anterior foi reprovada):\n- " + "\n- ".join(map(str, erros))
    raise Reprovado(f"roteiro reprovado {tentativas} vezes: {erros}")
