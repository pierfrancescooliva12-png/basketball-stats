# Avvio puntuale degli aggiornamenti (Cloudflare)

GitHub fa partire gli aggiornamenti programmati con ore di ritardo e a volte li salta. Il
programma `worker.js`, su Cloudflare (gratuito), li avvia all'ora giusta: aggiornamento dei dati,
report per email, verifiche giornaliere, controllo di funzionamento e riepilogo del lunedì.
Gli orari di GitHub restano nei workflow come riserva.

## 1. Token GitHub (solo per avviare gli aggiornamenti)

GitHub → foto profilo → Settings → Developer settings → Personal access tokens →
Fine-grained tokens → Generate new token:

- Token name: `ASSIST avvio`; Expiration: 1 anno (segnarsi la data per rinnovarlo)
- Repository access: Only select repositories → `basketball-stats`
- Permissions → Repository permissions → **Actions: Read and write** (nient'altro)

Copiarlo subito: GitHub lo mostra una volta sola. Non incollarlo in chat.

## 2. Programma su Cloudflare (lo pubblica GitHub)

Token Cloudflare: https://dash.cloudflare.com/profile/api-tokens → Create Token → modello
«Edit Cloudflare Workers» → Use template → Continue to summary → Create Token.

Su GitHub, Settings → Secrets and variables → Actions → New repository secret:

- `CLOUDFLARE_API_TOKEN`: il token Cloudflare
- `AVVIO_GITHUB_TOKEN`: il token GitHub del punto 1

Poi Actions → «Pubblica avvio su Cloudflare» → Run workflow (parte da solo anche a ogni modifica di
questa cartella): pubblica il programma `assist-avvio` con gli orari di `wrangler.toml` e il
segreto `GITHUB_TOKEN`.

## 3. Facoltativo: indirizzo degli avvisi

Segreto GitHub `ALLARME_A` (Settings → Secrets and variables → Actions): l'indirizzo che riceve
l'email quando qualcosa non funziona. Senza, va a info@assistscouting.com.

## Orari (UTC)

| Cosa | Quando |
|---|---|
| Aggiornamento dei dati | 21, 22, 23, 1, 7, 11, 16 (rapido); 4 (completo) |
| Risultati di A2 e B e report appena pronti | ogni ora alle :37, dalle 8 alle 23; anche alle :07 delle 15, 17, 18, 19 e 20 |
| Verifiche giornaliere | 5 |
| Controllo di funzionamento | ogni 3 ore |
| Riepilogo settimanale | lunedì 8:37 |
