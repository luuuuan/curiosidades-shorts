"""Refaz e troca a capa dos vídeos da fila que já estão no canal. Não posta nada.

    python -m mar.capas

Também mostra se o canal está verificado: sem isso o YouTube recusa capa própria.
"""
import json
import sys
import tempfile
from pathlib import Path

import telegram_bot as tg
from mar import base, editor, publicador


def verificado(yt) -> str:
    """longUploadsStatus só vira "allowed" depois que o canal confirma o telefone."""
    canal = yt.channels().list(part="snippet,status", mine=True).execute()["items"][0]
    situacao = canal["status"].get("longUploadsStatus", "desconhecido")
    print(f"[capas] canal: {canal['snippet']['title']} | longUploadsStatus: {situacao}")
    return situacao


def main() -> int:
    yt = base.youtube()
    verificado(yt)
    fila = {d["id"]: d for d in json.loads(base.FILA.read_text(encoding="utf-8"))}
    acervo = {v["id"]: v for v in json.loads(base.CATALOGO.read_text(encoding="utf-8"))}
    saida, falhas = Path("saida"), 0
    saida.mkdir(exist_ok=True)
    for h in base.historico():
        d = fila.get(h["acervo_id"])
        if not (h.get("fila") and d):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            original = editor.baixar(acervo[d["id"]]["mp4"], Path(tmp) / "original.mp4")
            capa = editor.fazer_capa(original, d["capa"], d["roteiro"]["tela"], Path(tmp))
            copia = saida / f"{d['id']}.jpg"
            copia.write_bytes(capa.read_bytes())
        ok = publicador.por_capa(h["video_id"], copia)
        falhas += not ok
        print(f"[capas] {h['titulo']}: {'trocada' if ok else 'recusada'}")
        tg.enviar_foto(copia, f"🖼️ {h['titulo']}\n" + ("Capa trocada no YouTube." if ok else
                       "O YouTube recusou. Confira o canal em youtube.com/verify"))
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
