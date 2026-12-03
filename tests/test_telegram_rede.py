"""Telegram: repetir quando a rede cai, sem repetir erro de verdade."""
import urllib.error

import pytest

import telegram_bot as tg


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    esperas = []
    monkeypatch.setattr(tg.time, "sleep", esperas.append)
    return esperas


def _falha_n_vezes(n, erro):
    estado = {"chamadas": 0}

    def func():
        estado["chamadas"] += 1
        if estado["chamadas"] <= n:
            raise erro
        return "ok"
    return func, estado


def test_repete_quando_a_conexao_cai(sem_espera):
    func, estado = _falha_n_vezes(2, urllib.error.URLError(ConnectionResetError(104, "reset")))
    assert tg._com_rede(func, "teste") == "ok"
    assert estado["chamadas"] == 3 and sem_espera == [2, 5]


def test_desiste_depois_de_4_tentativas():
    func, estado = _falha_n_vezes(10, ConnectionResetError(104, "reset"))
    with pytest.raises(ConnectionResetError):
        tg._com_rede(func, "teste")
    assert estado["chamadas"] == 4


def test_nao_repete_erro_de_verdade():
    func, estado = _falha_n_vezes(1, RuntimeError("Telegram sendMessage: chat not found"))
    with pytest.raises(RuntimeError):
        tg._com_rede(func, "teste")
    assert estado["chamadas"] == 1


def test_429_espera_o_tempo_que_o_telegram_pede(sem_espera):
    resposta_429 = {"ok": False, "error_code": 429, "description": "Too Many Requests",
                    "parameters": {"retry_after": 7}}
    respostas = iter([resposta_429, {"ok": True, "result": {"message_id": 1}}])
    assert tg._com_rede(lambda: tg._verificar("sendMessage", next(respostas)), "t") == {"message_id": 1}
    assert sem_espera == [7]


def test_erro_400_nao_e_repetido():
    with pytest.raises(RuntimeError, match="chat not found"):
        tg._verificar("sendMessage", {"ok": False, "error_code": 400,
                                      "description": "Bad Request: chat not found"})


def test_avisar_nunca_derruba_o_trabalho(monkeypatch):
    def quebra(*a, **k):
        raise urllib.error.URLError("Connection reset by peer")

    monkeypatch.setattr(tg, "enviar_texto", quebra)
    tg.avisar("🎬 Gerando um vídeo novo")  # não levanta erro


def test_arquivo_tem_mais_tentativas(sem_espera):
    func, estado = _falha_n_vezes(5, ConnectionResetError(104, "reset"))
    assert tg._com_rede(func, "sendVideo", tg.ESPERAS_ARQUIVO) == "ok"
    assert estado["chamadas"] == 6
