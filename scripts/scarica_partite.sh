#!/usr/bin/env bash
# Scarica le partite nuove di tutte le leghe, con i gruppi di leghe in parallelo.
#
# Ogni gruppo (LNP, Serie A, coppe europee, femminile e FIBA LiveStats, NCAA, Giappone) parla con siti diversi
# e lavora su una propria copia del database (basket/unisci_dati.py): in sequenza l'aggiornamento
# durava 40-70 minuti, in parallelo dura quanto il gruppo più lento (la LNP, con 10" tra le
# richieste). Alla fine le copie tornano nel database principale; i passi che toccano più leghe
# insieme (foto dalle rose, nomi della Serie A) girano dopo, sul database principale.
#
# Variabili (tutte facoltative, come gli input del workflow): MODO (completo/rapido), CAMPIONATI,
# GIORNATE, STAGIONI, ANAGRAFICA. Esce con 1 se qualcosa non è andato.
set -u

MODO="${MODO:-completo}"
CAMPIONATI="${CAMPIONATI:-}"
GIORNATE="${GIORNATE:-}"
STAGIONI="${STAGIONI:-}"
ANAGRAFICA="${ANAGRAFICA:-200}"
LOG="${LOG_PARALLELO:-${RUNNER_TEMP:-/tmp}/parallelo_log}"
RC=0

# ---------------------------------------------------------------- un gruppo per sito

gruppo_lnp() {
  local rc=0 ARGS=()
  # Il calendario delle giornate già note che si giocano tra più di 4 giorni si rilegge solo negli
  # aggiornamenti completi: con 10" tra le richieste al sito LNP rileggerlo ogni volta costava 13 minuti.
  if [ "$MODO" = "rapido" ]; then ARGS+=(--solo-vicine); fi
  if [ -n "$CAMPIONATI" ]; then ARGS+=(--campionati "$CAMPIONATI"); fi
  if [ -n "$GIORNATE" ]; then ARGS+=(--giornate "$GIORNATE"); fi
  for S in ${STAGIONI//,/ }; do
    # con 10" tra le richieste: al massimo 500 cronache arretrate per esecuzione
    python -m basket.update "${ARGS[@]}" --stagione "$S" --anagrafica 0 --recupero-cronaca 500 || rc=1
  done
  if [ -z "$STAGIONI" ]; then python -m basket.update "${ARGS[@]}" --anagrafica 0 || rc=1; fi
  python -m basket.update --campionati "" --anagrafica "$ANAGRAFICA" || rc=1
  return $rc
}

gruppo_lbf() {
  local rc=0 ARGS=()
  if [ -n "$CAMPIONATI" ]; then ARGS+=(--campionati "$CAMPIONATI"); fi
  if [ -n "$GIORNATE" ]; then ARGS+=(--giornate "$GIORNATE"); fi
  if [ -n "$STAGIONI" ]; then
    for S in ${STAGIONI//,/ }; do python -m basket.lbf "${ARGS[@]}" --stagione "$S" || rc=1; done
  else
    python -m basket.lbf "${ARGS[@]}" || rc=1
  fi
  return $rc
}

gruppo_lba() {
  local rc=0 ARGS=()
  if [ -n "$GIORNATE" ]; then ARGS+=(--giornate "$GIORNATE"); fi
  if [ -n "$STAGIONI" ]; then
    for S in ${STAGIONI//,/ }; do python -m basket.lba "${ARGS[@]}" --stagione "$S" || rc=1; done
  else
    python -m basket.lba "${ARGS[@]}" || rc=1
  fi
  return $rc
}

gruppo_euro() {
  local rc=0 ARGS=()
  if [ -n "$GIORNATE" ]; then ARGS+=(--giornate "$GIORNATE"); fi
  if [[ "$CAMPIONATI" == *euroleague* ]] && [[ "$CAMPIONATI" != *eurocup* ]]; then
    ARGS+=(--campionati euroleague)
  elif [[ "$CAMPIONATI" == *eurocup* ]] && [[ "$CAMPIONATI" != *euroleague* ]]; then
    ARGS+=(--campionati eurocup)
  fi
  if [ -n "$STAGIONI" ]; then
    for S in ${STAGIONI//,/ }; do python -m basket.euroleague "${ARGS[@]}" --stagione "$S" || rc=1; done
  else
    python -m basket.euroleague "${ARGS[@]}" || rc=1
  fi
  return $rc
}

# FIBA LiveStats e NCAA: lo stesso raccoglitore (basket.genius), siti diversi
_genius() {
  local rc=0
  if [ -n "$STAGIONI" ]; then
    for S in ${STAGIONI//,/ }; do python -m basket.genius --campionati "$1" --stagione "$S" || rc=1; done
  else
    python -m basket.genius --campionati "$1" || rc=1
  fi
  return $rc
}
# la femminile prende le statistiche dallo stesso sito FIBA LiveStats: stesso gruppo, una dopo
# l'altra, per non raddoppiare le richieste a quel sito
gruppo_fiba() {
  local rc=0
  if [ "$LBF" = "si" ]; then gruppo_lbf || rc=1; fi
  if [ -n "$FIBA" ]; then _genius "$FIBA" || rc=1; fi
  return $rc
}
gruppo_ncaa() { _genius "$NCAA"; }
gruppo_giappone() { _genius "$GIAPPONE"; }

# ---------------------------------------------------------------- quali gruppi

# i campionati FIBA LiveStats scelti (config.CAMPIONATI_GENIUS): tutti con l'aggiornamento completo
# o con «fiba», altrimenti quelli indicati; la NCAA (ncaam_*, ncaaw_*) e il Giappone (B.League e
# B.ONE, sul sito della lega: circa 4 minuti) sono gruppi a parte
GENIUS=$(python -c "from basket import config; print(','.join(config.CAMPIONATI_GENIUS))")
SCELTI=""
if [ -z "$CAMPIONATI" ] || [[ ",$CAMPIONATI," == *,fiba,* ]]; then
  SCELTI="$GENIUS"
else
  for C in ${GENIUS//,/ }; do if [[ ",$CAMPIONATI," == *",$C,"* ]]; then SCELTI="$SCELTI,$C"; fi; done
fi
FIBA=""; NCAA=""; GIAPPONE=""
for C in ${SCELTI//,/ }; do
  case "$C" in
    ncaa*) NCAA="$NCAA,$C" ;;
    bleague|bone) GIAPPONE="$GIAPPONE,$C" ;;
    *) FIBA="$FIBA,$C" ;;
  esac
done
FIBA="${FIBA#,}"; NCAA="${NCAA#,}"; GIAPPONE="${GIAPPONE#,}"

LBF="no"
if [ -z "$CAMPIONATI" ] || [[ "$CAMPIONATI" == *lbf* ]]; then LBF="si"; fi

GRUPPI=(lnp)
if [ -z "$CAMPIONATI" ] || [[ ",$CAMPIONATI," == *,lba,* ]]; then GRUPPI+=(lba); fi
if [ -z "$CAMPIONATI" ] || [[ "$CAMPIONATI" == *euro* ]]; then GRUPPI+=(euro); fi
if [ "$LBF" = "si" ] || [ -n "$FIBA" ]; then GRUPPI+=(fiba); fi
if [ -n "$NCAA" ]; then GRUPPI+=(ncaa); fi
if [ -n "$GIAPPONE" ]; then GRUPPI+=(giappone); fi

# ---------------------------------------------------------------- in parallelo

PRINCIPALE="${LNP_DB:-data/lnp.sqlite}"
python -m basket.unisci_dati prepara "${GRUPPI[@]}" > /dev/null || exit 1
rm -rf "$LOG"; mkdir -p "$LOG"
INIZIO=$SECONDS
declare -A PID
for G in "${GRUPPI[@]}"; do
  ( export LNP_DB="$(dirname "$PRINCIPALE")/parallelo/$G.sqlite"
    inizio=$SECONDS
    "gruppo_$G"; rc=$?
    echo "== $G: finito in $(( (SECONDS - inizio) / 60 )) min $(( (SECONDS - inizio) % 60 )) s, esito $rc"
    exit $rc ) > "$LOG/$G.log" 2>&1 &
  PID[$G]=$!
done
for G in "${GRUPPI[@]}"; do
  if ! wait "${PID[$G]}"; then RC=1; echo "::error::Gruppo $G: qualcosa non è andato (vedi il suo log)"; fi
done
for G in "${GRUPPI[@]}"; do
  echo "::group::Gruppo $G"
  cat "$LOG/$G.log"
  echo "::endgroup::"
done
echo "Gruppi scaricati in $(( (SECONDS - INIZIO) / 60 )) min $(( (SECONDS - INIZIO) % 60 )) s"

# le copie tornano nel principale (se la riunione fallisce il principale resta com'era)
if ! python -m basket.unisci_dati unisci; then
  RC=1
  echo "::error::Le copie dei gruppi non si sono riunite: dati di questo giro non salvati"
fi

# ---------------------------------------------------------------- dopo, sul database principale

# Foto dalle rose dei siti delle leghe (femminile, Israele) per chi non le ha ancora: con gli
# aggiornamenti completi e su richiesta (campionati = foto)
if [ "$MODO" = "completo" ] || [[ ",$CAMPIONATI," == *,foto,* ]]; then
  python -m basket.foto_rose || RC=1
fi
# Solo su richiesta (campionati = foto): anagrafica e foto dei giocatori di Serie A e delle
# giocatrici già importate che non le hanno ancora (le partite nuove le salvano da sole)
if [[ ",$CAMPIONATI," == *,foto,* ]]; then
  python -m basket.lba --foto || RC=1
  for S in ${STAGIONI//,/ }; do python -m basket.lbf --foto --stagione "$S" || RC=1; done
  if [ -z "$STAGIONI" ]; then python -m basket.lbf --foto || RC=1; fi
fi
# Solo su richiesta (campionati = lba_nomi): riscrive i nomi della Serie A già salvati con le
# maiuscole della cronaca (es. McGruder, Della Valle)
if [[ ",$CAMPIONATI," == *,lba_nomi,* ]]; then
  for S in ${STAGIONI//,/ }; do python -m basket.lba --nomi --stagione "$S" || RC=1; done
  if [ -z "$STAGIONI" ]; then python -m basket.lba --nomi || RC=1; fi
fi
exit $RC
