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
    r = roteiro(frases=["Esse peixe parece cego."] + ["palavra " * 6] * 11, fontes=["It lacks visible eyes"] + ["sem fato"] * 11)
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


def test_gemini_fora_do_ar_espera_e_continua(monkeypatch):
    import gemini
    esperas, respostas = [], [gemini.GeminiErro("503"), gemini.GeminiErro("503"), {"ok": 1}]

    def olhar(*a):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(base, "_olhar", olhar)
    monkeypatch.setattr(base.time, "sleep", esperas.append)
    assert base.perguntar_com_imagens("x", []) == {"ok": 1}
    assert esperas == [60, 180]


CORTES = [{"inicio": 10.0 * i, "x": .5, "y": .5, "zoom": 1.2} for i in range(1, 6)]


def test_cena_ruim_vira_uma_aprovada():
    r = editor.completar(CORTES, [3, 4, 5, 6, 4], {2, 5})
    assert r[0]["inicio"] == 10 and {r[1]["inicio"], r[4]["inicio"]} <= {10, 30, 40}
    assert all(d / c.get("lento", 1) <= {10: 3, 30: 5, 40: 6}[c["inicio"]] + .01 for c, d in zip(r, [3, 4, 5, 6, 4]))


@pytest.mark.parametrize("ruins", [{1}, {2, 3, 4}])
def test_poucas_cenas_boas_pede_outra_escolha(ruins):
    assert editor.completar(CORTES, [3, 4, 5, 6, 4], ruins) is None


def test_gancho_generico_reprova():
    r = roteiro(fontes=["sem fato"] * 7)
    assert "genérica" in str(pesquisador.problemas_do_roteiro(r, VIDEO))


@pytest.mark.parametrize("texto, esperado", [
    ("at depths between 409-566 meters (1,340 feet)", None),
    ("at a depth of 4,934 meters (16,188 feet)", 4934),
    ("between 1,200 and 1,500 meters", None)])
def test_profundidade_so_quando_e_exata(texto, esperado):
    n = 4934 if esperado else 409
    assert pesquisador.profundidade_exata({"profundidade_m": n}, {"descricao": texto}) == esperado


def test_capa_reprovada_usa_cena_aprovada(monkeypatch, tmp_path):
    respostas = [{"tem_animal": True, "cortes": [{"inicio": 20}, {"inicio": 30}], "capa": {"inicio": 5}},
                 {"ruins": [{"cena": 3, "motivo": "bicho fora do quadro"}]}]
    monkeypatch.setattr(editor, "perguntar_com_imagens", lambda *a: respostas.pop(0))
    monkeypatch.setattr(editor, "folhas", lambda *a: [])
    monkeypatch.setattr(editor, "folha_das_cenas", lambda *a: None)
    monkeypatch.setattr(editor, "duracao", lambda v: 60.0)
    r = editor.escolher_cortes(tmp_path, "verme", ["a", "b"], [3.0, 4.0], tmp_path)
    assert r["capa"]["inicio"] == 21.5


def _fila():
    import json
    return json.loads(base.FILA.read_text(encoding="utf-8"))


@pytest.mark.parametrize("d", _fila(), ids=lambda d: d["id"][-24:])
def test_fila_passa_nas_travas(d):
    import json
    video = next(v for v in json.loads(base.CATALOGO.read_text(encoding="utf-8")) if v["id"] == d["id"])
    r = d["roteiro"]
    assert pesquisador.problemas_do_roteiro(r, {**video, "na_tela": d.get("na_tela", "")}) == []
    assert len(d["cortes"]) == len(r["frases"])
    t = publicador.textos(video, r)
    assert len(t["titulo"]) <= 100 and not t["tiktok"].endswith("…")


def test_fila_pula_o_que_ja_saiu(monkeypatch):
    itens = _fila()
    # um vídeo de teste do Gemini com o mesmo bicho não tira o da fila; o que saiu pela fila, sim
    monkeypatch.setattr(base, "historico", lambda: [{"acervo_id": itens[0]["id"], "fila": True},
                                                    {"acervo_id": itens[1]["id"]}])
    assert [d["id"] for d in base.fila()] == [d["id"] for d in itens[1:]]


@pytest.mark.parametrize("evento, dia, roda", [("schedule", None, False), ("schedule", "2020-01-01", True),
                                               ("workflow_dispatch", None, True)])
def test_agendamento_nao_repete_o_dia(monkeypatch, evento, dia, roda):
    relogio(monkeypatch, 2026, 12, 28, 15)
    from mar import main as m
    dia = dia or "2026-12-28"
    chamou = []

    def login():
        chamou.append(1)
        raise RuntimeError("parou aqui")
    monkeypatch.setattr(base, "historico", lambda: [{"acervo_id": "x", "fila": True, "feito_em": f"{dia} 10:00"}])
    monkeypatch.setattr(base, "REFRESH_TOKEN", "t")
    monkeypatch.setattr(m.config, "APROVACAO", True)
    monkeypatch.setattr(m.tg, "avisar", lambda t: None)
    monkeypatch.setattr(base, "conferir_login", login)
    monkeypatch.setenv("GITHUB_EVENT_NAME", evento)
    monkeypatch.setattr("sys.argv", ["mar.main"])
    m.main()
    assert bool(chamou) is roda


def test_reserva_nao_repete_nem_com_a_fila_vazia(monkeypatch):
    relogio(monkeypatch, 2026, 12, 28, 15)
    # vídeo escrito pelo Gemini (fila=False) também conta como o vídeo do dia
    monkeypatch.setattr(base, "historico", lambda: [{"acervo_id": "x", "fila": False,
                                                     "feito_em": "2026-12-28 10:00"}])
    assert base.ja_saiu_hoje()


def test_capa_usa_o_enquadramento_da_fila():
    # zoom acima do limite do Gemini é escolha conferida à mão e não pode ser cortado
    olho = next(d for d in _fila() if d["id"] == "cusk-eel-3")["capa"]
    assert olho["zoom"] > 1.8 and editor.ICONE.exists()


def test_numeros_so_abrem_com_a_chave(tmp_path):
    import base64
    import subprocess
    from mar import numeros
    k, c, m = tmp_path / "k.pem", tmp_path / "c.der", tmp_path / "m.der"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", k, "-subj", "/CN=t",
                    "-outform", "DER", "-out", c], check=True, capture_output=True)
    m.write_bytes(base64.b64decode(numeros.criptografar("segredo é este", base64.b64encode(c.read_bytes()).decode())))
    r = subprocess.run(["openssl", "cms", "-decrypt", "-binary", "-inform", "DER", "-in", m, "-inkey", k],
                       check=True, capture_output=True)
    assert r.stdout.decode() == "segredo é este"


def relogio(monkeypatch, *utc):
    from datetime import timezone
    fixo = datetime(*utc, tzinfo=timezone.utc)

    class Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixo.astimezone(tz)
    monkeypatch.setattr(base, "datetime", Relogio)


@pytest.mark.parametrize("utc, feito, para", [
    ((2026, 12, 29, 0, 11), "2026-12-28 17:19", True),   # 21h11 de segunda: já saiu às 17h19 (caso real)
    ((2026, 12, 29, 4, 0), "2026-12-27 10:00", True),    # 1h de terça: não é dia de vídeo
    ((2026, 12, 30, 9, 43), "2026-12-28 17:19", False)])  # quarta cedo: faz o vídeo
def test_dia_e_contado_no_horario_de_brasilia(monkeypatch, utc, feito, para):
    relogio(monkeypatch, *utc)
    monkeypatch.setattr(base, "historico", lambda: [{"acervo_id": "x", "fila": True, "feito_em": feito}])
    assert base.ja_saiu_hoje() is para
