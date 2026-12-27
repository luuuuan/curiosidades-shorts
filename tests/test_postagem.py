from pathlib import Path
from unittest import mock

import estado
import main


def test_ajuste_salva_e_le(tmp_path, monkeypatch):
    monkeypatch.setattr(estado, "PASTA", tmp_path)
    monkeypatch.setattr(estado, "AJUSTES", tmp_path / "ajustes.json")
    assert estado.ajuste("postagem", "manual") == "manual"
    estado.salvar_ajuste("postagem", "automatica")
    assert estado.ajuste("postagem", "manual") == "automatica"
    assert main.postagem_automatica() is True


def _tg_falso():
    tg = mock.MagicMock()
    tg.enviar_video.return_value = {"message_id": 7, "video": {"file_id": "F"}}
    tg.montar_legenda.return_value = "legenda"
    return tg


def test_automatica_posta_e_avisa(monkeypatch, tmp_path):
    tg = _tg_falso()
    monkeypatch.setitem(__import__("sys").modules, "telegram_bot", tg)
    monkeypatch.setattr(main.estado, "novo_id", lambda: "1")
    monkeypatch.setattr(main.estado, "salvar_roteiro", lambda *a: None)
    monkeypatch.setattr(main, "postar", lambda v, r, c: "https://youtu.be/x")
    outras = mock.MagicMock()
    monkeypatch.setattr(main, "_outras_redes", outras)
    main.postar_e_avisar({"titulo": "T"}, tmp_path / "short.mp4")
    tg.enviar_video.assert_called_once()
    assert "youtu.be/x" in tg.enviar_texto.call_args[0][0]
    outras.assert_called_once()
    tg.trocar_botoes.assert_not_called()


def test_automatica_com_erro_devolve_botoes(monkeypatch, tmp_path):
    tg = _tg_falso()
    monkeypatch.setitem(__import__("sys").modules, "telegram_bot", tg)
    monkeypatch.setattr(main.estado, "novo_id", lambda: "1")
    monkeypatch.setattr(main.estado, "salvar_roteiro", lambda *a: None)

    def falha(*a):
        raise RuntimeError("quota")
    monkeypatch.setattr(main, "postar", falha)
    main.postar_e_avisar({"titulo": "T"}, tmp_path / "short.mp4")
    tg.trocar_botoes.assert_called_once()
    assert "Não consegui postar sozinho" in tg.enviar_texto.call_args[0][0]
