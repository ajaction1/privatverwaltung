#!/bin/bash
# Sicherung der Privaten Verwaltung einrichten (einmalig, nach privat-installieren.sh und ct-wireguard.sh):
#   ssh -t root@192.168.1.54 "bash /root/privat-update/server/privat-sicherung-einrichten.sh"
# Nur den VPS-Schlüssel erzeugen und ausgeben (ohne Passwort, ohne Rückfrage):
#   ssh root@192.168.1.54 "bash /root/privat-update/server/privat-sicherung-einrichten.sh schluessel"
# Auf dem VPS muss einmal vps-sicherungsziel.sh mit diesem Schlüssel laufen.
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }

SRC=/root/privat-update/server
G=/srv/privat/geheim
VPS=10.88.0.1
LOKAL_REPO=/srv/privat/sicherungen/restic
EXTERN_REPO=sftp:privatsicherung@$VPS:/repo
abbruch() { echo "ABBRUCH: $*"; exit 1; }

mountpoint -q /srv/privat || abbruch "/srv/privat ist nicht eingehängt."
[ -f /opt/privatverwaltung/app.py ] || abbruch "Erst privat-installieren.sh ausführen."

echo "== restic installieren"
command -v restic >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq restic >/dev/null
restic version

install -d -m 700 "$G"
echo "== Schlüssel für den VPS"
[ -f "$G/vps_sicherung" ] || ssh-keygen -q -t ed25519 -N "" -C "privatsicherung@privat-ct" -f "$G/vps_sicherung"
chmod 600 "$G/vps_sicherung"
if [ "${1:-}" = schluessel ]; then
  cat "$G/vps_sicherung.pub"
  exit 0
fi
[ -t 0 ] || abbruch "Bitte mit  ssh -t  starten – das Sicherungs-Passwort wird nur dir im Terminal angezeigt."
echo "== Passwort für die Sicherungen"
[ -f "$G/restic-passwort" ] || (umask 077; head -c 32 /dev/urandom | base64 > "$G/restic-passwort")
chmod 600 "$G"/*
export RESTIC_PASSWORD_FILE=$G/restic-passwort

echo "== VPS-Schlüssel merken"
ssh-keyscan -T 10 -t ed25519 "$VPS" 2>/dev/null > "$G/known_hosts"
[ -s "$G/known_hosts" ] || abbruch "Der VPS ($VPS) antwortet nicht per SSH durch den Tunnel (ct-wireguard.sh gelaufen?)."
ssh-keygen -lf "$G/known_hosts"
SFTP_CMD="ssh -i $G/vps_sicherung -o UserKnownHostsFile=$G/known_hosts -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=20 privatsicherung@$VPS -s sftp"
echo "pwd" | sftp -b - -i "$G/vps_sicherung" -o UserKnownHostsFile="$G/known_hosts" -o BatchMode=yes \
  privatsicherung@"$VPS" >/dev/null || abbruch "SFTP-Anmeldung am VPS klappt nicht (vps-sicherungsziel.sh mit dem Schlüssel gelaufen?)."

echo "== Sicherungsablagen anlegen"
restic -r "$LOKAL_REPO" cat config >/dev/null 2>&1 || restic -r "$LOKAL_REPO" init
restic -r "$EXTERN_REPO" -o sftp.command="$SFTP_CMD" cat config >/dev/null 2>&1 \
  || restic -r "$EXTERN_REPO" -o sftp.command="$SFTP_CMD" init

echo
echo "########################################################################"
echo "#  PASSWORT DER SICHERUNGEN – jetzt offline aufschreiben,               #"
echo "#  NUR für dich, NICHT beim Verein hinterlegen. Ohne dieses Passwort    #"
echo "#  lässt sich die Sicherung auf dem VPS nicht wiederherstellen.         #"
echo "########################################################################"
echo
echo "      $(cat "$G/restic-passwort")"
echo
antwort=""
until [ "$antwort" = "notiert" ]; do read -r -p "Aufgeschrieben? Dann  notiert  eingeben: " antwort; done
clear 2>/dev/null || true

echo "== Sicherung als Dienst einrichten"
install -m 700 "$SRC/privat-sicherung.sh" /usr/local/sbin/privat-sicherung
install -m 644 "$SRC/privat-sicherung.service" "$SRC/privat-sicherung.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now privat-sicherung.timer

echo "== Erste Sicherung (kann ein paar Minuten dauern)"
if systemctl start privat-sicherung.service; then
  echo "Erste Sicherung erfolgreich."
else
  journalctl -u privat-sicherung -n 20 --no-pager -o cat
  abbruch "Die erste Sicherung ist fehlgeschlagen."
fi
restic -r "$LOKAL_REPO" snapshots --compact | tail -n 3
restic -r "$EXTERN_REPO" -o sftp.command="$SFTP_CMD" snapshots --compact | tail -n 3
systemctl list-timers privat-sicherung.timer --no-pager
