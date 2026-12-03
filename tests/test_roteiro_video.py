import copy

import pytest

import roteiro
from video import tempos_das_cenas


def _roteiro_ok() -> dict:
    gancho = {"narracao": "Existe um animal que nunca morre de velhice."}  # 8 palavras
    cena = {"narracao": " ".join(["palavra"] * 14)}
    return {"tema": "t", "titulo": "t", "descricao": "d", "fonte": "Australian Museum",
            "tags": ["a"], "cenas": [gancho] + [copy.deepcopy(cena) for _ in range(10)]}  # 148


def test_validar_aceita_roteiro_bom():
    roteiro._validar(_roteiro_ok())


@pytest.mark.parametrize("estraga, erro", [
    (lambda r: r.pop("fonte"), "sem o campo fonte"),
    (lambda r: r.update(fonte="  "), "sem fonte"),
    (lambda r: r.update(cenas=r["cenas"][:5]), "cenas"),
    (lambda r: r["cenas"].pop(), "palavras"),
    (lambda r: r["cenas"][0].update(narracao="Você sabia que o polvo tem três corações?"),
     "voc. sabia"),
    (lambda r: r["cenas"][0].update(narracao=" ".join(["muito"] * 17)), "Gancho com 17"),
])
def test_validar_rejeita(estraga, erro):
    r = _roteiro_ok()
    estraga(r)
    with pytest.raises(ValueError, match=erro):
        roteiro._validar(r)


def test_tempos_das_cenas_troca_na_primeira_palavra_da_cena():
    cenas = [{"narracao": "um dois"}, {"narracao": "tres quatro cinco"}, {"narracao": "seis"}]
    palavras = [(w, i * 1.0, i * 1.0 + 0.9) for i, w in enumerate(
        ["um", "dois", "tres", "quatro", "cinco", "seis"])]
    duracoes = tempos_das_cenas(cenas, palavras, 6.0)
    assert duracoes == pytest.approx([2.0, 3.0, 1.4])  # a última vai até o fim + 0,4 s


def test_tempos_das_cenas_minimo_e_sem_transcricao():
    cenas = [{"narracao": "a"}, {"narracao": "b"}]
    assert all(d >= 0.8 for d in tempos_das_cenas(cenas, [("a", 0, 0.1), ("b", 0.1, 0.2)], 0.2))
    assert tempos_das_cenas(cenas, [], 4.0) == pytest.approx([2.0, 2.4])
