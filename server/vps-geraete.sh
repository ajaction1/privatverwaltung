#!/bin/bash
# VPS: eigenes Gerät (Handy, Laptop) für den Zugriff auf die Private Verwaltung anlegen – als root:
#   bash vps-geraete.sh handy 10.88.0.10
#   bash vps-geraete.sh laptop 10.88.0.11
# Das Gerät darf durch den Tunnel NUR den Pi auf Port 8090 erreichen, sonst nichts.
# Es wird nichts nach außen freigegeben (keine Portweiterleitung).
# Danach auf dem Pi:  sudo bash ~/privat-update/server/pi-wg-geraete.sh 10.88.0.10 10.88.0.11
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }

PI_TUNNEL_IP="${PI_TUNNEL_IP:-10.88.0.2}"       # aus der Bestandsaufnahme
VPS_ADRESSE="${VPS_ADRESSE:-31.70.86.83}"
WG=wg0
CONF=/etc/wireguard/$WG.conf
REGELN=/etc/privat-vpn.nft
ts=$(date +%Y%m%d-%H%M%S)
abbruch() { echo "ABBRUCH: $*"; exit 1; }

NAME="$1"; IP="$2"
[[ "$NAME" =~ ^[a-z0-9-]{1,20}$ ]] || abbruch "Gerätename fehlt oder ungültig (nur a-z, 0-9, -), z. B. handy"
[[ "$IP" =~ ^10\.88\.0\.([0-9]{1,3})$ ]] && [ "${BASH_REMATCH[1]}" -ge 3 ] && [ "${BASH_REMATCH[1]}" -le 254 ] \
  || abbruch "VPN-Adresse fehlt oder ungültig, z. B. 10.88.0.10"
[ "$IP" != "$PI_TUNNEL_IP" ] || abbruch "$IP ist die Adresse des Pi."
for p in wg wg-quick nft; do command -v $p >/dev/null || abbruch "$p fehlt."; done
command -v qrencode >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq qrencode >/dev/null
wg show "$WG" >/dev/null 2>&1 || abbruch "WireGuard-Schnittstelle $WG läuft nicht."
[ -f "$CONF" ] || abbruch "$CONF fehlt."
grep -q "^# geraet: $NAME\$" "$CONF" && abbruch "Ein Gerät namens $NAME gibt es schon."
wg show "$WG" allowed-ips | grep -qw "$IP/32" && abbruch "$IP ist schon vergeben."
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then UFW=1; else UFW=0; fi
if [ "$UFW" = 0 ] && iptables -S FORWARD 2>/dev/null | grep -q '^-P FORWARD DROP'; then
  abbruch "Die Firewall des VPS verwirft weitergeleitete Pakete (iptables). Bitte Claude die Bestandsaufnahme geben."
fi

echo "== Schlüssel für $NAME (bleiben auf dem VPS)"
umask 077
PRIV=$(wg genkey); PUB=$(echo "$PRIV" | wg pubkey); PSK=$(wg genpsk)
VPS_PUB=$(wg show "$WG" public-key); PORT=$(wg show "$WG" listen-port)

echo "== Sicherheitskopien"
cp -a "$CONF" "$CONF.bak-$ts"
[ -f "$REGELN" ] && cp -a "$REGELN" "$REGELN.bak-$ts"
SYSCTL_ALT=$(sysctl -n net.ipv4.ip_forward)

ruecknahme() {
  echo "== Rücknahme"
  cp -a "$CONF.bak-$ts" "$CONF"
  wg syncconf "$WG" <(wg-quick strip "$WG")
  if [ -f "$REGELN.bak-$ts" ]; then cp -a "$REGELN.bak-$ts" "$REGELN"; nft -f "$REGELN"
  else nft delete table inet privat_vpn 2>/dev/null || true; rm -f "$REGELN"; fi
  [ "$UFW" = 1 ] && ufw route delete allow in on "$WG" out on "$WG" from "$IP" to "$PI_TUNNEL_IP" port 8090 proto tcp >/dev/null 2>&1 || true
  sysctl -qw net.ipv4.ip_forward="$SYSCTL_ALT"
  [ "$SYSCTL_ALT" = 1 ] || rm -f /etc/sysctl.d/90-privat-vpn.conf
  rm -f "/root/wg-$NAME.conf"
  echo "Alter Zustand wiederhergestellt."
}

echo "== Peer eintragen"
cat >> "$CONF" <<EOT

# geraet: $NAME
[Peer]
PublicKey = $PUB
PresharedKey = $PSK
AllowedIPs = $IP/32
EOT
wg syncconf "$WG" <(wg-quick strip "$WG")

echo "== Weiterleitung nur Gerät -> Pi:8090"
GERAETE=$(grep -A4 '^# geraet: ' "$CONF" | sed -n 's/^AllowedIPs = \(10\.88\.0\.[0-9]*\)\/32$/\1/p' | paste -sd, -)
cat > "$REGELN" <<EOT
# Private Verwaltung: Weiterleitung im WireGuard-Tunnel (erzeugt von vps-geraete.sh)
table inet privat_vpn {}
delete table inet privat_vpn
table inet privat_vpn {
	set geraete { type ipv4_addr; elements = { $GERAETE } }
	chain forward {
		type filter hook forward priority -10; policy accept;
		iifname "$WG" oifname "$WG" ct state established,related accept
		iifname "$WG" oifname "$WG" ip saddr @geraete ip daddr $PI_TUNNEL_IP tcp dport 8090 ct state new accept
		iifname "$WG" drop
		oifname "$WG" drop
	}
}
EOT
nft -c -f "$REGELN" || { ruecknahme; abbruch "Regeln fehlerhaft."; }
nft -f "$REGELN"
cat > /etc/systemd/system/privat-vpn-regeln.service <<EOT
[Unit]
Description=Weiterleitungsregeln für die Private Verwaltung (WireGuard)
After=network-pre.target
Before=wg-quick@$WG.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f $REGELN

[Install]
WantedBy=multi-user.target
EOT
systemctl daemon-reload
systemctl enable -q privat-vpn-regeln.service
echo "net.ipv4.ip_forward = 1" > /etc/sysctl.d/90-privat-vpn.conf
sysctl -qw net.ipv4.ip_forward=1
if [ "$UFW" = 1 ]; then
  ufw route allow in on "$WG" out on "$WG" from "$IP" to "$PI_TUNNEL_IP" port 8090 proto tcp >/dev/null
fi

echo "== Konfiguration für $NAME"
cat > "/root/wg-$NAME.conf" <<EOT
[Interface]
PrivateKey = $PRIV
Address = $IP/32

[Peer]
PublicKey = $VPS_PUB
PresharedKey = $PSK
Endpoint = $VPS_ADRESSE:$PORT
AllowedIPs = $PI_TUNNEL_IP/32
PersistentKeepalive = 25
EOT
chmod 600 "/root/wg-$NAME.conf"
unset PRIV PSK

echo
echo "Prüfung: Läuft die Vereins-App noch? Bitte https://server.ajaction.cloud im Browser öffnen."
if ! read -r -t 180 -p "Funktioniert sie? Dann innerhalb von 3 Minuten  ja  eingeben: " antwort || [ "$antwort" != "ja" ]; then
  echo; ruecknahme; exit 1
fi
rm -f "$CONF.bak-$ts" "$REGELN.bak-$ts"

echo
echo "QR-Code für die WireGuard-App (Handy: „+“ → „QR-Code scannen“):"
qrencode -t ansiutf8 < "/root/wg-$NAME.conf"
echo
echo "Für den Laptop: Inhalt von /root/wg-$NAME.conf in der WireGuard-App als Tunnel einfügen."
echo "Adresse der App unterwegs:  http://$PI_TUNNEL_IP:8090"
echo "Fehlt noch auf dem Pi:  sudo bash ~/privat-update/server/pi-wg-geraete.sh $GERAETE" | tr ',' ' '
