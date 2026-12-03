# Curiosidades Shorts

Gera e posta Shorts de curiosidades sozinho, de graça, rodando no GitHub Actions.

**Fluxo:** Gemini escreve o roteiro → os fatos são conferidos na Wikipédia → Cloudflare (FLUX)
gera as imagens, com fotos do Pexels de reserva → Gemini TTS narra em pt-BR → Whisper marca o tempo de cada palavra → FFmpeg monta
o vídeo vertical com zoom e legenda → **manda pra você aprovar no Telegram** → se aprovar,
posta no YouTube; se pedir ajuste, refaz com o seu pedido e manda de novo.

Cada pedido de ajuste que vale pra todos os vídeos (ex.: "voz mais calma") vira uma regra
em `diretrizes.md` (no branch `estado`), e os próximos roteiros já seguem. Pode editar esse
arquivo à vontade: no GitHub, troque o branch para `estado` antes de abrir o arquivo.

O canal não repete tema: antes de cada vídeo, o script lê os últimos títulos do canal.
Se a voz do Gemini falhar ou bater o limite, o edge-tts entra no lugar automaticamente.

## 1. Chaves

- **Gemini (grátis):** aistudio.google.com → Get API key → Create API key. Serve para o
  roteiro e para a voz.
- **Cloudflare (imagens por IA, grátis):** crie conta em dash.cloudflare.com.
  - `CLOUDFLARE_ACCOUNT_ID`: aparece em **Workers AI** (ou na barra lateral, "Account ID").
  - `CLOUDFLARE_API_TOKEN`: **Workers AI → Use REST API → Create a Workers AI API Token**.
- **Pexels (fotos reais, grátis, reserva):** crie conta em pexels.com/api e peça a chave
  (`PEXELS_API_KEY`). Quando o vídeo usa foto do Pexels, o crédito entra na descrição.
- **Clipes de vídeo reais (opcional, grátis):** crie conta em pixabay.com, pegue a chave em
  pixabay.com/api/docs e salve como `PIXABAY_API_KEY`. As cenas que dão pra filmar viram
  vídeo de verdade; o resto continua imagem de IA com movimento. Sem a chave, só imagens.

- **Fotos reais do tema (grátis, sem chave):** antes da IA, cada cena procura uma foto de
  verdade do assunto na **NASA** (temas de espaço, domínio público) e no **Wikimedia Commons**
  (acervo da Wikipédia, só licenças livres). Quando a licença pede, o crédito do autor entra
  sozinho na descrição. Se não achar nada que combine, segue para Cloudflare e Pexels.

- **Fotos do Pixabay:** a mesma `PIXABAY_API_KEY` dos clipes também serve de reserva de fotos
  quando a cota diária da Cloudflare acaba.
- **Cota acabou?** A mensagem de erro no Telegram vem com o botão **🔁 Tentar de novo**. A cota
  grátis da Cloudflare volta às 21h (horário de Brasília).

Precisa de pelo menos uma das duas fontes de imagem; com as duas, se uma falhar, a outra assume.

### Checagem de fatos (grátis)
Antes de virar vídeo, todo roteiro é conferido com fontes da internet:
1. o Gemini diz quais assuntos buscar;
2. o robô busca esses assuntos na **Wikipédia** (português e inglês, sem chave) e separa os
   parágrafos que falam do que o roteiro afirma;
3. o Gemini lê esses trechos e aprova ou aponta o erro (citando a fonte). Se reprovar, o robô
   corrige com base nos trechos e confere de novo.

No Telegram o vídeo chega com as fontes usadas ("🔎 Fatos conferidos em 3 fonte(s): ...").
Se a Wikipédia não tiver nada do assunto, o robô troca de fato.

- **Tavily (opcional, grátis):** buscador para o que não está na Wikipédia. Crie conta em
  app.tavily.com (~1.000 buscas/mês grátis, sem cartão) e salve a chave como `TAVILY_API_KEY`.
  Cada checagem gasta até 3 buscas.
- A busca do Google dentro do Gemini (`CHECAGEM_GOOGLE=1`) ficou desligada: nos modelos
  Gemini 3 ela é paga (no plano grátis dá erro de cota) e os modelos 2.5 não aceitam conta nova.
- Com `OPENAI_API_KEY`, a OpenAI com pesquisa na web entra de reserva (pago).

## 2. YouTube (feito uma vez só)

1. Crie o canal no YouTube.
2. No console.cloud.google.com, crie um projeto e ative a **YouTube Data API v3**.
3. Em **Tela de consentimento OAuth**: tipo Externo, adicione o seu e-mail e depois clique
   em **Publicar app** (status "Em produção"). Se ficar em "Teste", o token expira
   em 7 dias e o robô para de postar.
4. Em **Credenciais**, crie um ID do cliente OAuth do tipo **App para computador** e baixe o
   JSON como `client_secret.json` nesta pasta.
5. No seu PC:
   ```
   py get_token.py
   ```
   Entre com a conta do canal (vai aparecer o aviso "app não verificado": clique em
   Avançado → continuar). O script imprime `YT_CLIENT_ID`, `YT_CLIENT_SECRET` e
   `YT_REFRESH_TOKEN`.

### ⚠️ Vídeos ficam privados no começo
Projeto novo da API do YouTube **não verificado** só consegue postar vídeo como
**privado**. Para liberar o público, peça a auditoria pelo formulário
"YouTube API Services - Audit and Quota Extension Form". Enquanto ela não sai, os vídeos
sobem privados e você pode deixar públicos manualmente no YouTube Studio.

## 3. Testar no PC

Precisa de FFmpeg instalado. Crie um arquivo `.env` na pasta:
```
GEMINI_API_KEY=sua-chave
DRY_RUN=true
```
E rode:
```
py -m pip install -r requirements.txt
py main.py
```
O vídeo sai na pasta `saida/` sem postar nada.

Opcional: `py -m pip install faster-whisper` deixa a legenda sincronizada certinha. Sem ele
a legenda usa um tempo estimado (fica um pouco menos precisa). No GitHub Actions ele já é
instalado automaticamente.

**Testes:** `py -m pip install pytest` e depois `py -m pytest`. Não usam internet nem as
suas chaves. No GitHub eles rodam sozinhos (workflow **Testes**) sempre que o código muda.

## 4. Bot do Telegram

1. No Telegram, abra o **@BotFather**, mande `/newbot`, escolha um nome e um usuário
   (tem que terminar em `bot`). Ele te dá o **token** → é o `TELEGRAM_BOT_TOKEN`.
2. Abra o seu bot e mande um "oi" pra ele.
3. No PC, coloque o token no `.env` (`TELEGRAM_BOT_TOKEN=...`) e rode:
   ```
   py telegram_bot.py
   ```
   Ele mostra o `TELEGRAM_CHAT_ID`. O bot só obedece a esse chat; qualquer outra pessoa
   que falar com ele é ignorada.

**Como usar:** o vídeo chega com os botões ✅ **Aprovar** e ✏️ **Refazer**.
- Aprovar → ele posta e te manda o link.
- Refazer → ele pergunta o que melhorar; responda aquela mensagem com o seu pedido.
- Mande `/novo` a qualquer hora para gerar um vídeo extra.

O robô confere suas respostas a cada 15 minutos, então depois de clicar pode levar até uns
15 min (mais o tempo de gerar, no caso de refazer). Vídeo sem resposta fica esperando: nada
é postado sem a sua aprovação.

Sem `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID`, o robô posta direto, sem aprovação.

**Testar no PC:** com `DRY_RUN=false` e as variáveis do Telegram no `.env`,
`py main.py gerar` manda o vídeo pro Telegram e `py main.py revisar` processa o que você
respondeu.

## 5. Deixar rodando no GitHub Actions (grátis)

1. Crie um repositório **público** no GitHub e suba esta pasta.
   O `.gitignore` já deixa de fora o `.env` e o `client_secret.json`, então nenhuma chave
   vai junto. Público porque em repositório público o Actions é grátis e sem limite de minutos.
2. No repositório: **Settings → Secrets and variables → Actions → New repository secret**.
   Crie um para cada:
   - `GEMINI_API_KEY`
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - `YT_CLIENT_ID`
   - `YT_CLIENT_SECRET`
   - `YT_REFRESH_TOKEN`
   - `CLOUDFLARE_ACCOUNT_ID` e `CLOUDFLARE_API_TOKEN`
   - `PEXELS_API_KEY`
   - `PIXABAY_API_KEY`
   - `TAVILY_API_KEY` (opcional)
3. Aba **Actions** → libere os workflows se o GitHub pedir.
4. Para testar na hora: **Actions → Gerar Short → Run workflow**. Clique na execução para
   ver o log. Em poucos minutos o vídeo chega no Telegram.

São três agendamentos:
- **Gerar Short** (`gerar.yml`): gera um vídeo às 4h, 8h, 13h e 17h (Brasília) e manda pro
  Telegram. Para mudar, edite o `cron` (o horário é em UTC: Brasília + 3h).
- **Revisar respostas do Telegram** (`revisar.yml`): a cada 15 min vê se você respondeu.
  Se não tiver nada novo, termina em segundos.
- **Gerar cortes** (`cortes.yml`): todo dia às 11h (Brasília) faz cortes pro segundo canal.

### A memória do robô: branch `estado`
Os roteiros, as regras (`diretrizes.md`), as tarefas de "Tentar de novo" e o
`ultima_execucao.txt` ficam no branch **`estado`**, separados do código. Cada workflow baixa
esse branch na pasta `estado/` e, no fim, salva lá com um commit "Robô: …". Assim o `main`
só recebe as suas mudanças de código. Os commits do robô também evitam que o GitHub pause o
agendamento (ele pausa repositório parado há 60 dias).

**No PC**, a pasta `estado/` fica fora do `main` (está no `.gitignore`). Pra ter a memória
de verdade nela (ex.: rodar `py main.py` sem repetir tema), baixe o branch uma vez:
```
git worktree add estado estado
```
Pra atualizar depois: `git -C estado pull`. Sem isso o robô funciona igual no PC, só começa
com a memória vazia.

> O agendamento do GitHub pode atrasar alguns minutos em horário de pico. É normal.

## 6. Resposta na hora (Worker da Cloudflare)

Sem isso, o robô confere o Telegram de 15 em 15 minutos. Com o Worker, cada clique ou
resposta dispara a revisão na hora.

1. **Token do GitHub:** GitHub → Settings (do perfil) → Developer settings → Personal access
   tokens → **Fine-grained tokens** → Generate new token. Repository access: só este
   repositório. Permissions → Repository → **Contents: Read and write**. Copie o token.
2. **Worker:** no painel da Cloudflare, Compute → **Workers & Pages** → Create → Start with
   Hello World → Deploy. Depois **Edit code**, apague tudo, cole o conteúdo de
   `worker.js` e clique em **Deploy**. Anote o endereço
   (`https://....workers.dev`).
3. **Variáveis do Worker** (Settings → Variables and Secrets, tipo Secret):
   `GITHUB_TOKEN`, `GITHUB_REPO` (ex.: `luuuuan/curiosidades-shorts`), `TELEGRAM_CHAT_ID`,
   `TELEGRAM_BOT_TOKEN`.
4. **Ligar o Telegram ao Worker** (no PC, com o `TELEGRAM_BOT_TOKEN` no `.env`):
   ```
   py configurar_webhook.py https://SEU-WORKER.workers.dev
   ```
   Ele mostra uma senha: crie a variável `TELEGRAM_SECRET` no Worker com ela.
5. Teste: clique em um botão no Telegram. Deve aparecer "Recebido! Processando..." e uma
   execução nova em Actions → Revisar respostas do Telegram.

`py configurar_webhook.py` mostra o status (e o último erro, se houver).
`py configurar_webhook.py --desligar` volta para o modo de 15 em 15 minutos.

## Ajustes (no `.env` ou no workflow)

| Variável | Padrão | O que faz |
|---|---|---|
| `GEMINI_TTS_VOICE` | Puck | Voz: Puck, Charon, Kore, Fenrir, Orus, Aoede, Zephyr, Leda... |
| `GEMINI_TTS_STYLE` | narrador animado | Jeito de falar (em inglês funciona melhor) |
| `GEMINI_TTS_MODEL` | gemini-3.8-flash-tts | Ou gemini-3.8-flash-lite-tts |
| `GEMINI_MODEL` | gemini-flash-lite-latest, ... | Modelos do roteiro, em ordem (se um falhar, usa o próximo) |
| `GEMINI_CHECK_MODEL` | gemini-flash-latest, ... | Modelos da checagem de fatos, em ordem |
| `VIDEOS_POR_EXECUCAO` | 1 | Vídeos por execução |
| `YT_PRIVACY` | public | public, unlisted ou private |
| `TTS_PROVIDER` | gemini | gemini, edge ou openai |
| `IMAGE_PROVIDER` | nasa,wikimedia,cloudflare,pexels,pixabay | Ordem das fontes de imagem |
| `LLM_PROVIDER` | gemini | gemini ou claude |

**Limite do YouTube:** a cota padrão da API (10.000 unidades/dia) dá uns 6 uploads por dia.
Começar com 1 ou 2 por dia é o ideal até ver o que performa.

## Facebook e TikTok

Quando você toca em **Aprovar**, depois do YouTube o robô:

- **Facebook:** posta o vídeo como **Reel** na Página pelo Windsor.ai. Precisa:
  1. No Windsor: **Settings → API Access**, copie a chave e salve no GitHub como secret
     `WINDSOR_API_KEY`.
  2. No Windsor: ligue as ações de escrita em **onboard.windsor.ai/app/team-management**.
  3. (Opcional) variável `WINDSOR_FACEBOOK_ID` se a Página mudar.
  O Facebook baixa o vídeo de um link público: o vídeo aprovado fica guardado na Release
  **videos** do repositório. Se der erro, a mensagem vem com **🔁 Tentar de novo**.
- **TikTok:** te manda a legenda pronta pra copiar. A API do TikTok (direto ou pelo Windsor)
  só publica como **privado** até o app ser aprovado pelo TikTok, então o post é pelo app.

## Alternativa: Render
O `Dockerfile` e o `render.yaml` continuam na pasta, caso prefira rodar como Cron Job no
Render (pago, mínimo de US$ 1/mês). Ele está configurado só para o modo sem aprovação
(posta direto) e roda nos mesmos horários do `gerar.yml`. Preencha no Render as mesmas
chaves dos secrets do GitHub (Gemini, Cloudflare, Pexels, Pixabay e YouTube);
para usar o Telegram no Render seria preciso um segundo cron job rodando `python main.py revisar`.

## Boas práticas para não perder monetização
- O roteiro é único a cada vídeo e passa por checagem de fatos. Não tire essa etapa.
- O upload já marca o vídeo como conteúdo sintético (IA), como o YouTube exige.
- De vez em quando, assista aos vídeos e ajuste o prompt em `roteiro.py`. Um canal que
  evolui não parece fábrica de vídeo.

## 7. Segundo canal: cortes

O robô também faz cortes de vídeos longos. A fonte é sempre um vídeo **Creative Commons**
(o dono liberou reutilizar, com crédito) ou um vídeo seu/autorizado.

1. **Token do segundo canal:** rode `py get_token.py` de novo, escolha o canal de cortes na
   tela do Google e salve o refresh token como secret `YT2_REFRESH_TOKEN`
   (o `YT_CLIENT_ID` e o `YT_CLIENT_SECRET` são os mesmos).
2. **Nomes dos botões (opcional):** em Settings → Variables, `CANAL1_NOME` e `CANAL2_NOME`.
3. **Temas da busca (opcional):** variável `CORTES_TEMAS`, separados por vírgula.

Cada vídeo no Telegram vem com um botão por canal (✅ Curiosidades / ✅ Cortes): você escolhe
onde postar. Os cortes já vêm com o crédito do autor na descrição.

- `/cortes` no Telegram: o robô procura um vídeo CC e manda 2 cortes.
- `/corte <link>`: corta esse vídeo (só se ele for Creative Commons).
- Todo dia às 11h o workflow **Gerar cortes** roda sozinho.
- **Vídeo seu, no PC:** `py main.py cortes C:\caminho\video.mp4 "Crédito: Fulano"`
  (precisa de ffmpeg, `pip install faster-whisper yt-dlp` e, pra links, o Deno).

### Cortes no PC (`fazer_cortes.bat`)
O YouTube bloqueia o download pelos servidores do GitHub ("sign in to confirm you're not a
bot"), então os cortes de vídeos do YouTube rodam no seu PC. O `fazer_cortes.bat`, na pasta do
projeto, faz tudo: instala o que faltar (FFmpeg, Deno, bibliotecas), baixa a memória do robô
(branch `estado`), faz os cortes, manda pro Telegram e salva a memória no GitHub.

- **Dois cliques:** pergunta o link (vazio = o robô procura um vídeo Creative Commons).
- `fazer_cortes.bat <link>`: corta esse vídeo sem perguntar nada.
- `fazer_cortes.bat auto`: procura um vídeo sozinho, sem perguntar nem pausar.

Precisa do `.env` com as mesmas chaves do GitHub, **incluindo `YT2_REFRESH_TOKEN`** (sem ele
o corte chega sem o botão do canal de cortes; o `.bat` avisa).

**Todo dia sozinho:** Agendador de Tarefas do Windows → Criar Tarefa Básica → Diariamente,
no horário que quiser → Iniciar um programa: o caminho do `fazer_cortes.bat`, com o argumento
`auto`, e "Iniciar em" a pasta do projeto. O PC precisa estar ligado nesse horário.

## 8. Marca d'água e música
- **Marca d'água:** o robô usa `assets/logo.png` (PNG com fundo transparente) no canto de cima.
  Pra trocar, substitua esse arquivo. Os cortes não recebem a marca.
- **Música de fundo:** coloque MP3s sem direitos autorais na pasta `musica/` (Biblioteca de
  Áudio do YouTube ou Pixabay Music). Ele sorteia uma por vídeo e deixa baixinha.

## Imagens pela OpenAI (opcional, pago)
1. Crie uma chave em platform.openai.com → API keys e coloque crédito na conta.
2. Secret `OPENAI_API_KEY` com a chave.
3. Variável `IMAGE_PROVIDER` com a ordem das fontes, por exemplo
   `nasa,wikimedia,openai,cloudflare` (a OpenAI entra no lugar da Cloudflare, que vira reserva).
4. Opcional: variável `OPENAI_IMAGE_QUALITY` = `low` (mais barato) ou `medium` (melhor).

## Modelo de imagem da Cloudflare
O padrão é o FLUX.2 [klein] 4B (`@cf/black-forest-labs/flux-2-klein-4b`), que desenha bem
melhor que o FLUX.1 schnell e ainda cabe na cota grátis (~90 imagens/dia). Se ele falhar,
o robô usa o schnell sozinho. Pra voltar ao antigo, crie a variável `CLOUDFLARE_IMAGE_MODEL`
com `@cf/black-forest-labs/flux-1-schnell`.
