#!/bin/bash
# Bestandsaufnahme ServerPi – NUR LESEN, ändert nichts.
# Ausführen mit:  sudo bash ~/privat-update/server/bestandsaufnahme-pi.sh > ~/bestandsaufnahme-pi.txt 2>&1
# Private Schlüssel werden herausgefiltert. Die Datei danach an Claude geben.
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen."; exit 1; }
abschnitt() { echo; echo "===== $*"; }
abschnitt "System";        uname -a; cat /etc/os-release | grep -E '^(PRETTY_NAME|VERSION_CODENAME)='
abschnitt "Python";        python3 --version
abschnitt "Modell";        tr -d '\0' < /proc/device-tree/model 2>/dev/null; echo
abschnitt "CPU-Merkmale (aes?)"; grep -m1 -iE '^(features|flags)' /proc/cpuinfo
abschnitt "Speicher";      free -h
abschnitt "Platten";       lsblk -o NAME,SIZE,MODEL,SERIAL,TYPE,FSTYPE,LABEL,MOUNTPOINTS
abschnitt "Platten nach ID"; ls -l /dev/disk/by-id/ | grep -v -- '-part' | awk '{print $9, $10, $11}'
abschnitt "RAID";          cat /proc/mdstat 2>/dev/null
abschnitt "fstab";         cat /etc/fstab
abschnitt "Stromversorgung (0x0 = ok)"; vcgencmd get_throttled 2>/dev/null || echo "vcgencmd nicht vorhanden"
abschnitt "Netz";          ip -brief addr
abschnitt "WireGuard-Konfiguration (ohne PrivateKey)"
for f in /etc/wireguard/*.conf; do echo "--- $f"; grep -viE '^\s*(privatekey|presharedkey)' "$f"; done
abschnitt "WireGuard Status"; wg show 2>/dev/null | grep -viE 'private key|preshared'
abschnitt "Firewall";      nft list ruleset
abschnitt "Dienste";       systemctl list-units --type=service --state=running --no-pager --plain | grep -vE '^\s*$' | head -50
abschnitt "Timer";         systemctl list-timers --no-pager | head -30
abschnitt "Ports";         ss -tulpn
abschnitt "restic";        apt-cache policy restic | head -3
abschnitt "Was sichert der Verein? (nur lesen)"
for u in mv-sicherung.service mv-offsite.service; do
  systemctl cat "$u" 2>/dev/null | grep -E '^(ExecStart|ReadWritePaths|ReadOnlyPaths)='
  for skript in $(systemctl cat "$u" 2>/dev/null | sed -n 's/^ExecStart=[-@+!]*//p' | grep -oE '/[^ ]+'); do
    [ -f "$skript" ] && file -b "$skript" | grep -q text && {
      echo "--- $skript (Pfade)"; grep -nE '(/srv|/home|/opt|/root|rsync|restic|tar |borg)' "$skript"         | grep -viE 'passw|token|key=|secret' | head -30; }
  done
done
abschnitt "hdd-entsperren"; ls -l /usr/local/sbin/hdd-entsperren 2>/dev/null
abschnitt "Fertig"
