"""Travas do canal de fundo do mar: o que não pode ir pro ar sozinho."""
from datetime import datetime

import pytest

from mar import base, editor, pesquisador, publicador
from mar.catalogo import liberado

VIDEO = {"id": "x", "titulo": "Cusk Eel", "pagina": "https://exemplo", "credito": "NOAA Ocean Exploration",
         "descricao": "It lacks visible eyes. Seen at a depth of 4,934 meters (16,188 feet)."}


def roteiro(**muda):
    r = {"titulo": "Cadê a cara desse peixe?", "frases": ["Esse peixe parece cego."] + ["palavra " * 12] * 7,
         "fontes": ["It lacks visible eyes"] + ["sem fato"] * 7, "descricao": "Vive a 4.934 metros.",
         "legenda_tiktok": "Que nome você daria?", "profundidade_m": 4934}
    return {**r, **muda}


def test_roteiro_bom_passa():
    assert pesquisador.problemas_do_roteiro(roteiro(), VIDEO) == []


def test_numero_inventado_reprova():
    assert "5200" in str(pesquisador.problemas_do_roteiro(roteiro(descricao="Vive a 5.200 metros."), VIDEO))


def test_fonte_inventada_reprova():
    r = roteiro(fontes=["It glows in the dark"] + ["sem fato"] * 7)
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
