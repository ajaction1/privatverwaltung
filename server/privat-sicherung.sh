#!/bin/bash
# Tägliche Sicherung der Privaten Verwaltung (läuft als root über privat-sicherung.timer).
# Von Hand:  sudo systemctl start privat-sicherung.service
# Test der Fehlermeldung:  sudo PRIVAT_EXTERN_REPO=sftp:privatsicherung@10.88.0.254:/repo bash /usr/local/sbin/privat-sicherung
set -uo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen."; exit 1; }

DATEN=/srv/privat/daten
G=/srv/privat/geheim
LOKAL_REPO=/srv/privat/sicherungen/restic
EXTERN_REPO="${PRIVAT_EXTERN_REPO:-sftp:privatsicherung@10.88.0.1:/repo}"
STATUS=$DATEN/status/sicherung.json
SCHNAPPSCHUSS=$DATEN/schnappschuss.db
export RESTIC_PASSWORD_FILE=$G/restic-passwort

mountpoint -q /srv/privat || { echo "Private Platte ist gesperrt – keine Sicherung."; exit 1; }

ziel=${EXTERN_REPO#sftp:}; ziel=${ziel%%:*}   # privatsicherung@10.88.0.1
SFTP_CMD="ssh -i $G/vps_sicherung -o UserKnownHostsFile=$G/known_hosts -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 $ziel -s sftp"
SICHERN=(backup "$DATEN" --tag privat --exclude "$DATEN/privat.db" --exclude "$DATEN/privat.db-wal"
         --exclude "$DATEN/privat.db-shm" --exclude "$DATEN/uploads" --exclude "$STATUS")
lokal_ok=false; extern_ok=false; meldungen=()

letzte_zeile() { tail -n 3 "$1" | tr '\n' ' ' | cut -c1-300; }
log=$(mktemp)

echo "== Schnappschuss der Datenbank"
if ! runuser -u privatv -- python3 /opt/privatverwaltung/app.py --daten "$DATEN" --schnappschuss "$SCHNAPPSCHUSS" >"$log" 2>&1; then
  meldungen+=("Schnappschuss fehlgeschlagen: $(letzte_zeile "$log")")
else
  echo "== Lokale Sicherung"
  if restic -r "$LOKAL_REPO" "${SICHERN[@]}" >"$log" 2>&1; then
    lokal_ok=true
    if [ "$(date +%u)" = 7 ]; then
      restic -r "$LOKAL_REPO" forget --keep-daily 14 --keep-weekly 8 --keep-monthly 24 --prune >>"$log" 2>&1 \
        || meldungen+=("Aufräumen lokal fehlgeschlagen: $(letzte_zeile "$log")")
    fi
  else
    meldungen+=("lokal: $(letzte_zeile "$log")")
  fi
  echo "== Sicherung außer Haus ($ziel)"
  if timeout 3h restic -r "$EXTERN_REPO" -o sftp.command="$SFTP_CMD" "${SICHERN[@]}" >"$log" 2>&1; then
    extern_ok=true
    if [ "$(date +%u)" = 7 ]; then
      timeout 3h restic -r "$EXTERN_REPO" -o sftp.command="$SFTP_CMD" forget --keep-daily 7 --keep-weekly 8 \
        --keep-monthly 24 --prune >>"$log" 2>&1 || meldungen+=("Aufräumen außer Haus fehlgeschlagen: $(letzte_zeile "$log")")
    fi
  else
    meldungen+=("VPS: $(letzte_zeile "$log")")
  fi
fi
rm -f "$log"

meldung="${meldungen[*]:-}"
python3 - "$STATUS" "$lokal_ok" "$extern_ok" "$meldung" <<'PY'
import json, os, sys
from datetime import datetime
pfad, lokal, extern, meldung = sys.argv[1:5]
tmp = pfad + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump({"zeit": datetime.now().astimezone().isoformat(timespec="seconds"), "lokal_ok": lokal == "true",
               "extern_ok": extern == "true", "meldung": meldung}, f, ensure_ascii=False)
os.replace(tmp, pfad)
PY
chown privatv:privatv "$STATUS"
echo "Lokal: $lokal_ok · Außer Haus: $extern_ok ${meldung:+· $meldung}"
[ "$lokal_ok" = true ] && [ "$extern_ok" = true ]
