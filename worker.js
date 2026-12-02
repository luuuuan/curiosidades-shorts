// Worker da Cloudflare: recebe os cliques e respostas do Telegram na hora
// e manda o GitHub rodar a revisão ("Revisar respostas do Telegram").
//
// Variáveis (Settings -> Variables and Secrets do Worker):
//   GITHUB_TOKEN        token do GitHub (Contents: Read and write no repositório)
//   GITHUB_REPO         ex.: luuuuan/curiosidades-shorts
//   TELEGRAM_SECRET     senha que o configurar_webhook.py mostra
//   TELEGRAM_CHAT_ID    o mesmo do GitHub
//   TELEGRAM_BOT_TOKEN  o mesmo do GitHub (responde na hora e avisa se der erro)
//
// Por que é assim: se o Worker devolve erro, o Telegram segura a mensagem
// e só tenta de novo minutos depois (e trava as mensagens seguintes).
// Então o Worker responde "ok" pro Telegram NA HORA e chama o GitHub em
// segundo plano, tentando 3 vezes. Se mesmo assim falhar, avisa no chat.

const ESPERAS_MS = [0, 1500, 4000];

async function telegram(env, metodo, dados) {
  if (!env.TELEGRAM_BOT_TOKEN) return;
  try {
    await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${metodo}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(dados),
    });
  } catch (e) {
    console.log(`Telegram ${metodo} falhou: ${e}`);
  }
}

async function avisarGithub(env, update) {
  let ultimoErro = "";
  for (const espera of ESPERAS_MS) {
    if (espera) await new Promise((r) => setTimeout(r, espera));
    try {
      const resposta = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/dispatches`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "Content-Type": "application/json",
          "User-Agent": "curiosidades-shorts-worker",
        },
        body: JSON.stringify({ event_type: "telegram", client_payload: { update } }),
      });
      if (resposta.ok) return;
      ultimoErro = `GitHub ${resposta.status}: ${(await resposta.text()).slice(0, 300)}`;
      // 401/403/404 = token ou repositório errado; tentar de novo não resolve
      if ([401, 403, 404, 422].includes(resposta.status)) break;
    } catch (e) {
      ultimoErro = `Falha de conexão com o GitHub: ${e}`;
    }
    console.log(ultimoErro);
  }
  await telegram(env, "sendMessage", {
    chat_id: env.TELEGRAM_CHAT_ID,
    text: `⚠️ Recebi sua mensagem, mas não consegui avisar o GitHub.\n${ultimoErro}\n\nManda de novo daqui a pouco.`,
    disable_notification: true,
  });
}

export default {
  async fetch(request, env, ctx) {
    if (request.method !== "POST") {
      return new Response("Worker do curiosidades-shorts funcionando.");
    }

    // Só aceita chamadas do próprio Telegram (que manda a senha no cabeçalho)
    if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.TELEGRAM_SECRET) {
      return new Response("forbidden", { status: 403 });
    }

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("ignorado"); // corpo inválido: não deixa o Telegram ficar tentando
    }
    const mensagem = update.callback_query?.message ?? update.message;
    const chat = mensagem?.chat?.id;

    // Ignora qualquer pessoa que não seja você
    if (String(chat) !== String(env.TELEGRAM_CHAT_ID)) {
      return new Response("ignorado");
    }

    // Retorno imediato pra você: tira o "carregando" do botão / mostra "digitando..."
    const avisoNaHora = update.callback_query
      ? telegram(env, "answerCallbackQuery", {
          callback_query_id: update.callback_query.id,
          text: "Recebido! Processando...",
        })
      : telegram(env, "sendChatAction", { chat_id: chat, action: "typing" });

    // GitHub em segundo plano; o Telegram recebe "ok" sem esperar
    ctx.waitUntil(Promise.all([avisoNaHora, avisarGithub(env, update)]));
    return new Response("ok");
  },
};
