"""Checagem de fatos grátis (fontes.py + roteiro.py), sem internet: a rede é simulada."""
import json

import pytest

import config
import fontes
import gemini
import roteiro

ROTEIRO = {"tema": "O veneno do ornitorrinco", "fonte": "Australian Museum",
           "cenas": [{"narracao": "O ornitorrinco macho tem um esporão venenoso desde 1992."}]}

ARTIGO = "\n".join([
    "O ornitorrinco é um mamífero semiaquático endêmico da Austrália, que bota ovos e tem bico.",
    "== Distribuição ==",
    "A espécie vive em rios do leste australiano, em tocas cavadas nas margens dos cursos d'água.",
    "O macho tem um esporão venenoso nas patas traseiras; o veneno causa dor intensa, mas não é "
    "letal para humanos, segundo relatos médicos de 1992.",
    "Curto.",
])


@pytest.fixture(autouse=True)
def limpa_cache():
    fontes._cache.clear()
    yield
    fontes._cache.clear()


def test_termos_ignora_palavra_curta_e_digito_sozinho():
    assert fontes._termos("O veneno de 3 patas em 1992, com 2,5 cm") == {"veneno", "patas", "1992", "2,5"}


def test_melhores_paragrafos_resumo_mais_o_relevante():
    termos = fontes._termos("esporão venenoso patas traseiras 1992")
    trecho = fontes.melhores_paragrafos(ARTIGO, termos)
    linhas = trecho.split("\n")
    assert linhas[0].startswith("O ornitorrinco é um mamífero")    # o resumo sempre entra
    assert any("esporão venenoso" in l for l in linhas)
    assert "== Distribuição ==" not in trecho and "Curto." not in trecho


def test_melhores_paragrafos_descarta_artigo_que_nao_fala_do_roteiro():
    assert fontes.melhores_paragrafos(ARTIGO, fontes._termos("vulcão erupção islândia")) == ""


def test_melhores_paragrafos_respeita_limite():
    assert len(fontes.melhores_paragrafos(ARTIGO, fontes._termos("esporão venenoso 1992"),
                                          limite=150)) <= 151


def _rede_falsa(monkeypatch, titulo_pt="Ornitorrinco", texto=ARTIGO):
    chamadas = []
    monkeypatch.setattr(fontes, "sugerir_buscas",
                        lambda r: [{"pt": "Ornitorrinco", "en": ""}])
    monkeypatch.setattr(fontes, "_wiki_titulo",
                        lambda lingua, busca: chamadas.append(busca) or titulo_pt)
    monkeypatch.setattr(fontes, "_wiki_texto", lambda lingua, titulo: texto)
    monkeypatch.setattr(config, "TAVILY_API_KEY", "")
    return chamadas


def test_provas_numera_as_fontes_e_guarda_no_cache(monkeypatch):
    chamadas = _rede_falsa(monkeypatch)
    texto, nomes = fontes.provas(ROTEIRO)
    assert nomes == ["Wikipédia (pt): Ornitorrinco"]
    assert texto.startswith("[1] Wikipédia (pt): Ornitorrinco — https://pt.wikipedia.org/wiki/Ornitorrinco")
    fontes.provas(ROTEIRO)
    assert len(chamadas) == 1  # a 2ª checagem do mesmo tema não busca de novo


def test_provas_sem_nada_levanta_sem_provas(monkeypatch):
    _rede_falsa(monkeypatch, titulo_pt=None)
    with pytest.raises(fontes.SemProvas, match="Sem fontes"):
        fontes.provas(ROTEIRO)


def test_com_provas_entra_antes_do_roteiro():
    prompt = roteiro._com_provas("Checador.\nRoteiro:\n{...}", "[1] fonte")
    assert prompt.index("TRECHOS DAS FONTES") < prompt.index("Roteiro:")
    assert "[1] fonte" in prompt


def test_checagem_usa_as_provas_e_o_gemini_sem_busca(monkeypatch):
    monkeypatch.setattr(fontes, "provas", lambda r: ("[1] trecho", ["Wikipédia (pt): X"]))
    pedidos = []

    def texto_falso(prompt, **kw):
        pedidos.append(kw)
        assert "[1] trecho" in prompt
        return json.dumps({"aprovado": True, "problemas": []})

    monkeypatch.setattr(gemini, "texto", texto_falso)
    r = roteiro._perguntar(roteiro.PROMPT_CHECAGEM.format(roteiro="{}"), checagem=ROTEIRO)
    assert r["aprovado"] is True
    assert not pedidos[0].get("google")
    assert roteiro._checar_pesquisando.nomes == ["Wikipédia (pt): X"]


def test_sem_provas_vira_tentativa_descartada_e_nao_cai_no_google(monkeypatch):
    def sem(_):
        raise fontes.SemProvas("Sem fontes pra conferir 'x'")

    monkeypatch.setattr(fontes, "provas", sem)
    monkeypatch.setattr(config, "CHECAGEM_GOOGLE", True)
    monkeypatch.setattr(gemini, "texto", lambda *a, **k: pytest.fail("não devia chamar o Gemini"))
    with pytest.raises(ValueError, match="Sem fontes"):  # o laço do gerar_roteiro trata ValueError
        roteiro._checar_pesquisando("p", ROTEIRO)


def test_falha_tecnica_sem_alternativa_fica_indisponivel(monkeypatch):
    def quebra(_):
        raise RuntimeError("Wikipédia fora do ar")

    monkeypatch.setattr(fontes, "provas", quebra)
    monkeypatch.setattr(config, "CHECAGEM_GOOGLE", False)
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    with pytest.raises(roteiro.ChecagemIndisponivel, match="Wikipédia fora do ar"):
        roteiro._checar_pesquisando("p", ROTEIRO)
