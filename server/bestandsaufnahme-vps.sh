#!/bin/bash
# Bestandsaufnahme VPS – NUR LESEN, ändert nichts.
# Ausführen als root:  bash bestandsaufnahme-vps.sh > bestandsaufnahme-vps.txt 2>&1
# Private Schlüssel werden herausgefiltert. Die Datei danach an Claude geben.
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root bzw. mit sudo ausführen."; exit 1; }
abschnitt() { echo; echo "===== $*"; }
abschnitt "System";        uname -a; grep -E '^(PRETTY_NAME|VERSION_CODENAME)=' /etc/os-release
abschnitt "Netz";          ip -brief addr
abschnitt "Weiterleitung"; sysctl net.ipv4.ip_forward net.ipv6.conf.all.forwarding
abschnitt "WireGuard-Konfiguration (ohne PrivateKey)"
for f in /etc/wireguard/*.conf; do echo "--- $f"; grep -viE '^\s*(privatekey|presharedkey)' "$f"; done
abschnitt "WireGuard Status"; wg show 2>/dev/null | grep -viE 'private key|preshared'
abschnitt "nftables";      nft list ruleset 2>/dev/null || echo "nft nicht vorhanden"
abschnitt "iptables";      iptables -S 2>/dev/null; iptables -t nat -S 2>/dev/null
abschnitt "ufw";           ufw status verbose 2>/dev/null || echo "ufw nicht vorhanden"
abschnitt "firewalld";     firewall-cmd --state 2>/dev/null || echo "firewalld nicht aktiv"
abschnitt "SSH";           sshd -T 2>/dev/null | grep -Ei '^(port|subsystem|permitrootlogin|passwordauthentication|allowusers|match|chrootdirectory|forcecommand) '
ls /etc/ssh/sshd_config.d/ 2>/dev/null
abschnitt "Ports";         ss -tulpn
abschnitt "Webserver";     systemctl is-active caddy nginx apache2 2>/dev/null
abschnitt "Platz";         df -h /
abschnitt "Pakete";        command -v qrencode restic || true
abschnitt "Fertig"
