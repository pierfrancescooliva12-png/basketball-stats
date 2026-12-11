#!/usr/bin/env bash
# Avvio su Render: i Secrets arrivano come file segreto (/etc/secrets/secrets.toml) e Streamlit li
# legge da .streamlit/secrets.toml; la porta la decide Render ($PORT).
set -euo pipefail
if [ -f /etc/secrets/secrets.toml ]; then
  mkdir -p .streamlit
  cp /etc/secrets/secrets.toml .streamlit/secrets.toml
fi
# memoria: con molti thread (uno per sessione) la libreria C di sistema tiene molte "arene" e la
# memoria occupata cresce senza essere restituita; con due arene resta molto più bassa
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"
# dati dallo spazio privato (Cloudflare R2): database e cronache non sono più nel repository.
# Al massimo 150 secondi (Render chiude la pubblicazione se la porta non si apre entro 5 minuti).
# Senza database la piattaforma non parte: Render tiene online la versione precedente.
if [ "${DATI_SU_RENDER:-0}" = "1" ]; then
  # le cronache delle conference NCAA (migliaia di file) si scaricano quando si apre la conference
  timeout 150 python -m basket.dati_remoti scarica --obbligatorio --cronache-a-richiesta || true
fi
if [ ! -f data/lnp.sqlite ]; then
  echo "Database assente: controllare lo spazio dati e le variabili DATI_S3_* su Render" >&2
  exit 1
fi
# analisi della stagione preparate prima di aprire le porte: Render manda gli utenti alla nuova
# versione solo quando risponde, quindi nessuno aspetta il calcolo dopo un aggiornamento dei dati
# al massimo 2 minuti, così con lo scaricamento si resta entro i 5 concessi da Render
timeout 120 python -m basket.precalcolo || true
exec streamlit run streamlit_app.py \
  --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true
