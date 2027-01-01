"""Gera o roteiro e faz uma segunda passada checando os fatos.

LLM_PROVIDER=gemini (padrão, tem camada grátis) ou claude (pago).
"""
import json
import random

import config

PROMPT_ROTEIRO = """Você escreve roteiros de YouTube Shorts de CURIOSIDADES em português do Brasil.

Regras:
- Um único fato ou curiosidade surpreendente, VERDADEIRO e bem documentado. Nada de lenda
  urbana, "dizem que", estatística inventada ou exagero. Na dúvida, escolha outro tema.
- Evite saúde/medicina, política, religião, tragédias recentes e pessoas reais vivas.
- Varie a área: ciência, animais, espaço, história, geografia, corpo humano (sem conselho
  médico), tecnologia, idiomas, comida, objetos do dia a dia.
- TAMANHO: narração total entre 150 e 170 palavras (uns 62 a 70 segundos: o vídeo PRECISA
  passar de 1 minuto). A cena 1 (gancho) é curta, e CADA UMA das outras cenas tem de 11 a 15
  palavras (uma ideia por cena). Conte antes de responder: menos de 145 palavras no total é
  rejeitado. Para render 1 minuto sem enrolar, aprofunde: o porquê, um número concreto, uma
  comparação do dia a dia e um detalhe que quase ninguém conhece.
- FORMATO deste vídeo: {formato}
- ASSUNTO deste vídeo: {assunto}
- GANCHO (cena 1): no máximo 12 palavras, já com a parte mais chocante do fato. Proibido
  começar com 'Você sabia', 'Olá', 'Hoje', 'Neste vídeo', 'Vamos' ou qualquer apresentação.
  Bons exemplos: 'Existe um animal que nunca morre de velhice.' / 'O Brasil já teve dois
  imperadores e nenhum nasceu aqui.'
- NOMEIE O ASSUNTO: o gancho e o título dizem O QUE é (a baleia azul, a Lua, o garfo, a
  Antártida), nunca 'um animal', 'um predador', 'um objeto' escondendo o tema. Prefira a
  afirmação concreta e visual ('O coração da baleia azul tem o tamanho de um carro.') ou a
  pergunta 'E se...' com o assunto dentro.
- ANIMAIS E NATUREZA: o gancho NÃO pode soar como documentário ('A baleia azul é o maior
  animal...'). Comece pelo detalhe mais absurdo, com uma imagem que dá para ver na cabeça e
  um choque ou conflito ('Esse coração é tão grande que uma criança nadaria dentro dele.').
- CENA 2: segura quem passou do gancho. Abra uma dúvida ou uma virada ('Mas o motivo é ainda
  mais estranho.', 'E não é exagero:') e só responda nas cenas seguintes.
- Cada cena seguinte traz uma informação nova que aumenta a curiosidade; nada de repetir.
- FINAL: termine com uma frase curta de impacto que FECHA a história (uma conclusão ou um
  detalhe surpreendente). NUNCA repita no final palavras, frases ou a ideia do gancho, e não
  termine com reticências. NÃO termine pedindo para seguir, curtir ou comentar.
- Linguagem falada, frases curtas, sem emoji, sem hashtag na narração.
- Entre 10 e 13 cenas (a imagem troca a cada 4 a 6 segundos, ritmo rápido). Cada cena tem a narração e um prompt de imagem EM INGLÊS: imagem vertical,
  cinematográfica, detalhada, SEM texto escrito, sem logotipos, sem pessoas famosas.
- Em cada cena escolha o "visual":
  "video" SÓ quando uma filmagem real mostra exatamente o que a frase diz (ex.: a frase fala de
  tubarões -> filmagem de tubarão nadando). Bom para animais, natureza, espaço, cidades, comida,
  objetos do dia a dia.
  "imagem" para tudo que é histórico, antigo, abstrato, específico demais ou impossível de
  filmar (ex.: soldados persas, um imperador, uma ideia, uma estatística).
  Na dúvida, use "imagem": clipe que não combina com a fala estraga o vídeo.
- "busca": 2 ou 3 palavras em inglês do OBJETO principal que aparece na tela, bem concreto.
  Ela procura FOTOS REAIS (Wikimedia, NASA) e filmagens, então use o NOME PRÓPRIO sempre que
  existir: o lugar, o monumento, a espécie, o planeta, o objeto histórico ou a pessoa histórica
  já falecida (ex.: 'Colosseum Rome', 'tardigrade', 'Saturn rings', 'Titanic ship',
  'Napoleon portrait'). Sem nome próprio, o objeto concreto ('great white shark', 'high heel
  shoes'). Nada abstrato como 'power', 'trend' ou 'history'. (A proibição de pessoas famosas
  vale só para o prompt_imagem, que é gerado por IA.)
- "fonte": de onde vem o fato, de um jeito que dê para conferir (instituição, estudo com
  revista e ano, enciclopédia, museu). Ex.: 'Estudo da PNAS (2022), Universidade de Hong Kong'.
  Seja específico: 'NASA' ou 'estudos científicos' sozinhos não servem; diga QUAL página,
  missão, artigo ou verbete.
  Se você não consegue citar uma fonte real e específica, escolha outro fato. Nunca invente.
  Prefira fatos que estejam na Wikipédia: é lá que a checagem confere.
- Dentro dos textos, use aspas simples (') em vez de aspas duplas.

NÃO repita nenhum destes temas já publicados. Vale também para o MESMO fato com outras
palavras (ex.: 'o garfo já foi heresia' e 'o talher chamado de pecado' são o mesmo tema):
{anteriores}
{extras}
Responda SOMENTE com JSON válido neste formato:
{{
  "tema": "resumo do tema em poucas palavras",
  "titulo": "título que NOMEIA o assunto (nada de 'o animal fofo' ou 'o monstro marinho'), em pergunta ou afirmação concreta, até 70 caracteres, sem hashtag",
  "descricao": "2 ou 3 frases explicando o fato",
  "fonte": "fonte real e conferível do fato",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5"],
  "estilo_voz": "how the narrator should sound, IN ENGLISH (energy, pace, tone)",
  "cenas": [
    {{"narracao": "texto falado da cena", "visual": "video ou imagem",
      "prompt_imagem": "english image prompt",
      "busca": "2-3 simple english keywords to find real stock footage of this scene"}}
  ]
}}"""

# A velocidade da voz varia: o vídeo da Lua deu ~2,1 palavras/s, o do ornitorrinco ~2,65
# (120 palavras = 45 s). Alvo de 150-170 palavras para passar de 1 minuto (TikTok); se ainda
# faltar um pouco, o main.py desacelera a narração de leve (até 8%), sem silêncio no final.
MIN_PALAVRAS, MAX_PALAVRAS = 140, 200

FORMATOS = [
    "FATO ÚNICO: um fato surpreendente explicado do gancho ao porquê.",
    "3 FATOS: três curiosidades curtas sobre o mesmo assunto, da menos para a mais chocante.",
    "MITO OU VERDADE: uma crença MUITO comum (que quase todo mundo já ouviu), dita no gancho "
    "com o nome do assunto, o suspense e a resposta com o fato real.",
    "E SE...: o que aconteceria se algo mudasse, usando só o consenso científico. Diga o PRAZO "
    "real de cada efeito (horas, séculos, milhões de anos) e nada de exagero dramático como "
    "'colapso total' ou 'caos imediato'.",
    "ORIGEM: de onde veio algo do dia a dia (palavra, objeto, costume) — história verificada.",
    "COMPARAÇÃO: dois números ou tamanhos reais comparados de um jeito visual e surpreendente.",
    "HISTÓRIA BIZARRA: um episódio REAL e verificado do passado contado como história, com "
    "começo, meio e fim: onde e quando foi, quem estava envolvido, o que deu errado ou ficou "
    "estranho e como terminou. Gancho no estilo 'O dia em que...'.",
]

# Pesos pelo desempenho do canal. Views médias dos 27 primeiros vídeos: E SE 575,
# COMPARAÇÃO 495, ORIGEM 344, FATO ÚNICO 183, 3 FATOS 158, MITO OU VERDADE 138.
# Retenção (YouTube Analytics, 28 dias até 23/12/2026): história do talher 80% de 1:11,
# 'Terra gira mais rápido que o som' 140% (loop), E SE 53%, fatos de animais 35%.
# Amostra pequena: pesos suaves, nenhum formato some. Mesma ordem da lista FORMATOS.
PESOS_FORMATOS = [1, 1, 1, 3, 3, 3, 3]


# Espaço e planeta Terra puxam o topo nas duas redes (Facebook: 'O ouro da Terra veio de
# uma colisão de estrelas?' 1,4 mil views e metade dos seguidores do mês; YouTube: 'E se a
# Terra dobrasse', 'A Terra gira mais rápido que o som'). Cerca de metade dos vídeos sai
# nesse assunto; o resto fica livre pra não cansar o público.
ASSUNTO_FORTE = ("ESPAÇO, UNIVERSO OU PLANETA TERRA (estrelas, Sol, Lua, planetas, buracos "
                 "negros, origem dos elementos, oceanos, continentes, atmosfera, clima "
                 "extremo). Prefira o que parece impossível ou desmente uma crença comum.")
ASSUNTO_LIVRE = ("livre (história, animais, corpo humano, objetos do dia a dia, ciência...). "
                 "Varie em relação aos títulos já feitos.")
CHANCE_ASSUNTO_FORTE = 0.5


def _sortear_assunto() -> str:
    return ASSUNTO_FORTE if random.random() < CHANCE_ASSUNTO_FORTE else ASSUNTO_LIVRE


def _sortear_formato(excluir: str | None = None) -> str:
    opcoes = [(f, p) for f, p in zip(FORMATOS, PESOS_FORMATOS) if f != excluir]
    return random.choices([f for f, _ in opcoes], weights=[p for _, p in opcoes])[0]


PROMPT_CHECAGEM = """Você é um checador de fatos rigoroso. Verifique se TODAS as afirmações do
roteiro abaixo são verdadeiras, precisas e bem estabelecidas (sem exagero, sem número errado,
sem mito popular apresentado como fato).

Confira frase por frase, principalmente números, PRAZOS ('em poucas horas', 'em séculos',
'em milhões de anos'), comparações ('quase o mesmo que', 'maior que', 'o único') e
superlativos. Prazo errado é ERRO (ex.: dizer que algo leva séculos quando leva milhões de
anos). Arredondar é aceitável; mudar a conclusão não é (ex.: dizer
'pesam quase o mesmo' quando o estudo diz 20% é ERRO). Confira também se a "fonte" existe de
verdade e se ela sustenta o que a narração diz. Fonte vaga ('cientistas dizem', 'estudo da
NASA' sem dizer qual), inventada ou que diz outra coisa = reprovar.

Se você tiver a busca do Google, PESQUISE cada afirmação que não for conhecimento básico
antes de decidir. Confira com atenção especial:
- COMO e POR QUE as coisas acontecem (o mecanismo): ex.: dizer que o ouro nasce de "fusão"
  quando é captura de nêutrons é ERRO, mesmo que o resto esteja certo.
- Distâncias, tamanhos, locais e épocas (ex.: "viajou milhões de anos-luz" quando veio da
  nossa própria galáxia é ERRO).
- Certeza exagerada: "prova", "o único", "sempre", "nunca" quando a ciência ainda debate ou
  existem outras explicações = ERRO.
- "Mito" inventado só pra ter o que desmentir (uma crença que quase ninguém tem) = ERRO.

O que NÃO é erro (não reprove por isso):
- Frases de gancho e de efeito que não afirmam fato: "vai te surpreender", "poucos sabem",
  "muitos acham que..." (quando a crença é comum de verdade), "incrível", "bizarro".
- Simplificação de divulgação científica para leigos, desde que a pessoa não saia
  acreditando em algo FALSO (ex.: "a rotação empurra o equador para fora" está ok).
- Arredondamentos e palavras de intensidade quando a ordem de grandeza está certa.
- Detalhes técnicos que um vídeo de 1 minuto não precisa ter.
Pergunte-se: quem assistir vai sair acreditando em alguma coisa errada? Só reprove se sim.

Roteiro:
{roteiro}

Responda SOMENTE com JSON válido, sem texto antes ou depois:
{{"aprovado": true ou false, "problemas": ["frase errada -> o que é o certo", "..."]}}
Liste no máximo os 5 problemas mais graves; se aprovado, "problemas" fica vazio."""

PROMPT_CORRIGIR = """O roteiro abaixo foi reprovado na checagem de fatos por estes problemas:
{problemas}

PESQUISE cada problema e corrija APENAS esses trechos com a informação certa, escrevendo de
forma simples e sem exagero (nada de "nunca", "sempre", "o único" sem prova). Mantenha todo
o resto:
tema, gancho (cena 1), número de cenas, tamanho total (~mesma quantidade de palavras), final,
campos e formato JSON. Se um trecho não tiver como ser corrigido, troque por outro fato
verdadeiro e simples sobre o mesmo tema. Não invente nada.

Roteiro:
{roteiro}

Responda SOMENTE com o JSON completo do roteiro corrigido."""


def _extrair_json(texto: str) -> dict:
    """O 1º objeto JSON da resposta. Ignora o que vier depois (a IA às vezes repete o
    JSON ou comenta no fim, e isso dava "Extra data")."""
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fim == -1:
        raise ValueError("Resposta sem JSON")
    try:
        return json.loads(texto[inicio : fim + 1])
    except json.JSONDecodeError as e:
        try:
            obj, _ = json.JSONDecoder().raw_decode(texto, inicio)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        raise ValueError(f"JSON inválido: {e}") from e


# ---------------------------------------------------------------- Gemini
def _gemini(prompt: str) -> str:
    import gemini

    return gemini.texto(prompt)


# ---------------------------------------------------------------- Claude
def _claude(prompt: str) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=3000,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in msg.content if b.type == "text")


class ChecagemIndisponivel(RuntimeError):
    """Nenhuma IA com pesquisa na internet conseguiu conferir o roteiro."""


def _checar_openai(prompt: str) -> tuple[str, int]:
    """Checagem pela OpenAI com a ferramenta de pesquisa na web (pago, centavos por vídeo)."""
    from openai import OpenAI

    client = OpenAI(api_key=config.OPENAI_API_KEY)
    ultimo = None
    for modelo in [m.strip() for m in config.OPENAI_CHECK_MODEL.split(",") if m.strip()]:
        try:
            r = client.responses.create(
                model=modelo, input=prompt, tools=[{"type": "web_search"}],
                tool_choice="required", max_tool_calls=6, reasoning={"effort": "low"},
            )
            fontes = {a.url for item in r.output if getattr(item, "type", "") == "message"
                      for c in item.content for a in (getattr(c, "annotations", None) or [])
                      if getattr(a, "type", "") == "url_citation"}
            buscas = sum(1 for item in r.output if getattr(item, "type", "") == "web_search_call")
            if not buscas:
                raise RuntimeError("a OpenAI respondeu sem pesquisar")
            return r.output_text, max(len(fontes), buscas)
        except Exception as e:  # noqa: BLE001
            ultimo = e
            print(f"[roteiro] OpenAI {modelo} falhou na checagem ({config.ocultar(e)[:150]})")
    raise RuntimeError(f"OpenAI: {ultimo}")


BLOCO_PROVAS = """
ATENÇÃO: agora você NÃO tem acesso à internet. No lugar dela, abaixo estão trechos de fontes
que eu busquei sobre o tema (Wikipédia e outras), numerados. Use esses trechos como prova:
- Afirmação que CONTRADIZ os trechos = ERRO (diga o certo e cite o [número] do trecho).
- Afirmação específica (número, data, prazo, recorde, 'o único', mecanismo) que os trechos
  não confirmam: só aceite se for conhecimento consolidado que você conhece com segurança.
  Na dúvida, é ERRO ("não confirmado nas fontes").
- Para corrigir algo, use a informação dos trechos; não invente.

TRECHOS DAS FONTES:
{provas}
"""


def _com_provas(prompt: str, provas: str) -> str:
    """Põe os trechos das fontes antes do roteiro, no pedido de checagem ou de correção."""
    bloco = BLOCO_PROVAS.format(provas=provas)
    if "\nRoteiro:\n" in prompt:
        return prompt.replace("\nRoteiro:\n", bloco + "\nRoteiro:\n", 1)
    return prompt + "\n" + bloco


def _checar_com_fontes(prompt: str, roteiro: dict) -> str:
    """Checagem grátis: as provas vêm da Wikipédia (e do Tavily, se tiver chave) e o Gemini
    SEM busca (que é grátis) julga com os trechos na mão."""
    import fontes
    import gemini

    provas, nomes = fontes.provas(roteiro)
    texto = gemini.texto(_com_provas(prompt, provas), modelos=config.GEMINI_CHECK_MODEL,
                         temperatura=0.2, voltas=1)
    _extrair_json(texto)
    _checar_pesquisando.fontes = len(nomes)
    _checar_pesquisando.nomes = nomes
    print(f"[roteiro] checagem com {len(nomes)} fonte(s) buscadas (Wikipédia/Tavily)")
    return texto


def _pesquisar(prompt: str, roteiro: dict) -> str:
    """Pergunta a uma IA COM fontes da internet na mão (ver _checar_pesquisando)."""
    texto = _checar_pesquisando(prompt, roteiro)
    _pesquisar.fontes = _checar_pesquisando.fontes
    return texto


_pesquisar.fontes = 0


def _checar_pesquisando(prompt: str, roteiro: dict) -> str:
    """Confere os fatos SEMPRE com fontes da internet, nesta ordem:
    1. grátis: provas buscadas na Wikipédia (+ Tavily) e o Gemini julgando com elas;
    2. Gemini com busca no Google (CHECAGEM_GOOGLE=1; é pago nos modelos Gemini 3);
    3. OpenAI com pesquisa na web (se tiver OPENAI_API_KEY; pago).
    Sem nenhuma, o roteiro não é aprovado (a IA "de memória" deixava passar erro).
    Se a Wikipédia não tem nada do tema, levanta fontes.SemProvas: é melhor trocar de fato."""
    import fontes
    import gemini

    _checar_pesquisando.nomes = []
    erros = []
    try:
        return _checar_com_fontes(prompt, roteiro)
    except fontes.SemProvas:
        raise
    except Exception as e:  # noqa: BLE001
        erros.append(f"Wikipédia+Gemini: {str(e)[:150]}")
        print(f"[roteiro] checagem com fontes da Wikipédia falhou ({str(e)[:150]})")
    if config.CHECAGEM_GOOGLE:
        try:
            texto = gemini.texto(prompt, modelos=config.GEMINI_CHECK_MODEL,
                                 temperatura=0.2, google=True, voltas=1)
            _extrair_json(texto)
            if not gemini.ultimas_fontes:
                raise RuntimeError("o Gemini respondeu sem pesquisar")
            _checar_pesquisando.fontes = len(gemini.ultimas_fontes)
            _checar_pesquisando.nomes = list(gemini.ultimas_fontes)
            print(f"[roteiro] checagem com busca no Google ({_checar_pesquisando.fontes} fontes)")
            return texto
        except Exception as e:  # noqa: BLE001
            erros.append(f"Gemini+Google: {str(e)[:150]}")
            print(f"[roteiro] checagem com Google falhou ({str(e)[:150]})")
    if config.OPENAI_API_KEY:
        try:
            texto, n = _checar_openai(prompt)
            _extrair_json(texto)
            _checar_pesquisando.fontes = n
            print(f"[roteiro] checagem com pesquisa da OpenAI ({n} fontes)")
            return texto
        except Exception as e:  # noqa: BLE001
            erros.append(str(e)[:150])
    raise ChecagemIndisponivel(
        "não consegui conferir os fatos com fontes da internet, então não aprovei o roteiro "
        f"({'; '.join(erros) or 'nenhuma checagem configurada'}). "
        "Tente de novo daqui a pouco."
    )


_checar_pesquisando.fontes = 0
_checar_pesquisando.nomes = []


def _perguntar(prompt: str, checagem: dict | None = None) -> dict:
    """checagem = o roteiro sendo conferido: aí a resposta vem com fontes da internet."""
    if config.LLM_PROVIDER == "claude":
        texto = _claude(prompt)
    elif checagem is not None:
        texto = _checar_pesquisando(prompt, checagem)
    else:
        texto = _gemini(prompt)
    return _extrair_json(texto)


_PALAVRAS_VAZIAS = set("""a o as os um uma uns umas de da do das dos em na no nas nos por
pela pelo pelas pelos para pra com sem que se e é ou mais menos muito muita como quando
onde qual quais quem seu sua seus suas isso esse essa este esta ele ela eles elas foi era
ser são está estão tem têm ter dia vez anos ano mesmo ainda já não nunca sempre todo toda
todos todas sobre entre até depois antes realmente verdade verdadeira bizarra bizarro
incrível curiosidade origem fato fatos mito chocante segredo shorts curiosidades""".split())


def _radicais(texto: str) -> set[str]:
    import unicodedata
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c if c.isalnum() else " " for c in texto if not unicodedata.combining(c))
    return {p[:6] for p in texto.split() if len(p) >= 3 and p not in _PALAVRAS_VAZIAS}


def tema_repetido(roteiro: dict, titulos: list[str]) -> str | None:
    """Título já feito que é parecido demais com o novo (ou None).

    O Gemini recebe a lista de títulos, mas às vezes repete o tema assim mesmo (ex.: 'A luz
    daria sete voltas na Terra num segundo' duas vezes, 'atmosfera dobrasse' e depois
    'pressão atmosférica dobrasse'). Aqui o robô confere sozinho, pelas palavras principais."""
    import difflib

    novo = roteiro.get("titulo", "")
    r_novo = _radicais(novo) | _radicais(roteiro.get("tema", ""))
    r_titulo = _radicais(novo)
    for t in titulos:
        if not t:
            continue
        r_t = _radicais(t)
        comuns = r_titulo & r_t
        jaccard = len(comuns) / max(1, len(r_titulo | r_t))
        if (difflib.SequenceMatcher(None, novo.lower(), t.lower()).ratio() >= 0.85
                or len(r_novo & r_t) >= 3 or (len(comuns) >= 2 and jaccard >= 0.6)):
            return t
    return None


def _validar(r: dict) -> None:
    for campo in ("tema", "titulo", "descricao", "fonte", "tags", "cenas"):
        if campo not in r:
            raise ValueError(f"Roteiro sem o campo {campo}")
    if not 9 <= len(r["cenas"]) <= 15:
        raise ValueError(f"{len(r['cenas'])} cenas (esperado 10 a 13)")
    palavras = sum(len(c["narracao"].split()) for c in r["cenas"])
    if not MIN_PALAVRAS <= palavras <= MAX_PALAVRAS:
        raise ValueError(f"Narração com {palavras} palavras")
    gancho = len(r["cenas"][0]["narracao"].split())
    if not str(r.get("fonte", "")).strip():
        raise ValueError("Roteiro sem fonte")
    if gancho > 16:
        raise ValueError(f"Gancho com {gancho} palavras (máximo 12)")
    inicio = r["cenas"][0]["narracao"].strip().lower()
    for proibido in ("você sabia", "voce sabia", "olá", "ola,", "hoje", "neste vídeo", "vamos"):
        if inicio.startswith(proibido):
            raise ValueError(f"Gancho começa com '{proibido}'")


PROMPT_EXPANDIR = """O roteiro abaixo ficou curto: {palavras} palavras, e precisa de 150 a 170
(o vídeo tem de passar de 1 minuto). Aumente SEM mudar o tema nem os fatos que já estão lá:
acrescente 1 a 3 cenas com detalhes VERDADEIROS e conferíveis (o porquê, um número concreto,
uma comparação do dia a dia) e, se precisar, alongue um pouco as cenas existentes. Mantenha o
gancho (NÃO mexa na cena 1), o final de impacto, os mesmos campos e o mesmo formato JSON.
Cada cena nova precisa de narracao, visual, prompt_imagem e busca.

Roteiro:
{roteiro}

Responda SOMENTE com o JSON completo do roteiro aumentado."""


PROMPT_ENCURTAR = """O roteiro abaixo ficou longo demais: {palavras} palavras, e precisa ter
entre 155 e 170 no total. Encurte SEM mudar o tema e SEM inventar nada: corte repetições,
palavras de enchimento e a cena menos interessante, se precisar. Mantenha o gancho (NÃO mexa
na cena 1), o final de impacto, os mesmos campos e o mesmo formato JSON (cada cena com narracao, visual,
prompt_imagem e busca).

Roteiro:
{roteiro}

Responda SOMENTE com o JSON completo do roteiro encurtado."""


def _manter_base(original: dict, novo: dict) -> dict:
    """Depois de aumentar/encurtar/corrigir: garante os campos e não deixa o Gemini estragar
    o gancho (ele costumava alongar a cena 1 e o roteiro era descartado por isso)."""
    for campo in ("tema", "titulo", "descricao", "fonte", "tags", "estilo_voz"):
        novo.setdefault(campo, original.get(campo))
    try:
        gancho = original["cenas"][0]["narracao"]
        if len(gancho.split()) <= 16 and novo.get("cenas"):
            novo["cenas"][0]["narracao"] = gancho
    except (KeyError, IndexError, TypeError):
        pass
    return novo


def _encurtar_se_longo(roteiro: dict) -> dict:
    """Se passou do limite, pede para enxugar este roteiro em vez de jogar fora."""
    try:
        palavras = sum(len(c["narracao"].split()) for c in roteiro["cenas"])
    except (KeyError, TypeError):
        return roteiro
    if palavras <= MAX_PALAVRAS:
        return roteiro
    print(f"[roteiro] {palavras} palavras: pedindo para encurtar este mesmo roteiro")
    try:
        menor = _perguntar(PROMPT_ENCURTAR.format(
            palavras=palavras, roteiro=json.dumps(roteiro, ensure_ascii=False)))
    except Exception as e:  # noqa: BLE001
        print(f"[roteiro] não consegui encurtar ({e})")
        return roteiro
    return _manter_base(roteiro, menor)


PROMPT_ACENTOS = """O roteiro abaixo (JSON) saiu SEM ACENTOS (ex.: "voce", "alem",
"impossivel", "regiao"). Reescreva o MESMO JSON corrigindo só a acentuação e o cedilha do
português do Brasil nos campos titulo, descricao e narracao de cada cena. Não troque, não
acrescente e não tire nenhuma palavra; não mexa nos outros campos.

Roteiro:
{roteiro}

Responda SOMENTE com o JSON completo."""

_ACENTUADAS = set("áéíóúâêôãõàçÁÉÍÓÚÂÊÔÃÕÀÇ")


def _acentos(roteiro: dict) -> int:
    texto = roteiro.get("titulo", "") + " " + " ".join(c.get("narracao", "") for c in roteiro.get("cenas", []))
    return sum(ch in _ACENTUADAS for ch in texto)


def _acentuar_se_precisar(roteiro: dict) -> dict:
    """Às vezes o Gemini devolve o roteiro inteiro sem acento, e a legenda sai assim
    ("alem", "voce"). Um texto de ~150 palavras em português sempre tem vários acentos;
    com quase nenhum, pede a correção e só aceita se as palavras continuarem as mesmas."""
    if _acentos(roteiro) >= 4:
        return roteiro
    print("[roteiro] roteiro sem acentos: pedindo a correção da acentuação")
    try:
        novo = _perguntar(PROMPT_ACENTOS.format(roteiro=json.dumps(roteiro, ensure_ascii=False)))
        antes = [c["narracao"].split() for c in roteiro["cenas"]]
        depois = [c["narracao"].split() for c in novo["cenas"]]
        if ([len(x) for x in antes] != [len(x) for x in depois]
                or _acentos(novo) <= _acentos(roteiro)):
            raise ValueError("a correção mudou o texto ou não pôs acentos")
        for c_antigo, c_novo in zip(roteiro["cenas"], novo["cenas"]):
            c_antigo["narracao"] = c_novo["narracao"]
        roteiro["titulo"] = novo.get("titulo") or roteiro["titulo"]
        roteiro["descricao"] = novo.get("descricao") or roteiro["descricao"]
    except Exception as e:  # noqa: BLE001
        print(f"[roteiro] não consegui acentuar ({e}); segue como está")
    return roteiro


def _completar_se_curto(roteiro: dict) -> dict:
    """Se faltou pouco texto, pede para aumentar este roteiro em vez de jogar fora e
    escrever outro do zero (é o que mais falhava)."""
    try:
        palavras = sum(len(c["narracao"].split()) for c in roteiro["cenas"])
    except (KeyError, TypeError):
        return roteiro
    if palavras >= MIN_PALAVRAS or palavras < 50:
        return roteiro
    print(f"[roteiro] {palavras} palavras: pedindo para aumentar este mesmo roteiro")
    try:
        maior = _perguntar(PROMPT_EXPANDIR.format(
            palavras=palavras, roteiro=json.dumps(roteiro, ensure_ascii=False)))
    except Exception as e:  # noqa: BLE001
        print(f"[roteiro] não consegui aumentar ({e})")
        return roteiro
    return _manter_base(roteiro, maior)


def _extras(diretrizes: str, anterior: dict | None, feedback: str | None) -> str:
    partes = []
    if diretrizes:
        partes.append(
            "\nREGRAS DA DONA DO CANAL (têm prioridade sobre as regras acima):\n" + diretrizes
        )
    if anterior and feedback:
        partes.append(
            "\nESTE É UM ROTEIRO REFEITO. Versão anterior, que foi reprovada:\n"
            + json.dumps(anterior, ensure_ascii=False)
            + f"\n\nPedido de ajuste da dona do canal: {feedback}\n"
            "Atenda exatamente ao pedido. Mantenha o mesmo tema, a não ser que o pedido "
            "diga para trocar. Se o pedido for sobre a voz, ajuste o campo estilo_voz."
        )
    return "\n".join(partes) + "\n" if partes else ""


def extrair_regra(feedback: str) -> str | None:
    """Transforma um pedido de ajuste em regra permanente, se ele valer pra todos os vídeos."""
    prompt = (
        "A dona de um canal de Shorts de curiosidades deu este pedido de ajuste sobre um "
        f"vídeo:\n\n\"{feedback}\"\n\nSe o pedido traz uma preferência que deve valer para "
        "TODOS os próximos vídeos (estilo do texto, ritmo, voz, visual das imagens, tipo de "
        "tema, tamanho), reescreva como uma regra curta e geral em português. Se for algo só "
        "deste vídeo (trocar este tema específico, corrigir um fato deste vídeo), deixe vazio."
        '\n\nResponda SOMENTE com JSON: {"regra": "texto da regra ou vazio"}'
    )
    try:
        regra = (_perguntar(prompt).get("regra") or "").strip()
    except Exception as e:  # noqa: BLE001
        print(f"[roteiro] não consegui extrair regra: {e}")
        return None
    return regra or None


def gerar_roteiro(titulos_anteriores: list[str], diretrizes: str = "",
                  anterior: dict | None = None, feedback: str | None = None,
                  tentativas: int = 6) -> dict:
    if anterior:
        titulos_anteriores = [t for t in titulos_anteriores if t != anterior.get("titulo")]
    anteriores = "\n".join(f"- {t}" for t in titulos_anteriores) or "(nenhum ainda)"
    extras = _extras(diretrizes, anterior, feedback)
    formato = _sortear_formato()
    if anterior and anterior.get("formato"):
        formato = next((f for f in FORMATOS if f.startswith(anterior["formato"].upper())), formato)
    assunto = ASSUNTO_LIVRE if anterior else _sortear_assunto()
    print(f"[roteiro] formato: {formato.split(':')[0]} · assunto: "
          f"{'espaço/Terra' if assunto == ASSUNTO_FORTE else 'livre'}")
    ultimo_erro = None
    correcao = ""
    reprovacoes = 0
    for n in range(1, tentativas + 1):
        # formato que caiu 2x na checagem de fatos é trocado (exceto ao refazer um vídeo)
        if reprovacoes == 2 and not anterior:
            formato = _sortear_formato(excluir=formato)
            print(f"[roteiro] trocando para o formato: {formato.split(':')[0]}")
            correcao = ""
            reprovacoes = 0
        try:
            roteiro = _perguntar(
                PROMPT_ROTEIRO.format(anteriores=anteriores, extras=extras, formato=formato,
                                      assunto=assunto) + correcao
            )
            roteiro = _completar_se_curto(_encurtar_se_longo(_completar_se_curto(roteiro)))
            _validar(roteiro)
            if not anterior:
                parecido = tema_repetido(roteiro, titulos_anteriores)
                if parecido:
                    raise ValueError(f"Tema repetido: parecido com '{parecido}'")
            checagem = _perguntar(
                PROMPT_CHECAGEM.format(roteiro=json.dumps(roteiro, ensure_ascii=False)),
                checagem=roteiro,
            )
            for rodada in range(2):
                if checagem.get("aprovado") or not checagem.get("problemas"):
                    break
                # reprovado: quem corrige é a IA que pesquisa (sabe o fato certo); o Gemini
                # sem pesquisa trocava um erro por outro. Depois confere de novo.
                print(f"[roteiro] reprovado por {len(checagem['problemas'])} problema(s); "
                      f"corrigindo pesquisando (rodada {rodada + 1})")
                pedido = PROMPT_CORRIGIR.format(
                    problemas="\n".join(f"- {p}" for p in checagem["problemas"]),
                    roteiro=json.dumps(roteiro, ensure_ascii=False))
                try:
                    novo = _extrair_json(_pesquisar(pedido, roteiro))
                except ChecagemIndisponivel:
                    novo = _perguntar(pedido)
                corrigido = _manter_base(roteiro, novo)
                corrigido = _completar_se_curto(_encurtar_se_longo(_completar_se_curto(corrigido)))
                _validar(corrigido)
                roteiro = corrigido
                checagem = _perguntar(
                    PROMPT_CHECAGEM.format(roteiro=json.dumps(roteiro, ensure_ascii=False)),
                    checagem=roteiro,
                )
            if checagem.get("aprovado"):
                roteiro["checado_google"] = _checar_pesquisando.fontes
                if _checar_pesquisando.nomes:
                    roteiro["fontes_checagem"] = _checar_pesquisando.nomes[:8]
                roteiro["formato"] = formato.split(":")[0]
                roteiro = _acentuar_se_precisar(roteiro)
                print(f"[roteiro] aprovado: {roteiro['titulo']}")
                return roteiro
            reprovacoes += 1
            ultimo_erro = f"reprovado na checagem: {checagem.get('problemas')}"
            correcao = (
                "\n\nATENÇÃO: o roteiro anterior foi reprovado na checagem de fatos por isto: "
                f"{checagem.get('problemas')}. Escolha um fato sólido e sem polêmica.\n"
            )
        except (ValueError, KeyError, TypeError) as e:
            ultimo_erro = str(e)
            if ultimo_erro.startswith("Narração"):
                correcao = (
                    f"\n\nATENÇÃO: a versão anterior saiu com {ultimo_erro.split()[2]} palavras. "
                    "A narração TOTAL (somando todas as cenas) precisa ter entre 150 e 170 "
                    "palavras, para o vídeo passar de 1 minuto. Mantenha o gancho curto, mas "
                    "escreva 9 a 12 cenas depois dele com 11 a 15 palavras CADA, em 10 a 13 "
                    "cenas no total.\n"
                )
            elif ultimo_erro.startswith("Tema repetido"):
                correcao = (
                    f"\n\nATENÇÃO: a versão anterior foi descartada: {ultimo_erro}. Esse "
                    "assunto JÁ VIROU VÍDEO. Escolha um tema totalmente diferente, que não "
                    "apareça na lista de títulos já feitos, nem com outras palavras.\n"
                )
            elif "cenas (esperado" in ultimo_erro:
                correcao = (
                    f"\n\nATENÇÃO: a versão anterior saiu com {ultimo_erro.split()[0]} cenas. "
                    "Escreva entre 10 e 13 cenas, com 150 a 170 palavras no total.\n"
                )
            elif ultimo_erro.startswith("Sem fontes"):
                correcao = (
                    f"\n\nATENÇÃO: a versão anterior foi descartada: {ultimo_erro}. Escolha um "
                    "fato que esteja bem documentado na Wikipédia, pra dar pra conferir.\n"
                )
            elif ultimo_erro.startswith("Gancho"):
                correcao = (
                    f"\n\nATENÇÃO: a versão anterior foi descartada: {ultimo_erro}. A cena 1 "
                    "precisa ter no máximo 12 palavras e ir direto ao fato chocante.\n"
                )
        print(f"[roteiro] tentativa {n} descartada: {ultimo_erro}")
    raise RuntimeError(f"Não consegui um roteiro aprovado: {ultimo_erro}")
