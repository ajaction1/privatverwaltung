#!/bin/bash
# VPS: Ablageort für die verschlüsselte Sicherung der Privaten Verwaltung – als root ausführen:
#   bash vps-sicherungsziel.sh 'ssh-ed25519 AAAA... privatsicherung@privat-ct'
# Den Schlüssel gibt  privat-sicherung-einrichten.sh schluessel  im Container „privat“ aus.
# Der Benutzer „privatsicherung“ kann NUR per SFTP in /srv/privatsicherung/repo schreiben,
# nur von der Tunnel-Adresse des Containers aus, ohne Shell und ohne Weiterleitungen.
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte als root ausführen."; exit 1; }

PI_TUNNEL_IP="${PI_TUNNEL_IP:-10.88.0.7}"   # Tunnel-Adresse des Containers „privat“ (ct-wireguard.sh)
NUTZER=privatsicherung
WURZEL=/srv/privatsicherung
SCHLUESSEL=/etc/ssh/privatsicherung_authorized_keys
ts=$(date +%Y%m%d-%H%M%S)
abbruch() { echo "ABBRUCH: $*"; exit 1; }

[[ "$1" == ssh-ed25519\ * ]] || abbruch "Bitte den öffentlichen Schlüssel des Containers (beginnt mit ssh-ed25519) als Argument angeben."

echo "== Benutzer und Ordner"
id "$NUTZER" >/dev/null 2>&1 || useradd --system --home-dir "$WURZEL" --no-create-home --shell /usr/sbin/nologin "$NUTZER"
install -d -o root -g root -m 755 "$WURZEL"            # Chroot-Wurzel muss root gehören
install -d -o "$NUTZER" -g "$NUTZER" -m 700 "$WURZEL/repo"

echo "== Schlüssel (nur von $PI_TUNNEL_IP)"
echo "from=\"$PI_TUNNEL_IP\",restrict $1" > "$SCHLUESSEL"
chown root:root "$SCHLUESSEL"; chmod 644 "$SCHLUESSEL"

echo "== SSH-Einstellungen (eigene Datei)"
CONF=/etc/ssh/sshd_config.d/40-privatsicherung.conf
grep -qiE '^\s*Include\s+/etc/ssh/sshd_config\.d/\*\.conf' /etc/ssh/sshd_config   || abbruch "/etc/ssh/sshd_config bindet sshd_config.d nicht ein – bitte Claude fragen."
[ -f "$CONF" ] && cp -a "$CONF" "/root/40-privatsicherung.conf.bak-$ts"
cat > "$CONF" <<EOT
# Private Verwaltung: nur SFTP-Ablage für Sicherungen vom Container „privat“
Match User $NUTZER
    AuthorizedKeysFile $SCHLUESSEL
    ChrootDirectory $WURZEL
    ForceCommand internal-sftp -d /repo
    AllowTcpForwarding no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTTY no
    PermitTunnel no
    PasswordAuthentication no
    KbdInteractiveAuthentication no
EOT
chmod 644 "$CONF"
if ! sshd -t; then
  rm -f "$CONF"
  abbruch "SSH-Konfiguration ungültig – Datei wieder entfernt, nichts geändert."
fi
# Ausgabe erst einsammeln: grep -q beendet die Pipe sonst früh, und pipefail meldet das als Fehler
wirksam=$(sshd -T -C "user=$NUTZER,host=privat,addr=$PI_TUNNEL_IP")
grep -qi '^forcecommand internal-sftp' <<<"$wirksam" \
  || abbruch "Prüfung fehlgeschlagen: ForceCommand greift nicht für $NUTZER."
if grep -qi '^forcecommand internal-sftp' <<<"$(sshd -T -C "user=root,host=x,addr=203.0.113.9")"; then
  abbruch "Prüfung fehlgeschlagen: Die Einschränkung würde auch für root gelten."
fi
systemctl reload ssh 2>/dev/null || systemctl reload sshd

echo
echo "Fertig. Der Container kann jetzt als $NUTZER per SFTP nach $WURZEL/repo sichern – sonst nichts."
