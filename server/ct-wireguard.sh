#!/bin/bash
# Container „privat“: WireGuard-Tunnel zum VPS – NUR für die Sicherung außer Haus (einmalig).
#   ssh root@192.168.1.54 "bash /root/privat-update/server/ct-wireguard.sh"
# Gibt am Ende den öffentlichen Schlüssel aus; der muss auf dem VPS als Peer 10.88.0.7/32 eingetragen werden.
# Über den Tunnel kommt nichts herein (nur Antworten auf eigene Verbindungen).
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }

ADRESSE=10.88.0.7/32
VPS_SCHLUESSEL=s9cbGSJ27tlTkI8+jju+IKl62FEwcgb2t+xVvfhz2WA=
VPS_ENDPUNKT=31.70.86.83:51820
D=/etc/wireguard

command -v wg >/dev/null || { echo "ABBRUCH: wireguard-tools fehlt."; exit 1; }
install -d -m 700 "$D"
[ -f "$D/privat.key" ] || (umask 077; wg genkey > "$D/privat.key")

cat > "$D/wgschutz.nft" <<'EOT'
# Über den Tunnel kommt nichts herein – er dient nur der Sicherung auf den VPS
table inet wgschutz {
  chain input {
    type filter hook input priority 0; policy accept;
    iifname "wg0" ct state established,related accept
    iifname "wg0" drop
  }
}
EOT
chmod 644 "$D/wgschutz.nft"

(umask 077; cat > "$D/wg0.conf" <<EOT
# Tunnel zum VPS nur für die Sicherung der Privaten Verwaltung
[Interface]
Address = $ADRESSE
PostUp = wg set %i private-key $D/privat.key; nft -f $D/wgschutz.nft
PostDown = nft delete table inet wgschutz

[Peer]
# VPS (Sicherungsziel 10.88.0.1)
PublicKey = $VPS_SCHLUESSEL
Endpoint = $VPS_ENDPUNKT
AllowedIPs = 10.88.0.1/32
PersistentKeepalive = 25
EOT
)
systemctl enable wg-quick@wg0 >/dev/null 2>&1
systemctl restart wg-quick@wg0
echo "Öffentlicher Schlüssel (für den VPS):"
wg pubkey < "$D/privat.key"
