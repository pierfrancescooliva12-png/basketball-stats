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
# analisi della stagione preparate prima di aprire le porte: Render manda gli utenti alla nuova
# versione solo quando risponde, quindi nessuno aspetta il calcolo dopo un aggiornamento dei dati
# dati dallo spazio privato (Cloudflare R2) se configurato con le variabili DATI_S3_*; altrimenti
# restano quelli del repository
python -m basket.dati_remoti scarica || echo "Dati non scaricati dallo spazio: uso quelli presenti"
python -m basket.precalcolo || true
exec streamlit run streamlit_app.py \
  --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true
