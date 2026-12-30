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
    monkeypatch.setattr(main, "postar", lambda *a, **k: "https://youtu.be/x")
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

    def falha(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(main, "postar", falha)
    main.postar_e_avisar({"titulo": "T"}, tmp_path / "short.mp4")
    tg.trocar_botoes.assert_called_once()
    assert "Não consegui postar sozinho" in tg.enviar_texto.call_args[0][0]


def _estado_temp(tmp_path, monkeypatch):
    monkeypatch.setattr(estado, "PASTA", tmp_path)
    monkeypatch.setattr(estado, "AJUSTES", tmp_path / "ajustes.json")
    monkeypatch.setattr(estado, "AGENDADOS", tmp_path / "agendados.json")


def test_ler_horarios():
    import agenda
    assert agenda.ler_horarios("9 13h 17:30, 25 abc") == ["09:00", "13:00", "17:30"]


def test_proximo_horario_pula_ocupado_e_passado(tmp_path, monkeypatch):
    from datetime import datetime
    import agenda
    _estado_temp(tmp_path, monkeypatch)
    assert agenda.proximo_horario() is None  # desligado
    estado.salvar_ajuste("horarios", ["09:00", "17:00"])
    agora = datetime(2026, 12, 27, 16, 50, tzinfo=agenda.FUSO)
    # 17:00 está a 10 min (menos que a antecedência): vai pro dia seguinte 09:00
    q = agenda.proximo_horario(agora)
    assert (q.day, q.hour) == (28, 9)
    estado.salvar_agendados([{"vid": "a", "quando": q.isoformat()}])
    q2 = agenda.proximo_horario(agora)
    assert (q2.day, q2.hour) == (28, 17)


def test_programado_entra_na_fila_e_nao_posta_facebook_agora(tmp_path, monkeypatch):
    from datetime import datetime
    import agenda
    _estado_temp(tmp_path, monkeypatch)
    estado.salvar_ajuste("horarios", ["09:00"])
    tg = _tg_falso()
    monkeypatch.setitem(__import__("sys").modules, "telegram_bot", tg)
    import redes
    monkeypatch.setattr(redes, "facebook_ok", lambda: True)
    monkeypatch.setattr(redes, "link_publico", lambda v, n: "https://x/v.mp4")
    pedido = {}
    monkeypatch.setattr(main, "postar", lambda v, d, c, publicar_em=None: pedido.update(q=publicar_em) or "L")
    outras = mock.MagicMock()
    monkeypatch.setattr(main, "_outras_redes", outras)
    main._publicar(tmp_path / "v.mp4", {"titulo": "T"}, "vid1", 7, "F")
    assert pedido["q"] is not None
    outras.assert_not_called()
    fila = estado.agendados()
    assert fila[0]["vid"] == "vid1" and fila[0]["url_facebook"] == "https://x/v.mp4"
    # no horário: publica no Facebook com o link guardado e tira da fila
    monkeypatch.setattr(estado, "carregar_roteiro", lambda vid: {"titulo": "T", "descricao": "d", "tags": []})
    fb = mock.MagicMock()
    monkeypatch.setattr(redes, "postar_facebook", fb)
    monkeypatch.setattr(agenda, "agora", lambda: datetime(2030, 1, 1, tzinfo=agenda.FUSO))
    main.cmd_agendados()
    fb.assert_called_once()
    assert fb.call_args.kwargs["url"] == "https://x/v.mp4"
    assert estado.agendados() == []


def test_intervalo_de_dias(tmp_path, monkeypatch):
    from datetime import date, datetime
    import agenda
    _estado_temp(tmp_path, monkeypatch)
    estado.salvar_ajuste("horarios", ["17:00"])
    agenda.definir_intervalo(3, hoje=date(2026, 12, 29))
    agora = datetime(2026, 12, 29, 18, 0, tzinfo=agenda.FUSO)  # 17h de hoje já passou
    q = agenda.proximo_horario(agora)
    assert (q.month, q.day, q.hour) == (1, 1, 17)  # 29/12 + 3 dias
    estado.salvar_agendados([{"vid": "a", "quando": q.isoformat()}])
    q2 = agenda.proximo_horario(agora)
    assert (q2.month, q2.day) == (1, 4)
    assert agenda.descrever_intervalo() == "a cada 3 dias"
