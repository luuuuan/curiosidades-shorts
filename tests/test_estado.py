from datetime import datetime

import pytest

import estado


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    """estado/ temporário: os testes não mexem nos roteiros de verdade."""
    monkeypatch.setattr(estado, "PASTA", tmp_path)
    monkeypatch.setattr(estado, "ROTEIROS", tmp_path / "roteiros")
    monkeypatch.setattr(estado, "PENDENTES", tmp_path / "pendentes")
    monkeypatch.setattr(estado, "DIRETRIZES", tmp_path / "diretrizes.md")
    return tmp_path


def test_novo_id_so_numeros_com_data(pasta):
    vid = estado.novo_id()
    assert vid.isdigit() and len(vid) == 16
    assert estado.data_do_id(vid).date() == datetime.now().date()


def test_novo_id_nao_repete(pasta):
    ids = {estado.novo_id() for _ in range(30)}
    for vid in ids:
        estado.salvar_roteiro(vid, {"titulo": vid})
    assert estado.novo_id() not in ids


def test_data_do_id_aceita_ids_antigos_e_rejeita_lixo():
    assert estado.data_do_id("20261130161300") == datetime(2026, 11, 30, 16, 13, 0)
    assert estado.data_do_id("abc") is None


def test_roteiro_ida_e_volta(pasta):
    estado.salvar_roteiro("1", {"titulo": "Ornitorrinco é venenoso", "tags": ["animais"]})
    assert estado.carregar_roteiro("1")["titulo"] == "Ornitorrinco é venenoso"
    assert estado.carregar_roteiro("2") is None
    assert estado.titulos_gerados() == ["Ornitorrinco é venenoso"]


def test_pendente_so_roda_uma_vez(pasta):
    pid = estado.salvar_pendente({"acao": "gerar"})
    assert estado.pegar_pendente(pid) == {"acao": "gerar"}
    assert estado.pegar_pendente(pid) is None


def test_limpar_pendentes_apaga_so_os_antigos(pasta):
    (pasta / "pendentes").mkdir()
    (pasta / "pendentes" / "20261125100000.json").write_text("{}")
    (pasta / "pendentes" / "2026120210000012.json").write_text("{}")
    apagadas = estado.limpar_pendentes(dias=3, agora=datetime(2026, 12, 3, 12, 0))
    assert apagadas == 1
    assert [a.name for a in (pasta / "pendentes").iterdir()] == ["2026120210000012.json"]


def test_diretrizes(pasta):
    assert estado.diretrizes() == ""
    estado.adicionar_regra("Voz mais calma ")
    assert estado.diretrizes() == "- Voz mais calma"
