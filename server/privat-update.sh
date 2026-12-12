#!/bin/bash
# Update der Privaten Verwaltung im Container „privat“:
#   scp -r privatverwaltung/app privatverwaltung/server root@192.168.1.54:/root/privat-update/
#   ssh root@192.168.1.54 "bash /root/privat-update/server/privat-update.sh"
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }
src=/root/privat-update/app
dst=/opt/privatverwaltung
ts=$(date +%Y%m%d-%H%M%S)
mountpoint -q /srv/privat || { echo "ABBRUCH: /srv/privat ist nicht eingehängt."; exit 1; }
python3 -c 'import ast, sys
for f in sys.argv[1:]:
    ast.parse(open(f, encoding="utf-8").read(), f)' "$src"/app.py "$src"/pv/*.py
cp -a "$dst" "$dst.bak-$ts"
rm -rf "$dst/pv" "$dst/static"
cp -r "$src/app.py" "$src/pv" "$src/static" "$dst/"
find "$dst" -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root "$dst"
find "$dst" -type d -exec chmod 755 {} +
find "$dst" -type f -exec chmod 644 {} +
systemctl restart privatverwaltung
sleep 4
if systemctl is-active --quiet privatverwaltung; then
  echo "App läuft mit neuer Version (Sicherung: $dst.bak-$ts)."
  journalctl -u privatverwaltung -n 5 --no-pager -o cat
  ls -d "$dst".bak-* | head -n -3 | xargs -r rm -rf   # nur die letzten 3 Sicherungen behalten
else
  echo "FEHLER – stelle alte Version wieder her"
  rm -rf "$dst"; cp -a "$dst.bak-$ts" "$dst"
  systemctl restart privatverwaltung; exit 1
fi
