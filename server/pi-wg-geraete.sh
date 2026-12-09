#!/bin/bash
# Pi: Antworten an die eigenen VPN-Geräte durch den Tunnel zum VPS schicken – ausführen mit:
#   sudo bash ~/privat-update/server/pi-wg-geraete.sh 10.88.0.10 10.88.0.11
# Erweitert nur die AllowedIPs des VPS-Peers. Der Tunnel der Vereins-App bleibt bestehen.
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen."; exit 1; }
WG=wg0
CONF=/etc/wireguard/$WG.conf
VPS_TUNNEL_IP=10.88.0.1
ts=$(date +%Y%m%d-%H%M%S)
abbruch() { echo "ABBRUCH: $*"; exit 1; }

[ $# -ge 1 ] || abbruch "Bitte die VPN-Adressen der Geräte angeben, z. B. 10.88.0.10 10.88.0.11"
for ip in "$@"; do [[ "$ip" =~ ^10\.88\.0\.[0-9]{1,3}$ ]] || abbruch "Ungültige Adresse: $ip"; done
[ -f "$CONF" ] || abbruch "$CONF fehlt."
[ "$(grep -c '^\[Peer\]' "$CONF")" = 1 ] || abbruch "In $CONF steht nicht genau ein Peer – bitte Claude fragen."
grep -q '^AllowedIPs' "$CONF" || abbruch "Keine AllowedIPs-Zeile in $CONF."
ping -c 2 -W 2 "$VPS_TUNNEL_IP" >/dev/null || abbruch "Der Tunnel zum VPS geht schon vorher nicht."

alt=$(sed -n 's/^AllowedIPs *= *//p' "$CONF")
neu="$alt"
for ip in "$@"; do
  case ",${neu// /}," in *",$ip/32,"*) ;; *) neu="$neu, $ip/32" ;; esac
done
if [ "$neu" = "$alt" ]; then echo "Schon eingetragen: $alt"; exit 0; fi
echo "AllowedIPs alt: $alt"
echo "AllowedIPs neu: $neu"

cp -a "$CONF" "$CONF.bak-$ts"
ruecknahme() {
  cp -a "$CONF.bak-$ts" "$CONF"
  wg syncconf "$WG" <(wg-quick strip "$WG")
  for ip in "$@"; do ip route del "$ip/32" dev "$WG" 2>/dev/null || true; done
  echo "Alter Zustand wiederhergestellt."
}
sed -i "s|^AllowedIPs *= *.*|AllowedIPs = $neu|" "$CONF"
wg syncconf "$WG" <(wg-quick strip "$WG")
for ip in "$@"; do ip route replace "$ip/32" dev "$WG"; done

if ! ping -c 3 -W 2 "$VPS_TUNNEL_IP" >/dev/null; then
  ruecknahme "$@"; abbruch "Tunnel zum VPS nach der Änderung gestört."
fi
echo "Tunnel zum VPS läuft. Bitte https://server.ajaction.cloud im Browser prüfen."
if ! read -r -t 180 -p "Funktioniert die Vereins-App? Dann innerhalb von 3 Minuten  ja  eingeben: " antwort || [ "$antwort" != "ja" ]; then
  echo; ruecknahme "$@"; exit 1
fi
rm -f "$CONF.bak-$ts"
echo "Fertig. Mit aktivem VPN auf dem Gerät:  http://$(ip -4 -o addr show "$WG" | awk '{print $4}' | cut -d/ -f1):8090"
