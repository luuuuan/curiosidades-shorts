"""Travas do canal de fundo do mar: o que não pode ir pro ar sozinho."""
from datetime import datetime

import pytest

from mar import base, editor, pesquisador, publicador
from mar.catalogo import liberado

VIDEO = {"id": "x", "titulo": "Cusk Eel", "pagina": "https://exemplo", "credito": "NOAA Ocean Exploration",
         "descricao": "It lacks visible eyes. Seen at a depth of 4,934 meters (16,188 feet)."}


def roteiro(**muda):
    r = {"titulo": "Cadê a cara desse peixe?", "frases": ["Esse peixe parece cego."] + ["palavra " * 12] * 6,
         "fontes": ["It lacks visible eyes"] + ["sem fato"] * 6, "descricao": "Vive a 4.934 metros.",
         "legenda_tiktok": "Que nome você daria?", "profundidade_m": 4934}
    return {**r, **muda}


def test_roteiro_bom_passa():
    assert pesquisador.problemas_do_roteiro(roteiro(), VIDEO) == []


def test_numero_inventado_reprova():
    assert "5200" in str(pesquisador.problemas_do_roteiro(roteiro(descricao="Vive a 5.200 metros."), VIDEO))


def test_fonte_inventada_reprova():
    r = roteiro(fontes=["It glows in the dark"] + ["sem fato"] * 6)
    assert "não existe" in str(pesquisador.problemas_do_roteiro(r, VIDEO))


@pytest.mark.parametrize("credito", ["Video courtesy of Lia Kim.", "NOAA and Schmidt Ocean Institute", "",
                                     "Silvergate Media, Inc. and NOAA", "Oregon State University, NOAA OER"])
def test_credito_de_terceiro_fica_fora(credito):
    assert not liberado({"credito": credito, "descricao": "a" * 200})


def test_credito_da_noaa_entra():
    assert liberado({"credito": "Video courtesy of the NOAA Office of Ocean Exploration", "descricao": "a" * 200})


def test_corte_fora_do_video_reprova():
    with pytest.raises(base.Reprovado):
        editor.conferir_cortes([{"inicio": 58}], [4.0], 60)


def test_horario_pula_pro_dia_seguinte():
    q = publicador.proximo_horario(datetime(2026, 12, 22, 17, 50, tzinfo=publicador.BRASILIA))
    assert (q.day, q.hour) == (23, 18)


def test_video_reprovado_tenta_outro_e_desiste(monkeypatch, tmp_path):
    vistos = []
    monkeypatch.setattr(pesquisador, "escolher", lambda a, n, e: {**VIDEO, "id": str(len(e))})
    def falha(v):
        vistos.append(v["id"])
        raise base.Reprovado("ruim")
    monkeypatch.setattr(pesquisador, "escrever", falha)
    from mar.main import produzir
    with pytest.raises(base.Reprovado):
        produzir(tmp_path)
    assert vistos == ["0", "1", "2", "3"]


def test_legenda_do_tiktok_cabe_no_botao():
    assert len(publicador.textos(VIDEO, roteiro(legenda_tiktok="a" * 400))["tiktok"]) <= 256


def test_token_de_outro_app_explica_o_que_fazer(monkeypatch):
    from google.auth.exceptions import RefreshError

    def falha():
        raise RefreshError("unauthorized_client: Unauthorized")
    monkeypatch.setattr(base, "youtube", falha)
    with pytest.raises(RuntimeError, match="YT3_CLIENT_ID"):
        base.conferir_login()


def test_frases_picadas_reprovam():
    r = roteiro(frases=["Esse peixe parece cego."] + ["palavra " * 6] * 11, fontes=["sem fato"] * 12)
    assert "soltas" in str(pesquisador.problemas_do_roteiro(r, VIDEO))


def test_legenda_usa_o_texto_do_roteiro():
    ouvido = [("A", 0, .2), ("equipe", .2, .6), ("interra", .6, 1.2), ("achou", 1.2, 1.6)]
    r = editor.com_a_grafia_do_roteiro("A equipe em terra achou.", ouvido)
    assert [p[0] for p in r] == ["A", "equipe", "em", "terra", "achou."]
    assert r[2][1] == .6 and r[3][2] == pytest.approx(1.2)


def test_cena_reprovada_e_refeita(monkeypatch, tmp_path):
    respostas = [{"tem_animal": True, "cortes": [{"inicio": 2}]}, {"ruins": [{"cena": 1, "motivo": "título"}]},
                 {"tem_animal": True, "cortes": [{"inicio": 30}]}, {"ruins": []}]
    monkeypatch.setattr(editor, "perguntar_com_imagens", lambda *a: respostas.pop(0))
    monkeypatch.setattr(editor, "folhas", lambda *a: [])
    monkeypatch.setattr(editor, "folha_das_cenas", lambda *a: None)
    monkeypatch.setattr(editor, "duracao", lambda v: 60.0)
    r = editor.escolher_cortes(tmp_path, "verme", ["frase"], [3.0], tmp_path)
    assert r["cortes"][0]["inicio"] == 30


def test_pausa_longa_encurta_e_legenda_acompanha(monkeypatch, tmp_path):
    voz = tmp_path / "voz.mp3"
    voz.write_bytes(b"x")
    monkeypatch.setattr(editor, "duracao", lambda v: 4.0)
    monkeypatch.setattr(editor, "_rodar", lambda c: None)
    r = editor.encurtar_pausas(voz, [("a", 0, 1.0), ("b", 1.1, 2.0), ("c", 3.0, 3.5)])
    assert r[1] == ("b", 1.1, 2.0)
    assert r[2][1] == pytest.approx(2.26)
