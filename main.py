"""Curiosidades Shorts.

    py main.py gerar    -> gera um vídeo e manda pro Telegram (ou posta direto, sem Telegram)
    py main.py revisar  -> lê suas respostas no Telegram: aprova/posta ou refaz com o seu pedido
    py main.py cortes [link ou arquivo.mp4] ["crédito"]
                        -> faz cortes de um vídeo longo e manda pro Telegram

Com DRY_RUN=true, "gerar" só salva o vídeo na pasta saida/.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import config
import estado
import midia
from midia import gerar_narracao
from roteiro import extrair_regra, gerar_roteiro
from video import duracao, gerar_legenda, montar_video, tempos_das_cenas

# A fala começa 1,5 s depois do início (o título roxo e a música entram antes, pra quem
# chega no vídeo ver do que se trata) e o final é seco, pra emendar no começo.
PAUSA_INICIO, PAUSA_FIM = 1.5, 0.4  # respiro antes da 1ª fala e depois da última (s)
FILA_MAXIMA = 8  # com a programação ligada, não gera mais sozinho se já tiver isso na fila
DURACAO_MINIMA = 61.0  # o TikTok só paga vídeo com mais de 1 minuto
VELOCIDADE_MINIMA = 0.92  # o quanto dá pra desacelerar a voz sem soar estranho
PAUSA_FIM_MAXIMA = 1.2  # nunca mais que isso de silêncio no final


# ------------------------------------------------------------------ produção
def produzir(pasta: Path, titulos: list[str], anterior: dict | None = None,
             feedback: str | None = None) -> tuple[dict, Path]:
    roteiro = gerar_roteiro(titulos, estado.diretrizes(), anterior, feedback)
    cenas = roteiro["cenas"]

    print(f"[main] gerando {len(cenas)} cenas (clipes e imagens)...")
    midia.usou_pexels = False
    midia.usou_ia = False
    midia.creditos.clear()
    with ThreadPoolExecutor(max_workers=3) as ex:
        imagens = list(ex.map(
            lambda par: midia.visual_da_cena(par[1], pasta, par[0]), enumerate(cenas)
        ))
    if midia.usou_pexels:
        roteiro["credito_pexels"] = True
    roteiro["imagens_ia"] = midia.usou_ia
    if midia.creditos:
        roteiro["creditos"] = list(dict.fromkeys(midia.creditos))

    print("[main] gerando narração...")
    texto = " ".join(c["narracao"].strip() for c in cenas)
    audio = pasta / "narracao.mp3"
    palavras = gerar_narracao(texto, audio, roteiro.get("estilo_voz"))
    # respiro: um pouco de silêncio antes da 1ª fala e depois da última.
    # Se a fala ficou curta pra passar de 1 minuto, desacelera a voz de leve (até 8%, quase
    # imperceptível) em vez de deixar a última imagem parada em silêncio no final.
    com_pausa = pasta / "narracao_pausa.mp3"
    fala = duracao(audio)
    falta = DURACAO_MINIMA - PAUSA_INICIO - PAUSA_FIM - fala
    fator = max(VELOCIDADE_MINIMA, fala / (fala + falta)) if falta > 0 else 1.0
    pausa_fim = PAUSA_FIM
    if fator < 1.0:
        pausa_fim = min(PAUSA_FIM + max(0.0, DURACAO_MINIMA - PAUSA_INICIO - PAUSA_FIM
                                        - fala / fator), PAUSA_FIM_MAXIMA)
        print(f"[main] narração curta ({fala:.1f}s): voz a {fator:.0%} da velocidade")
    filtros = (f"atempo={fator:.3f}," if fator < 1.0 else "") + \
        f"adelay={int(PAUSA_INICIO * 1000)}:all=1,apad=pad_dur={pausa_fim:.2f},asetpts=N/SR/TB"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(audio), "-af", filtros, str(com_pausa)],
        check=True,
    )
    audio = com_pausa
    palavras = [(w, a / fator + PAUSA_INICIO, b / fator + PAUSA_INICIO) for w, a, b in palavras]
    total = duracao(audio)
    print(f"[main] narração com {total:.1f}s")

    duracoes = tempos_das_cenas(cenas, palavras, total)
    # título na tela desde o 1º quadro: o primeiro frame já diz do que é o vídeo
    legenda = gerar_legenda(palavras, pasta / "legenda.ass", titulo=roteiro["titulo"],
                            titulo_inicio=0.0)

    capa = None
    try:
        from capa import escolher_origem, gerar_capa
        capa = gerar_capa(escolher_origem(imagens), roteiro["titulo"], pasta / "capa.jpg")
    except Exception as e:  # noqa: BLE001  (sem capa o vídeo sai do mesmo jeito)
        print(f"[main] não consegui gerar a capa: {e}")

    print("[main] montando vídeo...")
    # a capa NÃO entra no vídeo: vai separada pro Telegram e vira a miniatura no YouTube
    video = montar_video(imagens, duracoes, audio, legenda, pasta / "short.mp4", pasta)
    return roteiro, video


def titulos_existentes(yt=None) -> list[str]:
    titulos = estado.titulos_gerados()
    if yt:
        from youtube_upload import titulos_recentes
        titulos += [t for t in titulos_recentes(yt) if t not in titulos]
    return titulos


def youtube(canal: int = 1):
    if canal == 2:
        if not config.YOUTUBE2_OK:
            raise RuntimeError("Falta o secret YT2_REFRESH_TOKEN do segundo canal")
    elif not config.YOUTUBE_OK:
        raise RuntimeError("Faltam YT_CLIENT_ID, YT_CLIENT_SECRET e YT_REFRESH_TOKEN")
    from youtube_upload import servico
    return servico(canal)


def youtube_qualquer():
    """Qualquer canal configurado, só pra buscar vídeos (não posta nada)."""
    return youtube(2) if config.YOUTUBE2_OK else youtube(1)


def postar(video: Path, dados: dict, canal: int = 1, publicar_em=None) -> str:
    from redes import descricao_completa
    from youtube_upload import definir_capa, enviar
    descricao = descricao_completa(dados)
    yt = youtube(canal)
    video_id = enviar(yt, video, dados["titulo"], descricao, dados["tags"],
                      corte=dados.get("tipo") == "corte",
                      sintetico=dados.get("imagens_ia", True), publicar_em=publicar_em)
    if dados.get("tipo") != "corte" and dados.get("capa_file_id"):
        import telegram_bot as tg
        with tempfile.TemporaryDirectory() as tmp:
            try:
                capa = tg.baixar(dados["capa_file_id"], Path(tmp) / "capa.jpg")
                definir_capa(yt, video_id, capa)
            except Exception as e:  # noqa: BLE001  (o vídeo já está postado)
                print(f"[main] não consegui pegar a capa no Telegram: {e}")
    return f"https://youtube.com/shorts/{video_id}"


def _publicar(video: Path, dados: dict, vid: str, msg_id: int, file_id: str,
              canal: int = 1) -> None:
    """Posta no YouTube agora ou no próximo horário programado. Erro no YouTube sobe
    (quem chamou devolve os botões de aprovar); o resto só avisa."""
    import agenda
    import redes
    import telegram_bot as tg

    nome = config.CANAL2_NOME if canal == 2 else config.CANAL1_NOME
    principal = canal == 1 and dados.get("tipo") != "corte"
    quando = agenda.proximo_horario() if principal else None
    link = postar(video, dados, canal, publicar_em=quando)
    if quando is None:
        tg.enviar_texto(f"✅ Postado em {nome}!\n{link}", reply_to=msg_id)
        if principal:
            try:
                _outras_redes(video, dados, vid, msg_id, file_id)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                tg.enviar_texto(f"⚠️ Postei no YouTube, mas não consegui seguir pras outras "
                                f"redes: {config.ocultar(e)}", reply_to=msg_id)
        return
    # programado: guarda o link público agora (aqui o GitHub deixa subir) pro Facebook depois
    url = None
    if redes.facebook_ok():
        try:
            url = redes.link_publico(video, f"short_{vid}.mp4")
        except Exception as e:  # noqa: BLE001
            print(f"[main] não consegui guardar o vídeo pro Facebook: {config.ocultar(e)}")
    fila = estado.agendados()
    fila.append({"vid": vid, "quando": quando.isoformat(), "link": link, "msg_id": msg_id,
                 "file_id": file_id, "url_facebook": url})
    estado.salvar_agendados(fila)
    tg.enviar_texto(f"🗓️ Programado no YouTube pra {agenda.formatar(quando)}.\n{link}\n\n"
                    "Nesse horário eu posto no Facebook e te mando a legenda do TikTok.",
                    reply_to=msg_id)


def postagem_automatica() -> bool:
    return estado.ajuste("postagem", config.POSTAGEM_PADRAO) == "automatica"


def _enviar_capa(roteiro: dict, video: Path, vid: str) -> None:
    import telegram_bot as tg

    capa = video.parent / "capa.jpg"
    if roteiro.get("tipo") != "corte" and capa.exists():
        try:
            foto = tg.enviar_foto(capa, f"🖼️ Capa do #{vid} (vai como miniatura no YouTube)")
            roteiro["capa_file_id"] = foto["photo"][-1]["file_id"]
        except Exception as e:  # noqa: BLE001
            print(f"[main] não consegui mandar a capa: {e}")


def postar_e_avisar(roteiro: dict, video: Path) -> None:
    """Postagem automática: manda o vídeo pro Telegram (sem esperar aprovação), posta no
    YouTube e nas outras redes e avisa. Se o YouTube falhar, o vídeo ganha os botões de
    aprovar pra você postar na mão."""
    import telegram_bot as tg

    vid = estado.novo_id()
    _enviar_capa(roteiro, video, vid)
    estado.salvar_roteiro(vid, roteiro)
    legenda = ("🤖 Postagem automática ligada: postando agora.\n\n"
               + tg.montar_legenda(roteiro, vid))
    msg = tg.enviar_video(video, legenda)
    msg_id, file_id = msg["message_id"], msg["video"]["file_id"]
    print(f"[main] enviado pro Telegram (id {vid}); postando sozinho")
    try:
        _publicar(video, roteiro, vid, msg_id, file_id)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        tg.trocar_botoes(msg_id, tg.botoes(vid))
        tg.enviar_texto(f"❌ Não consegui postar sozinho: {config.ocultar(e)}\n"
                        "Use os botões do vídeo pra postar na mão.", reply_to=msg_id)


def mandar_pra_aprovacao(roteiro: dict, video: Path, aviso: str = "") -> None:
    import telegram_bot as tg

    vid = estado.novo_id()
    _enviar_capa(roteiro, video, vid)
    estado.salvar_roteiro(vid, roteiro)
    legenda = (aviso + "\n\n" if aviso else "") + tg.montar_legenda(roteiro, vid)
    tg.enviar_video(video, legenda, tg.botoes(vid))
    print(f"[main] enviado pro Telegram (id {vid})")


def avisar_falha(o_que: str, erro: Exception, tarefa: dict | None = None) -> None:
    """Manda o erro pro Telegram com um botão 🔁 Tentar de novo (quando dá pra repetir)."""
    import telegram_bot as tg

    texto = f"❌ {o_que}: {config.ocultar(erro)}"
    if midia.cota_esgotada(erro) or "Nenhuma fonte de imagem" in str(erro):
        texto = (f"❌ {o_que}: a cota grátis de imagens acabou por hoje.\n\n"
                 "A da Cloudflare volta às 21h (horário de Brasília). Depois disso, toque em "
                 "🔁 Tentar de novo.\n\nDetalhe: " + config.ocultar(erro)[:300])
    if "invalid_grant" in str(erro):
        texto = (f"❌ {o_que}: a autorização do YouTube (YT_REFRESH_TOKEN ou "
                 "YT2_REFRESH_TOKEN) expirou ou foi revogada.\n\n"
                 "1) No Google Cloud, deixe o app como \"Em produção\" (no modo Teste ele "
                 "expira a cada 7 dias).\n2) No PC, rode py get_token.py.\n"
                 "3) Atualize os segredos no GitHub (Settings → Secrets → Actions).\n"
                 "Depois toque em 🔁 Tentar de novo.")
    markup = tg.botao_tentar(estado.salvar_pendente(tarefa)) if tarefa else None
    try:
        tg.enviar_texto(texto, markup=markup)
    except Exception as e:  # noqa: BLE001  (o erro original já está no log; não troca por este)
        print(f"[main] não consegui avisar a falha no Telegram: {config.ocultar(e)}")


def _tentar_de_novo(cq: dict, pid: str) -> None:
    import telegram_bot as tg

    tarefa = estado.pegar_pendente(pid)
    tg.trocar_botoes(cq["message"]["message_id"], None)
    if not tarefa:
        tg.responder_clique(cq["id"], "Essa tarefa já foi refeita ou expirou")
        return
    tg.responder_clique(cq["id"], "Tentando de novo...")
    acao = tarefa.get("acao")
    if acao == "gerar":
        tg.avisar("🎬 Tentando gerar o vídeo de novo, já te mando.")
        cmd_gerar()
    elif acao == "refazer":
        try:
            _refazer(tarefa["vid"], tarefa["feedback"], aprender=False)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            avisar_falha(f"Não consegui refazer o vídeo #{tarefa['vid']}", e, tarefa)
    elif acao == "facebook":
        import redes
        try:
            dados = estado.carregar_roteiro(tarefa["vid"])
            with tempfile.TemporaryDirectory() as tmp:
                video = tg.baixar(tarefa["file_id"], Path(tmp) / "short.mp4")
                redes.postar_facebook(video, dados, tarefa["vid"])
            tg.enviar_texto("✅ Reel postado no Facebook!")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            avisar_falha("O Facebook deu erro de novo", e, tarefa)
    elif acao == "cortes":
        tg.avisar("✂️ Tentando os cortes de novo. Pode levar uns 10 min.")
        cmd_cortes(tarefa.get("link"))


# ------------------------------------------------------------------ comandos
def cmd_gerar() -> int:
    # disparado na hora (botão/comando no Telegram ou "Run workflow"): avisa que começou
    if (os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch" and config.APROVACAO
            and not config.DRY_RUN):
        try:
            import telegram_bot as tg
            tg.enviar_texto("🎬 Gerando um vídeo novo, já te mando (leva uns 5 minutos).")
        except Exception as e:  # noqa: BLE001
            print(f"[main] não consegui avisar no Telegram: {e}")
    # programação ligada e fila cheia: a geração automática espera (o /novo continua valendo)
    if os.getenv("GITHUB_EVENT_NAME") == "schedule":
        import agenda
        if agenda.horarios() and len(estado.agendados()) >= FILA_MAXIMA:
            print(f"[main] já tem {len(estado.agendados())} vídeos programados; não gero agora")
            return 0
    yt = youtube() if config.YOUTUBE_OK and not config.DRY_RUN else None
    falhas = 0
    for i in range(config.VIDEOS_POR_EXECUCAO):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                roteiro, video = produzir(Path(tmp), titulos_existentes(yt))

                if config.DRY_RUN:
                    saida = Path("saida")
                    saida.mkdir(exist_ok=True)
                    destino = saida / f"{estado.novo_id()}.mp4"
                    shutil.copy(video, destino)
                    print(f"[main] DRY_RUN: vídeo salvo em {destino}")
                elif config.APROVACAO and postagem_automatica():
                    postar_e_avisar(roteiro, video)
                elif config.APROVACAO:
                    mandar_pra_aprovacao(roteiro, video)
                else:
                    estado.salvar_roteiro(estado.novo_id(), roteiro)
                    print(f"[main] postado: {postar(video, roteiro)}")
        except Exception as e:  # noqa: BLE001
            falhas += 1
            traceback.print_exc()
            if config.APROVACAO and not config.DRY_RUN:
                avisar_falha("Não consegui gerar o vídeo", e, {"acao": "gerar"})
    return 1 if falhas == config.VIDEOS_POR_EXECUCAO else 0


def cmd_agendados() -> int:
    """Roda a cada 15 min: o que chegou no horário vai pro Facebook + legenda do TikTok."""
    import agenda
    import redes
    import telegram_bot as tg

    vencidos = agenda.vencidos()
    if not vencidos:
        print("[agenda] nada no horário")
        return 0
    for a in vencidos:
        dados = estado.carregar_roteiro(a["vid"]) or {}
        try:
            tg.enviar_texto(f"⏰ No ar agora no YouTube!\n{a['link']}", reply_to=a.get("msg_id"))
        except Exception as e:  # noqa: BLE001
            print(f"[agenda] aviso não foi: {config.ocultar(e)}")
        if a.get("url_facebook") and redes.facebook_ok() and dados:
            try:
                redes.postar_facebook(None, dados, a["vid"], url=a["url_facebook"])
                tg.enviar_texto("✅ Reel postado no Facebook!", reply_to=a.get("msg_id"))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                avisar_falha("O vídeo saiu no YouTube, mas o Facebook deu erro", e,
                             {"acao": "facebook", "vid": a["vid"], "file_id": a.get("file_id")})
        if dados:
            try:
                _legenda_tiktok(dados, a.get("msg_id"))
            except Exception as e:  # noqa: BLE001
                print(f"[agenda] legenda do TikTok não foi: {config.ocultar(e)}")
        # sai da fila mesmo com erro: o vídeo já está no ar e o erro foi avisado
        estado.salvar_agendados([x for x in estado.agendados() if x["vid"] != a["vid"]])
    return 0


def _texto_horarios() -> str:
    import agenda
    hs = agenda.horarios()
    if not hs:
        return "🕒 Programação DESLIGADA: aprovou, já vai ao ar."
    fila = estado.agendados()
    texto = ("🕒 Programação LIGADA: cada vídeo aprovado vai pro próximo horário livre: "
             + ", ".join(hs) + f", {agenda.descrever_intervalo()}.")
    if fila:
        texto += "\n\nNa fila:\n" + "\n".join(
            f"• {agenda.formatar(datetime.fromisoformat(a['quando']))}" for a in fila)
    return texto


def _texto_postagem(modo: str) -> str:
    if modo == "automatica":
        return ("⚙️ Postagem AUTOMÁTICA: cada vídeo novo é postado sozinho no YouTube (e no "
                "Facebook) e chega aqui com o link e a legenda do TikTok.")
    return ("⚙️ Postagem MANUAL: cada vídeo novo chega aqui e só é postado quando você "
            "toca em ✅.")


def _aprovar(cq: dict, vid: str, canal: int = 1) -> None:
    import telegram_bot as tg

    msg = cq["message"]
    nome = config.CANAL2_NOME if canal == 2 else config.CANAL1_NOME
    tg.responder_clique(cq["id"], f"Postando em {nome}...")
    tg.trocar_botoes(msg["message_id"], None)
    try:
        dados = estado.carregar_roteiro(vid) or tg.ler_legenda(msg.get("caption", ""))
        with tempfile.TemporaryDirectory() as tmp:
            video = tg.baixar(msg["video"]["file_id"], Path(tmp) / "short.mp4")
            _publicar(video, dados, vid, msg["message_id"], msg["video"]["file_id"], canal)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        tg.trocar_botoes(msg["message_id"], tg.botoes(vid))
        tg.enviar_texto(f"❌ Erro ao postar: {config.ocultar(e)}\nPode tentar Aprovar de novo.",
                        reply_to=msg["message_id"])


def _outras_redes(video: Path, dados: dict, vid: str, msg_id: int, file_id: str) -> None:
    """Depois do YouTube: Reel no Facebook (Windsor) e legenda pronta pro TikTok.
    Um erro aqui não desfaz o que já foi postado no YouTube."""
    import redes
    import telegram_bot as tg

    if redes.facebook_ok():
        try:
            redes.postar_facebook(video, dados, vid)
            tg.enviar_texto("✅ Reel postado no Facebook!", reply_to=msg_id)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            avisar_falha("Postei no YouTube, mas o Facebook deu erro", e,
                         {"acao": "facebook", "vid": vid, "file_id": file_id})
    _legenda_tiktok(dados, msg_id)


def _legenda_tiktok(dados: dict, msg_id: int) -> None:
    import redes
    import telegram_bot as tg

    # botão de copiar do Telegram aceita até 256 caracteres
    legenda = redes.texto_tiktok(dados, limite=256)
    tg.enviar_texto("📱 Legenda pro TikTok (toque em Copiar e cole ao postar o vídeo "
                    "acima pelo app):\n\n" + legenda, reply_to=msg_id,
                    markup={"inline_keyboard": [[{"text": "📋 Copiar legenda",
                                                  "copy_text": {"text": legenda}}]]})


def _pedir_ajuste(cq: dict, vid: str) -> None:
    import telegram_bot as tg

    msg = cq["message"]
    tg.responder_clique(cq["id"], "Me conta o que melhorar")
    tg.trocar_botoes(msg["message_id"], None)
    tg.enviar_texto(
        f"✏️ O que precisa melhorar no vídeo #{vid}?\n"
        "Responda esta mensagem (ex.: 'voz mais calma', 'troca o tema', 'imagens mais realistas').",
        reply_to=msg["message_id"],
        forcar_resposta=True,
    )


def _refazer(vid: str, feedback: str, aprender: bool = True) -> None:
    import telegram_bot as tg

    tg.avisar(f"🔄 Refazendo o vídeo #{vid} com o seu pedido. Já te mando.")
    regra = extrair_regra(feedback) if aprender else None
    if regra:
        estado.adicionar_regra(regra)
        tg.avisar(f"📝 Anotei pra todos os próximos vídeos: {regra}")
    anterior = estado.carregar_roteiro(vid)
    if anterior and anterior.get("tipo") == "corte":
        return _refazer_corte(vid, anterior, feedback)
    with tempfile.TemporaryDirectory() as tmp:
        roteiro, video = produzir(Path(tmp), titulos_existentes(), anterior, feedback)
        mandar_pra_aprovacao(roteiro, video, aviso=f"🔁 Nova versão do #{vid}")


# ------------------------------------------------------------------ cortes
def cmd_cortes(origem: str | None = None, credito: str | None = None) -> int:
    import cortes

    try:
        if origem and Path(origem).is_file():
            arq = Path(origem).resolve()
            fonte = {"id": f"local-{arq.stem}-{arq.stat().st_size}", "titulo": arq.stem,
                     "arquivo": str(arq), "credito": credito or ""}
        elif origem:
            fonte = cortes.fonte_do_link(youtube_qualquer(), origem)
        else:
            fonte = cortes.buscar_fonte(youtube_qualquer())
        with tempfile.TemporaryDirectory() as tmp:
            for dados, video in cortes.produzir(fonte, Path(tmp), config.CORTES_POR_VIDEO):
                if config.DRY_RUN or not config.APROVACAO:
                    saida = Path("saida")
                    saida.mkdir(exist_ok=True)
                    destino = saida / f"corte_{estado.novo_id()}.mp4"
                    shutil.copy(video, destino)
                    estado.salvar_roteiro(estado.novo_id(), dados)
                    print(f"[cortes] salvo em {destino}")
                else:
                    mandar_pra_aprovacao(dados, video)
        return 0
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        if config.APROVACAO and not config.DRY_RUN:
            avisar_falha("Não consegui fazer os cortes", e, {"acao": "cortes", "link": origem})
        return 1


def _refazer_corte(vid: str, anterior: dict, feedback: str) -> None:
    import cortes
    import telegram_bot as tg

    fonte = anterior["fonte"]
    if fonte.get("arquivo") and not Path(fonte["arquivo"]).is_file():
        tg.enviar_texto("Esse corte veio de um arquivo do seu PC. Pra refazer, rode lá: "
                        f"py main.py cortes \"{fonte['arquivo']}\"")
        return
    with tempfile.TemporaryDirectory() as tmp:
        novos = cortes.produzir(fonte, Path(tmp), 1,
                                evitar=[(anterior["inicio"], anterior["fim"])], feedback=feedback)
        for dados, video in novos:
            mandar_pra_aprovacao(dados, video, aviso=f"🔁 Novo corte no lugar do #{vid}")


def _id_do_pedido(texto: str) -> str | None:
    if "#" not in texto:
        return None
    candidato = texto.split("#", 1)[1].split("?", 1)[0].strip()
    return candidato if candidato.isdigit() else None


def cmd_revisar() -> int:
    import telegram_bot as tg

    if not config.APROVACAO:
        print("[revisar] TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID não configurados")
        return 1

    # Com o Worker da Cloudflare, a mensagem chega pronta pelo GitHub (TELEGRAM_UPDATE).
    # Sem ele, busca as novidades no Telegram (modo antigo, de 15 em 15 min).
    bruto = os.getenv("TELEGRAM_UPDATE", "").strip()
    via_webhook = bool(bruto) and bruto != "null"
    if via_webhook:
        updates = [json.loads(bruto)]
    else:
        updates = sorted(tg.novidades(), key=lambda u: u["update_id"])
    print(f"[revisar] {len(updates)} novidade(s){' (via Worker)' if via_webhook else ''}")
    for u in updates:
        tarefa = None  # o que repetir se der erro (botão 🔁 Tentar de novo)
        # Marca como lida ANTES de processar: se a execução morrer no meio (ex.: limite de
        # tempo) depois de postar, a mesma aprovação não roda de novo e o vídeo não sobe
        # duas vezes. Erros comuns já chegam no Telegram com o botão 🔁 Tentar de novo.
        if not via_webhook:
            tg.confirmar_ate(u["update_id"])
        try:
            cq = u.get("callback_query")
            msg = u.get("message")
            chat = ((cq or {}).get("message") or msg or {}).get("chat", {}).get("id")
            if str(chat) != str(config.TELEGRAM_CHAT_ID):
                continue  # ignora qualquer outra pessoa que fale com o bot

            if cq:
                partes = (cq.get("data") or "").split(":")
                acao, vid = partes[0], (partes[1] if len(partes) > 1 else "")
                if acao == "ok":
                    canal = int(partes[2]) if len(partes) > 2 and partes[2].isdigit() else 1
                    _aprovar(cq, vid, canal)
                elif acao == "refazer":
                    _pedir_ajuste(cq, vid)
                elif acao == "tentar":
                    _tentar_de_novo(cq, vid)
                elif acao == "dias" and vid.isdigit():
                    import agenda
                    agenda.definir_intervalo(int(vid))
                    tg.responder_clique(cq["id"], "Pronto!")
                    aviso = ("" if agenda.horarios() else
                             "\n\n(A frequência vale quando a programação está ligada: toque "
                             "em 🕒 Programar ou mande /horarios 9 13 17.)")
                    tg.enviar_texto(_texto_horarios() + aviso, markup=tg.teclado())
                elif acao == "horarios":
                    import agenda
                    estado.salvar_ajuste("horarios", agenda.PRESET if vid == "padrao" else [])
                    tg.responder_clique(cq["id"], "Pronto!")
                    tg.enviar_texto(_texto_horarios(), markup=tg.teclado())
                elif acao == "modo" and vid in ("automatica", "manual"):
                    estado.salvar_ajuste("postagem", vid)
                    tg.responder_clique(cq["id"], "Pronto!")
                    tg.trocar_botoes(cq["message"]["message_id"], tg.botoes_postagem(vid))
                    tg.enviar_texto(_texto_postagem(vid), markup=tg.teclado())

            elif msg and msg.get("text"):
                texto = msg["text"].strip()
                pergunta = (msg.get("reply_to_message") or {}).get("text", "")
                vid = _id_do_pedido(pergunta)
                if vid:
                    tarefa = {"acao": "refazer", "vid": vid, "feedback": texto}
                    _refazer(vid, texto)
                elif texto.lower() in ("/novo", "/gerar", "novo", tg.BOTAO_NOVO.lower()):
                    tg.avisar("🎬 Gerando um vídeo novo, já te mando.", markup=tg.teclado())
                    cmd_gerar()
                elif (texto.lower().startswith(("/cortes", "/corte"))
                      or texto.lower() == tg.BOTAO_CORTES.lower()):
                    link = texto.split(maxsplit=1)[1].strip() if texto.startswith("/") and " " in texto else None
                    tg.avisar("✂️ Procurando trechos" + (" nesse vídeo" if link else
                                    " num vídeo Creative Commons") + ". Pode levar uns 10 min.",
                                    markup=tg.teclado())
                    cmd_cortes(link)
                elif texto.lower() in ("/postagem", tg.BOTAO_POSTAGEM.lower()):
                    atual = "automatica" if postagem_automatica() else "manual"
                    tg.enviar_texto(
                        _texto_postagem(atual) + "\n\n" + _texto_horarios()
                        + "\n\nOutros horários: /horarios 10 15 19:30 · Frequência: /dias 2",
                        markup=tg.botoes_postagem(atual))
                elif texto.lower().startswith("/dias"):
                    import agenda
                    resto = texto.split(maxsplit=1)[1].strip() if " " in texto else ""
                    if resto.isdigit() and int(resto) >= 1:
                        agenda.definir_intervalo(int(resto))
                        tg.enviar_texto(_texto_horarios(), markup=tg.teclado())
                    else:
                        tg.enviar_texto("Mande quantos dias entre as postagens. Ex.: /dias 1 "
                                        "(todo dia), /dias 2 (dia sim, dia não), /dias 3.")
                elif texto.lower().startswith("/horarios") or texto.lower().startswith("/horários"):
                    import agenda
                    resto = texto.split(maxsplit=1)[1] if " " in texto else ""
                    if resto.strip().lower() in ("off", "desligar", "nao", "não", "0"):
                        estado.salvar_ajuste("horarios", [])
                    elif resto.strip():
                        hs = agenda.ler_horarios(resto)
                        if hs:
                            estado.salvar_ajuste("horarios", hs)
                        else:
                            tg.enviar_texto("Não entendi os horários. Ex.: /horarios 9 13 17:30")
                            continue
                    tg.enviar_texto(_texto_horarios() + "\n\nTrocar: /horarios 10 15 19:30 · "
                                    "Desligar: /horarios off", markup=tg.teclado())
                elif texto.lower() in ("/metricas", "/métricas", tg.BOTAO_METRICAS.lower()):
                    import metricas
                    try:
                        tg.enviar_texto(metricas.resumo(), markup=tg.teclado())
                    except Exception as e:  # noqa: BLE001
                        traceback.print_exc()
                        erro = config.ocultar(e)
                        if "insufficient" in erro.lower() or "403" in erro:
                            erro = ("a chave do YouTube não tem a permissão de métricas, ou a "
                                    "YouTube Analytics API não está ativada no Google Cloud. "
                                    "Gere a chave de novo com o get_token.py atualizado.\n\n"
                                    "Detalhe: " + erro[:300])
                        tg.enviar_texto(f"❌ Não consegui pegar as métricas: {erro}",
                                        markup=tg.teclado())
                else:
                    tg.enviar_texto(
                        "Use os botões aqui embaixo:\n"
                        f"• {tg.BOTAO_NOVO}: gera um vídeo agora\n"
                        f"• {tg.BOTAO_CORTES}: procura um vídeo Creative Commons e faz cortes\n"
                        f"• {tg.BOTAO_METRICAS}: resumo dos últimos 28 dias do canal\n"
                        f"• {tg.BOTAO_POSTAGEM}: postar sozinho ou esperar seu ✅, e programar "
                        "horários (/horarios 9 13 17)\n"
                        "Nos vídeos, use ✅ pra postar e ✏️ pra pedir ajuste (responda a mensagem "
                        "'✏️ O que precisa melhorar').\n"
                        "Pra cortar um vídeo específico: /corte <link do YouTube>.",
                        markup=tg.teclado(),
                    )
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            try:
                rotulo = f"Não consegui refazer o vídeo #{tarefa['vid']}" if tarefa else "Deu erro"
                avisar_falha(rotulo, e, tarefa)
            except Exception:  # noqa: BLE001
                pass
    return 0


if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else "gerar"
    if comando == "revisar":
        sys.exit(cmd_revisar())
    if comando == "agendados":
        sys.exit(cmd_agendados())
    if comando == "cortes":
        sys.exit(cmd_cortes(sys.argv[2] if len(sys.argv) > 2 else None,
                            sys.argv[3] if len(sys.argv) > 3 else None))
    sys.exit(cmd_gerar())
