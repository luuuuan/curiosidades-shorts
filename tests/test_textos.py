"""Textos que vão pro público: descrição, hashtags, legenda do Telegram."""
import main
import redes
import telegram_bot as tg


def test_hashtags_shorts_uma_vez_no_fim_sem_acento():
    h = redes.hashtags(["Ciência", "shorts", "animais", "animais"]).split()
    assert h[-1] == "#shorts" and h.count("#shorts") == 1
    assert "#ciencia" in h and h.count("#animais") == 1
    assert h[:3] == ["#curiosidades", "#mundocurioso", "#vocesabia"]


def test_hashtags_respeita_limite():
    h = redes.hashtags([f"tema{i}" for i in range(30)], limite=10).split()
    assert len(h) == 10 and h[-1] == "#shorts"


def test_credito_curto():
    assert redes._credito_curto("Fulano (CC BY 4.0), via Wikimedia Commons") == "Fulano (CC BY 4.0)"
    assert (redes._credito_curto("commons.wikimedia.org/wiki/File%3AX.jpg (CC BY 4.0)")
            == "Wikimedia Commons (CC BY 4.0)")


def test_descricao_completa_sem_fonte_e_com_creditos_numa_linha():
    dados = {"descricao": "Texto.", "fonte": "Australian Museum",
             "creditos": ["A (CC BY 4.0), via Wikimedia Commons", "A (CC BY 4.0)"],
             "credito_pexels": True}
    p = redes._pergunta_comentario(dados)
    assert redes.descricao_completa(dados) == f"Texto.\n\n{p}\n\n📷 A (CC BY 4.0), Pexels"


def test_descricao_sem_creditos():
    dados = {"descricao": "Só isso.", "titulo": "Um título"}
    assert redes.descricao_completa(dados) == "Só isso.\n\n" + redes._pergunta_comentario(dados)


def test_pergunta_fixa_por_video_e_sem_pergunta_em_corte():
    a = {"descricao": "x", "titulo": "O ouro da Terra"}
    assert redes._pergunta_comentario(a) == redes._pergunta_comentario(dict(a))
    assert redes._pergunta_comentario(a) in redes.PERGUNTAS
    assert redes._pergunta_comentario({"tipo": "corte", "titulo": "x"}) == ""


def test_texto_tiktok_troca_shorts_por_fyp_e_cabe_no_limite():
    t = redes.texto_tiktok({"titulo": "T", "descricao": "x" * 3000, "tags": []})
    assert len(t) <= 2200 and t.startswith("T") and t.endswith("#fyp")
    t = redes.texto_tiktok({"titulo": "T", "descricao": "D", "tags": []})
    assert t.endswith("#fyp") and "#shorts" not in t


def test_legenda_do_telegram_ida_e_volta():
    roteiro = {"titulo": "O animal fofo", "descricao": "Duas frases.\nOutra linha.",
               "fonte": "Australian Museum", "tags": ["animais", "natureza"],
               "checado_google": 2}
    lido = tg.ler_legenda(tg.montar_legenda(roteiro, "2026120312000047"))
    assert lido == {"titulo": "O animal fofo", "descricao": "Duas frases.\nOutra linha.",
                    "tags": ["animais", "natureza"], "fonte": "Australian Museum"}


def test_legenda_de_corte():
    legenda = tg.montar_legenda({"titulo": "Corte", "descricao": "D", "tipo": "corte"}, "1")
    assert tg.ler_legenda(legenda)["tipo"] == "corte"


def test_id_do_pedido():
    assert main._id_do_pedido("✏️ O que precisa melhorar no vídeo #2026120312000047?\nResponda") \
        == "2026120312000047"
    assert main._id_do_pedido("O que precisa melhorar no vídeo #20261130161300?") == "20261130161300"
    assert main._id_do_pedido("sem id aqui") is None
    assert main._id_do_pedido("#abc?") is None


def test_extrair_json_ignora_o_que_vem_depois():
    from roteiro import _extrair_json
    texto = '```json\n{"cortes": [{"inicio": 1, "fim": 30}]}\n```\nOutra opção: {"cortes": []}'
    assert _extrair_json(texto) == {"cortes": [{"inicio": 1, "fim": 30}]}


def test_texto_tiktok_cabe_no_botao_de_copiar():
    dados = {"titulo": "O animal fofo que tem veneno nas patas traseiras",
             "descricao": "Descubra três curiosidades chocantes sobre o ornitorrinco, um dos "
                          "animais mais estranhos da Terra, incluindo o esporão venenoso.",
             "tags": ["animais", "ciencia", "natureza", "ornitorrinco", "australia"]}
    t = redes.texto_tiktok(dados, limite=256)
    assert len(t) <= 256
    assert "ornitorrinco, um dos" in t  # descrição fica, cortando hashtags
    assert t.endswith("#fyp")


def test_resumo_do_gemini_mostra_a_sobrecarga_e_nao_o_modelo_desligado():
    import gemini
    erros = [gemini.GeminiErro("Gemini erro 503: high demand", 503),
             gemini.GeminiErro("Gemini erro 404: no longer available", 404)]
    assert "sobrecarregado" in gemini._resumo_dos_erros(erros, erros[-1])
    erros = [gemini.GeminiErro("Gemini erro 429: quota", 429)]
    assert "cota" in gemini._resumo_dos_erros(erros, erros[-1])


def test_legenda_usa_grafia_do_roteiro_mesmo_com_contagem_diferente():
    import midia
    orig = "Victor Lustig vendeu a torre".split()
    whisper = [("Vitor", 0, .4), ("Lus", .4, .6), ("tigue", .6, .9), ("vendeu", 1, 1.4),
               ("a", 1.4, 1.5), ("torre", 1.5, 2)]
    saida = midia.alinhar_ao_roteiro(orig, whisper)
    assert [w for w, _, _ in saida] == orig
    assert saida[-1][1:] == (1.5, 2)


def test_tema_repetido():
    import roteiro
    feitos = ["A luz é tão rápida que daria sete voltas na Terra num piscar de olhos",
              "E se a atmosfera da Terra dobrasse de espessura?", "E se a Terra dobrasse de tamanho?"]
    assert roteiro.tema_repetido({"titulo": "A luz daria sete voltas na Terra num segundo"}, feitos)
    assert roteiro.tema_repetido({"titulo": "E se a pressao atmosferica da Terra dobrasse?"}, feitos)
    assert roteiro.tema_repetido({"titulo": "O dia em que um golpista vendeu a Torre Eiffel"}, feitos) is None
    assert roteiro.tema_repetido({"titulo": "E se a Lua desaparecesse?"}, feitos) is None


def test_legenda_nao_desloca_quando_contagem_empata_por_acaso():
    import midia
    # roteiro: 'cerca de trezentos e oitenta mil km. Essa geocoroa vai' (9 palavras)
    orig = "cerca de trezentos e oitenta mil km. Essa geocoroa vai".split()
    # Whisper: '380' vira uma palavra e 'geocoroa' vira duas -> também 9 palavras
    whisper = [("cerca", 0, .3), ("de", .3, .4), ("380", .4, 1.4), ("mil", 1.4, 1.7),
               ("km.", 1.7, 2.0), ("Essa", 2.2, 2.4), ("Geo", 2.4, 2.6), ("-coroa", 2.6, 3.0),
               ("vai", 3.1, 3.3)]
    t = {w: s for w, s, _ in midia.alinhar_ao_roteiro(orig, whisper)}
    assert t["mil"] == 1.4 and t["Essa"] == 2.2 and t["vai"] == 3.1
    assert 0.4 <= t["trezentos"] < t["oitenta"] < 1.4


def test_acentua_roteiro_sem_acentos(monkeypatch):
    import roteiro
    r = {"titulo": "A atmosfera vai ate a Lua", "descricao": "d",
         "cenas": [{"narracao": "Voce nao sabia que ela vai alem da Lua"}]}
    monkeypatch.setattr(roteiro, "_perguntar", lambda p, **k: {
        "titulo": "A atmosfera vai até a Lua", "descricao": "d",
        "cenas": [{"narracao": "Você não sabia que ela vai além da Lua"}]})
    saida = roteiro._acentuar_se_precisar(r)
    assert saida["cenas"][0]["narracao"] == "Você não sabia que ela vai além da Lua"
    assert saida["titulo"].endswith("até a Lua")
    # se a "correção" mudar as palavras, mantém o original
    monkeypatch.setattr(roteiro, "_perguntar", lambda p, **k: {
        "titulo": "x", "descricao": "d", "cenas": [{"narracao": "Outra frase"}]})
    r2 = {"titulo": "t", "descricao": "d", "cenas": [{"narracao": "Voce nao sabia"}]}
    assert roteiro._acentuar_se_precisar(r2)["cenas"][0]["narracao"] == "Voce nao sabia"
