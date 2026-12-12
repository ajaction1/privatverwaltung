#!/bin/bash
# Private Verwaltung im Container „privat“ installieren (einmalig, nach pve-container-anlegen.sh):
#   ssh -t root@192.168.1.54 "bash /root/privat-update/server/privat-installieren.sh"
# Vorher vom PC kopieren:  scp -r privatverwaltung/app privatverwaltung/server root@192.168.1.54:/root/privat-update/
# Ohne Terminal (ssh ohne -t) wird das App-Passwort übersprungen; dann später:  privatverwaltung-passwort
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }

SRC=/root/privat-update
DST=/opt/privatverwaltung
DATEN=/srv/privat/daten
ts=$(date +%Y%m%d-%H%M%S)
abbruch() { echo "ABBRUCH: $*"; exit 1; }

echo "== Prüfungen"
mountpoint -q /srv/privat || abbruch "/srv/privat ist nicht eingehängt (Datenbereich mp0 des Containers fehlt)."
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || abbruch "Python 3.11 oder neuer nötig."
[ -f "$SRC/app/app.py" ] || abbruch "$SRC/app/app.py fehlt – bitte zuerst vom PC kopieren."
python3 -c 'import ast, sys
for f in sys.argv[1:]:
    ast.parse(open(f, encoding="utf-8").read(), f)' "$SRC"/app/app.py "$SRC"/app/pv/*.py

echo "== Systembenutzer privatv"
id privatv >/dev/null 2>&1 || useradd --system --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin privatv

echo "== Programm nach $DST"
rm -rf "$DST.neu"
install -d -m 755 "$DST.neu"
cp -r "$SRC/app/app.py" "$SRC/app/pv" "$SRC/app/static" "$DST.neu/"
find "$DST.neu" -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root "$DST.neu"
find "$DST.neu" -type d -exec chmod 755 {} +
find "$DST.neu" -type f -exec chmod 644 {} +
[ -d "$DST" ] && mv "$DST" "$DST.bak-$ts"
mv "$DST.neu" "$DST"

echo "== Ordner im Datenbereich"
install -d -o privatv -g privatv -m 700 "$DATEN"
install -d -o root -g root -m 700 /srv/privat/geheim /srv/privat/sicherungen

echo "== Dienst und Passwort-Befehl"
install -m 644 "$SRC/server/privatverwaltung.service" /etc/systemd/system/privatverwaltung.service
cat > /usr/local/sbin/privatverwaltung-passwort <<'EOT'
#!/bin/bash
# Passwort der Privaten Verwaltung setzen (z. B. wenn vergessen):  ssh -t root@192.168.1.54 privatverwaltung-passwort
exec runuser -u privatv -- python3 /opt/privatverwaltung/app.py --daten /srv/privat/daten --passwort-setzen
EOT
chmod 755 /usr/local/sbin/privatverwaltung-passwort
systemctl daemon-reload
systemctl enable privatverwaltung >/dev/null 2>&1

echo "== Passwort für die App"
hat_passwort() {
  [ -f "$DATEN/privat.db" ] && runuser -u privatv -- python3 -c '
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
sys.exit(0 if c.execute("SELECT 1 FROM einstellungen WHERE schluessel=?", ("passwort_hash",)).fetchone() else 1)' \
    "$DATEN/privat.db" 2>/dev/null
}
if hat_passwort; then
  echo "Passwort ist schon gesetzt (ändern geht in der App unter Einstellungen)."
elif [ ! -t 0 ]; then
  echo "Kein Terminal – Passwort jetzt setzen mit:  ssh -t root@192.168.1.54 privatverwaltung-passwort"
else
  until runuser -u privatv -- python3 "$DST/app.py" --daten "$DATEN" --passwort-setzen; do
    echo "Bitte noch einmal."
  done
fi

echo "== Starten"
systemctl restart privatverwaltung
sleep 4
if systemctl is-active --quiet privatverwaltung; then
  echo "Läuft. Im Heimnetz:  http://192.168.1.54:8090"
  rm -rf "$DST".bak-*
else
  journalctl -u privatverwaltung -n 20 --no-pager -o cat
  abbruch "Der Dienst startet nicht."
fi
echo
echo "Nächster Schritt: Sicherung –  ssh -t root@192.168.1.54 \"bash /root/privat-update/server/privat-sicherung-einrichten.sh\""
