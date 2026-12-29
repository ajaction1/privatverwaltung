#!/bin/bash
# Proxmox-Host aj-hub-server: Container 104 „privat“ für die Private Verwaltung anlegen (einmalig).
#   scp privatverwaltung/server/pve-container-anlegen.sh root@192.168.1.50:/root/
#   ssh root@192.168.1.50 "PC_SCHLUESSEL='ssh-ed25519 AAAA… name' bash /root/pve-container-anlegen.sh"
# Ergebnis: Debian-13-Container (unprivilegiert) auf dem verschlüsselten local-zfs, Datenbereich
# /srv/privat als eigener ZFS-Bereich, Firewall nur aus dem Heimnetz, in der nächtlichen Sicherung.
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }

CTID=104
NAME=privat
IP=192.168.1.54
GW=192.168.1.1
VORLAGE=local:vztmpl/debian-13-standard_13.6-1_amd64.tar.zst
DATEN_GB=20
JOB=nacht-container
PC_SCHLUESSEL="${PC_SCHLUESSEL:?PC_SCHLUESSEL (öffentlicher SSH-Schlüssel des PCs) fehlt}"
abbruch() { echo "ABBRUCH: $*"; exit 1; }

echo "== Prüfungen"
pct status "$CTID" >/dev/null 2>&1 && abbruch "Container $CTID gibt es schon."
ping -c1 -W1 "$IP" >/dev/null 2>&1 && abbruch "$IP antwortet schon – Adresse belegt?"
[ "$(zfs get -H -o value keystatus rpool/data)" = available ] || abbruch "rpool/data ist nicht entsperrt."
[[ "$PC_SCHLUESSEL" == ssh-ed25519\ * ]] || abbruch "PC_SCHLUESSEL ist kein ssh-ed25519-Schlüssel."

echo "== Container anlegen"
schluessel=$(mktemp); echo "$PC_SCHLUESSEL" > "$schluessel"
pct create "$CTID" "$VORLAGE" --hostname "$NAME" --cores 1 --memory 1024 --swap 512 \
  --rootfs local-zfs:8 --mp0 "local-zfs:$DATEN_GB,mp=/srv/privat,backup=1" \
  --net0 "name=eth0,bridge=vmbr0,firewall=1,gw=$GW,ip=$IP/24" \
  --unprivileged 1 --features nesting=1 --onboot 1 --startup order=4 \
  --timezone Europe/Berlin --ssh-public-keys "$schluessel" \
  --description "Private Verwaltung (Verträge, Dokumente, Abrechnungen) – nur privat, keine Vereinsdaten"
rm -f "$schluessel"

echo "== Firewall (nur Heimnetz)"
cat > /etc/pve/firewall/$CTID.fw <<'EOT'
[OPTIONS]

enable: 1
policy_in: DROP
policy_out: ACCEPT

[RULES]

IN SSH(ACCEPT) -source +heimnetz -log nolog # SSH nur aus dem Heimnetz
IN ACCEPT -source +heimnetz -p tcp -dport 8090 -log nolog # Private Verwaltung
IN ACCEPT -source +heimnetz -p tcp -dport 443 -log nolog # https (Caddy, privat.ajaction.cloud)
IN Ping(ACCEPT) -source +heimnetz -log nolog
EOT

echo "== In die nächtliche Sicherung ($JOB)"
alt=$(pvesh get /cluster/backup/$JOB --output-format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["vmid"])')
case ",$alt," in *",$CTID,"*) ;; *) pvesh set /cluster/backup/$JOB --vmid "$alt,$CTID" ;; esac
pvesh get /cluster/backup/$JOB --output-format json | python3 -c 'import json,sys; print("Sicherung umfasst:", json.load(sys.stdin)["vmid"])'

echo "== Starten und Grundeinrichtung"
pct start "$CTID"
for i in $(seq 1 30); do pct exec "$CTID" -- ping -c1 -W1 deb.debian.org >/dev/null 2>&1 && break; sleep 2; done
pct exec "$CTID" -- bash -s <<'EOT'
set -e
export DEBIAN_FRONTEND=noninteractive
# Vorlage hat ssh.socket UND ssh.service aktiv -> „Cannot bind“ beim Neuladen
systemctl disable --now ssh.socket >/dev/null 2>&1 || true
systemctl enable --now ssh.service >/dev/null
passwd -l root >/dev/null
apt-get update -qq
apt-get full-upgrade -y -qq >/dev/null
apt-get install -y -qq python3 restic wireguard-tools nftables unattended-upgrades sqlite3 >/dev/null
cat > /etc/apt/apt.conf.d/52unattended-privat <<'EOF'
Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename},label=Debian";
        "origin=Debian,codename=${distro_codename},label=Debian-Security";
        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
};
Unattended-Upgrade::Automatic-Reboot "false";
EOF
echo unattended-upgrades unattended-upgrades/enable_auto_updates boolean true | debconf-set-selections
dpkg-reconfigure -f noninteractive unattended-upgrades
python3 --version; restic version | head -1
EOT

echo
echo "Fertig: Container $CTID „$NAME“ läuft unter $IP (SSH: root@$IP, nur mit dem PC-Schlüssel)."
pct config "$CTID" | grep -E '^(hostname|net0|mp0|rootfs|memory|onboot|startup)'
