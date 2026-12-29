#!/bin/bash
# https fürs Heimnetz: Caddy vor der App, Zertifikat von Let's Encrypt über die IONOS-DNS-API.
# Die Adresse privat.ajaction.cloud zeigt auf 192.168.1.54 und ist damit nur im Heimnetz erreichbar.
#
# Im Container „privat“ (Proxmox: pct enter 104):
#   cd /root/privat-update && git pull && bash server/privat-https.sh
# Fragt einmalig nach dem IONOS-API-Schlüssel (Form: präfix.geheimnis) und speichert ihn nur
# im Container in /etc/caddy/ionos.env (nur root lesbar).
# Zusätzlich auf dem Proxmox-Host Port 443 freigeben (siehe ANLEITUNG.md „https im Heimnetz“).
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }
DOMAIN=${DOMAIN:-privat.ajaction.cloud}

command -v curl >/dev/null || { echo "== curl installieren"; apt-get update -qq && apt-get install -y -qq curl ca-certificates >/dev/null; }

echo "== Caddy mit IONOS-DNS-Modul holen"
tmp=$(mktemp)
curl -fsSL "https://caddyserver.com/api/download?os=linux&arch=amd64&p=github.com%2Fcaddy-dns%2Fionos" -o "$tmp"
chmod 755 "$tmp"
"$tmp" list-modules | grep -q '^dns.providers.ionos$' || { echo "ABBRUCH: Download enthält das IONOS-Modul nicht."; exit 1; }
install -m 755 "$tmp" /usr/local/bin/caddy; rm -f "$tmp"
/usr/local/bin/caddy version

echo "== Benutzer und Ordner"
id caddy >/dev/null 2>&1 || useradd --system --home /var/lib/caddy --create-home --shell /usr/sbin/nologin caddy
install -d -m 755 /etc/caddy

if [ ! -s /etc/caddy/ionos.env ]; then
  read -rsp "IONOS-API-Schlüssel (präfix.geheimnis, Eingabe bleibt unsichtbar): " key; echo
  [[ "$key" == *.* ]] || { echo "ABBRUCH: Der Schlüssel muss die Form präfix.geheimnis haben."; exit 1; }
  umask 077; printf 'IONOS_API_TOKEN=%s\n' "$key" > /etc/caddy/ionos.env; umask 022
fi
chown root:root /etc/caddy/ionos.env; chmod 600 /etc/caddy/ionos.env

cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
	tls {
		dns ionos {env.IONOS_API_TOKEN}
		resolvers 1.1.1.1
	}
	reverse_proxy 127.0.0.1:8090
}
EOF

cat > /etc/systemd/system/caddy.service <<'EOF'
[Unit]
Description=Caddy (https für die Private Verwaltung)
After=network-online.target privatverwaltung.service
Wants=network-online.target

[Service]
User=caddy
Group=caddy
EnvironmentFile=/etc/caddy/ionos.env
ExecStart=/usr/local/bin/caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
ExecReload=/usr/local/bin/caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable caddy >/dev/null 2>&1
systemctl restart caddy

echo "== Warte auf das Zertifikat (bis zu 3 Minuten)"
for i in $(seq 1 36); do
  if curl -fsS --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/" -o /dev/null 2>/dev/null; then
    echo "Fertig: https://$DOMAIN läuft mit gültigem Zertifikat."; exit 0
  fi
  sleep 5
done
echo "Noch kein gültiges Zertifikat. Letzte Meldungen von Caddy:"
journalctl -u caddy -n 25 --no-pager -o cat
exit 1
