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
# dati dallo spazio privato (Cloudflare R2): per ora i dati sono ancora anche nel repository, e con
# lo scaricamento attivo gli avvii su Render non andavano a buon fine. Si riattiva con la variabile
# DATI_SU_RENDER=1 quando i dati lasceranno il repository. Al massimo 3 minuti: se lo spazio non
# risponde la piattaforma parte comunque con i dati che ha
if [ "${DATI_SU_RENDER:-0}" = "1" ]; then
  timeout 180 python -m basket.dati_remoti scarica \
    || echo "Dati non scaricati dallo spazio: uso quelli presenti"
fi
# analisi della stagione preparate prima di aprire le porte: Render manda gli utenti alla nuova
# versione solo quando risponde, quindi nessuno aspetta il calcolo dopo un aggiornamento dei dati
# al massimo 4 minuti: Render chiude la pubblicazione se la porta non si apre entro 5
timeout 240 python -m basket.precalcolo || true
exec streamlit run streamlit_app.py \
  --server.port "${PORT:-8501}" --server.address 0.0.0.0 --server.headless true
