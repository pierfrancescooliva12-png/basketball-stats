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

## 2. Programma su Cloudflare

Cloudflare → Workers & Pages → Create → Create Worker → nome `assist-avvio` → Deploy →
Edit code: sostituire tutto con il contenuto di `worker.js` → Deploy. Poi nel Worker:

- Settings → Variables and Secrets → Add → Type: Secret, Name `GITHUB_TOKEN`, Value: il token
- Settings → Trigger events → Cron Triggers: `7 * * * *` e `37 * * * *`

In alternativa il programma si pubblica con `npx wrangler deploy` da questa cartella
(`wrangler.toml` ha nome e orari); il segreto si aggiunge comunque dal pannello.

## 3. Facoltativo: indirizzo degli avvisi

Segreto GitHub `ALLARME_A` (Settings → Secrets and variables → Actions): l'indirizzo che riceve
l'email quando qualcosa non funziona. Senza, va a info@assistscouting.com.

## Orari (UTC)

| Cosa | Quando |
|---|---|
| Aggiornamento dei dati | 21, 22, 23, 1, 7, 11, 16 (rapido); 4 (completo) |
| Report appena pronti | ogni ora alle :37, dalle 8 alle 23 |
| Verifiche giornaliere | 5 |
| Controllo di funzionamento | ogni 3 ore |
| Riepilogo settimanale | lunedì 8:37 |
