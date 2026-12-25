# Lá no Fundo: agentes do canal de fundo do mar

Segunda, quarta e sexta, pela manhã (6h43, com reservas às 9h23 e 12h17), o workflow **Fundo do mar** faz um vídeo sozinho:

1. `pesquisador.py` escolhe um vídeo do acervo da NOAA e escreve o roteiro só com fatos do texto original.
2. `editor.py` escolhe as cenas e monta o vídeo e a capa.
3. `publicador.py` agenda no YouTube às 18h com a capa e manda tudo pro Telegram. No TikTok, quem posta é você.

## Fila

`fila.json` tem os vídeos já escritos e conferidos (roteiro, fontes e cenas). Eles saem primeiro, na ordem.
Quando restam poucos, chega aviso no Telegram. Com a fila vazia, o Gemini escreve, mas o vídeo sobe **privado**.

## Ligar (uma vez)

1. Gere o refresh token escolhendo o canal novo (`get_token.py`) e salve no secret `YT3_REFRESH_TOKEN`.
   Se usou um `client_secret.json` diferente do dos outros canais, salve também `YT3_CLIENT_ID` e `YT3_CLIENT_SECRET`.
2. Verifique o canal em youtube.com/verify. Sem isso o YouTube recusa a capa.
3. Crie a variável `MAR_PRIVADO` = `1`: os vídeos sobem privados, para você conferir. Apague quando gostar.
4. Actions → Fundo do mar → Run workflow. Com "Só fazer o vídeo" marcado, nada é postado.

Variáveis opcionais: `CANAL3_NOME`, `MAR_HORA` (padrão 18), `MAR_VOZ` (padrão `pt-BR-AntonioNeural`; feminina: `pt-BR-FranciscaNeural`).
Para parar tudo: Actions → Fundo do mar → Disable workflow.
Para atualizar o acervo: `python -m mar.catalogo`.
