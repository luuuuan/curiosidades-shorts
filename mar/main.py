"""Roda os três agentes em sequência: pesquisador → editor → publicador.

    python -m mar.main                 faz 1 vídeo e publica
    python -m mar.main --sem-postar    faz 1 vídeo e deixa em saida/
    python -m mar.main --decisoes x.json   usa decisões prontas no lugar do Gemini (ensaio)
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import config
import telegram_bot as tg
from mar import base, editor, pesquisador, publicador

TENTATIVAS = 4  # vídeos diferentes do acervo antes de desistir


def produzir(pasta: Path, decisoes: dict | None = None, yt=None) -> tuple[dict, dict, Path, Path]:
    if decisoes:
        video = next(v for v in json.loads(base.CATALOGO.read_text(encoding="utf-8")) if v["id"] == decisoes["id"])
        roteiro = decisoes["roteiro"]
        if erros := pesquisador.problemas_do_roteiro(roteiro, {**video, "na_tela": decisoes.get("na_tela", "")}):
            raise base.Reprovado(str(erros))
        return video, roteiro, *editor.editar(video, roteiro, pasta, decisoes)
    alta, nossos = [], []
    if yt:
        try:
            alta, nossos = pesquisador.em_alta(yt), pesquisador.desempenho(yt)
        except Exception as e:  # noqa: BLE001  (sem a lista de tendências ainda dá pra escolher)
            print(f"[pesquisador] sem dados do YouTube: {base.config.ocultar(e)[:200]}")
    evitar: set[str] = set()
    for n in range(1, TENTATIVAS + 1):
        try:
            video = pesquisador.escolher(alta, nossos, evitar)
            evitar.add(video["id"])
            roteiro = pesquisador.escrever(video)
            sub = pasta / str(n)
            sub.mkdir(parents=True)
            return video, roteiro, *editor.editar(video, roteiro, sub)
        except base.Reprovado as e:
            print(f"[main] tentativa {n} descartada: {e}")
    raise base.Reprovado(f"{TENTATIVAS} vídeos do acervo foram descartados; nada foi postado")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--sem-postar", action="store_true")
    p.add_argument("--decisoes", type=Path)
    a = p.parse_args()
    postar = not (a.sem_postar or a.decisoes)
    if postar and not (base.REFRESH_TOKEN and config.APROVACAO):
        print("Falta YT3_REFRESH_TOKEN ou o Telegram. Use --sem-postar para testar.")
        return 1
    if postar and os.getenv("GITHUB_EVENT_NAME") == "schedule" and base.ja_saiu_hoje():
        print("[main] hoje não é dia de vídeo ou ele já saiu; o agendamento não faz outro")
        return 0
    try:
        if postar:
            base.conferir_login()
        with tempfile.TemporaryDirectory() as tmp:
            espera = [] if a.decisoes else base.fila()
            decisoes = json.loads(a.decisoes.read_text(encoding="utf-8")) if a.decisoes else (espera or [None])[0]
            # sem fila, o roteiro é do Gemini e ninguém conferiu: sobe privado
            privado = base.PRIVADO or not decisoes
            print(f"[main] {len(espera)} na fila" if espera else "[main] fila vazia: o Gemini escreve e o vídeo sobe privado")
            yt = base.youtube() if base.REFRESH_TOKEN and not decisoes else None
            video, roteiro, arquivo, capa = produzir(Path(tmp), decisoes, yt)
            t = publicador.textos(video, roteiro)
            # guarda sempre: se a postagem falhar, o vídeo não se perde
            saida = Path("saida")
            saida.mkdir(exist_ok=True)
            (saida / f"{video['id']}.mp4").write_bytes(arquivo.read_bytes())
            (saida / f"{video['id']}.jpg").write_bytes(capa.read_bytes())
            (saida / f"{video['id']}.json").write_text(json.dumps(
                {**t, "roteiro": roteiro}, ensure_ascii=False, indent=1), encoding="utf-8")
            if not postar:
                print(f"Salvo em saida/{video['id']}.mp4")
                return 0
            quando = publicador.proximo_horario()
            vid = publicador.no_youtube(arquivo, t, roteiro["tags"], quando, privado)
            # registra antes do Telegram: se o aviso falhar, o vídeo não é postado de novo
            base.registrar({"acervo_id": video["id"], "video_id": vid, "titulo": t["titulo"],
                            "fila": bool(espera),
                            "feito_em": f"{datetime.now(base.BRASILIA):%Y-%m-%d %H:%M}"})
            com_capa = publicador.por_capa(vid, capa)
            publicador.pedir_tiktok(arquivo, capa, t, vid, quando, com_capa, privado)
            if len(espera) <= 4:
                tg.avisar(f"📋 {base.NOME}: " + (f"restam {len(espera) - 1} vídeos na fila. Peça mais ao Claude."
                          if len(espera) > 1 else "a fila acabou. Os próximos sobem privados até ter mais."))
            print(f"[publicador] https://youtu.be/{vid}")
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"FALHOU: {config.ocultar(e)}")
        if postar:
            tg.avisar(f"⚠️ {base.NOME}: não deu pra terminar o vídeo de hoje.\n{config.ocultar(e)[:500]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
