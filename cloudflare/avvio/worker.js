// ASSIST · avvio puntuale degli aggiornamenti (Cloudflare Worker con Cron Triggers).
//
// GitHub fa partire i workflow a orario con ore di ritardo e a volte li salta: questo programma
// li avvia all'ora giusta chiedendolo a GitHub (workflow_dispatch), che parte in pochi secondi.
// Gli orari di GitHub restano nei workflow come riserva.
//
// Gira due volte l'ora (cron "7 * * * *" e "37 * * * *", orari UTC). Segreto: GITHUB_TOKEN, un
// token GitHub «fine-grained» limitato a questo repository con il solo permesso Actions in
// lettura e scrittura. Istruzioni in LEGGIMI.md.

const REPO = "pierfrancescooliva12-png/basketball-stats";
const RAMO = "main";

// Aggiornamento dei dati, ore UTC (Italia: +1 d'inverno, +2 d'estate). Uno completo al giorno
// (calendari interi, foto dalle rose), gli altri rapidi (solo le giornate vicine).
const AGGIORNAMENTI = {
  21: "rapido",   // partite europee della sera (fine 21:30-22:00 UTC)
  22: "rapido",
  23: "rapido",   // anticipi tardi, Spagna, Turchia, Israele
  1: "rapido",    // Sud America, prime partite NCAA
  4: "completo",  // NCAA, Porto Rico; più il ricontrollo completo di tutto
  7: "rapido",    // NCAA della costa ovest
  11: "rapido",   // Giappone, Australia, Nuova Zelanda
  16: "rapido",   // partite europee del pomeriggio (weekend)
};
// Controllo dei risultati (report.yml) anche al minuto 7 nelle ore del pomeriggio senza un
// aggiornamento: con quello del minuto 37 le partite di A2 e B finite si cercano ogni mezz'ora
// (domenica si gioca dalle 16 alle 20 ora italiana) e arrivano sulla piattaforma appena ci sono.
const RISULTATI = [15, 17, 18, 19, 20];
const VERIFICHE = 5;          // test e inglese dei report, dopo l'aggiornamento completo
const CONTROLLO_OGNI = 3;     // controllo di funzionamento (con email se qualcosa non va)

export default {
  async scheduled(evento, env, ctx) {
    ctx.waitUntil(esegui(new Date(evento.scheduledTime), env));
  },
  async fetch() {
    return new Response("Not found", { status: 404 });
  },
};

async function github(env, percorso, opzioni = {}) {
  return fetch(`https://api.github.com/repos/${REPO}/${percorso}`, {
    ...opzioni,
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "assist-avvio",
      "Content-Type": "application/json",
    },
  });
}

// Già in corso o in coda: non se ne aggiunge un altro (GitHub ne terrebbe in coda uno solo).
async function occupato(env, workflow) {
  for (const stato of ["in_progress", "queued"]) {
    const r = await github(env, `actions/workflows/${workflow}/runs?status=${stato}&per_page=1`);
    if (!r.ok) throw new Error(`${workflow}: lettura dello stato HTTP ${r.status}`);
    if ((await r.json()).total_count > 0) return true;
  }
  return false;
}

async function avvia(env, workflow, inputs = {}) {
  if (await occupato(env, workflow)) {
    console.log(`${workflow}: già in corso, non lo riavvio`);
    return;
  }
  const r = await github(env, `actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    body: JSON.stringify({ ref: RAMO, inputs }),
  });
  if (r.status !== 204) throw new Error(`${workflow}: avvio HTTP ${r.status} ${await r.text()}`);
  console.log(`${workflow}: avviato ${JSON.stringify(inputs)}`);
}

function lavori(quando) {
  const ora = quando.getUTCHours();
  const primaMezzora = quando.getUTCMinutes() < 30;
  const out = [];
  if (primaMezzora) {
    if (ora in AGGIORNAMENTI) out.push(["update.yml", { modo: AGGIORNAMENTI[ora], invia_report: "sì" }]);
    if (RISULTATI.includes(ora)) out.push(["report.yml", { invia_comunque: "no" }]);
    if (ora === VERIFICHE) out.push(["verifiche.yml", {}]);
    if (ora % CONTROLLO_OGNI === 0) out.push(["controllo.yml", {}]);
  } else {
    // report appena pronti tra un aggiornamento e l'altro (dalle 8 alle 23 UTC)
    if (ora >= 8 && ora <= 23) out.push(["report.yml", { invia_comunque: "no" }]);
    if (quando.getUTCDay() === 1 && ora === 8) out.push(["settimanale.yml", {}]);
  }
  return out;
}

async function esegui(quando, env) {
  const esiti = await Promise.allSettled(lavori(quando).map(([wf, inp]) => avvia(env, wf, inp)));
  const errori = esiti.filter((e) => e.status === "rejected").map((e) => e.reason.message);
  if (errori.length) throw new Error(errori.join("; "));   // visibile nei log del Worker
}
