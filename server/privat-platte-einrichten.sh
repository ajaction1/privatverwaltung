#!/bin/bash
# Dritte Platte für die Private Verwaltung verschlüsseln (einmalig) – ausführen mit:
#   sudo bash ~/privat-update/server/privat-platte-einrichten.sh /dev/disk/by-id/<platte>
# Den Pfad liefert die Bestandsaufnahme (Abschnitt „Platten nach ID“).
# ACHTUNG: Alle Daten auf DIESER Platte werden gelöscht. Die Vereinsplatte und die SD-Karte
# werden vom Skript erkannt und abgelehnt.
true
set -eo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo ausführen."; exit 1; }

NAME=privat
MNT=/srv/privat
ts=$(date +%Y%m%d-%H%M%S)
abbruch() { echo "ABBRUCH: $*"; exit 1; }

[ -n "$1" ] || abbruch "Bitte den Pfad der Platte angeben, z. B. /dev/disk/by-id/usb-..."
[ -b "$1" ] || abbruch "$1 ist kein Laufwerk."
DEV=$(readlink -f "$1")

echo "== Prüfungen für $DEV"
[ "$(lsblk -dno TYPE "$DEV")" = "disk" ] || abbruch "$DEV ist kein ganzes Laufwerk (bitte die Platte, nicht eine Partition angeben)."
case "$DEV" in /dev/mmcblk*) abbruch "$DEV ist die SD-Karte." ;; esac
[ "$(findmnt -no SOURCE / | xargs -r readlink -f | xargs -r lsblk -no PKNAME 2>/dev/null)" != "$(basename "$DEV")" ] \
  || abbruch "Auf $DEV liegt das Betriebssystem."
if lsblk -nro MOUNTPOINTS "$DEV" | grep -q .; then abbruch "Auf $DEV ist etwas eingehängt."; fi
if lsblk -nro TYPE "$DEV" | grep -qE 'raid|crypt|lvm'; then abbruch "$DEV ist Teil eines RAID, LVM oder bereits verschlüsselt."; fi
for teil in "$DEV" $(lsblk -nrpo NAME "$DEV" | tail -n +2); do
  cryptsetup isLuks "$teil" 2>/dev/null && abbruch "$teil ist bereits verschlüsselt (LUKS) – vielleicht die Vereinsplatte?"
  if [ -n "$(ls /sys/class/block/"$(basename "$teil")"/holders/ 2>/dev/null)" ]; then
    abbruch "$teil wird gerade benutzt (z. B. RAID der Vereinsplatte)."
  fi
done
[ -e /dev/mapper/$NAME ] && abbruch "/dev/mapper/$NAME existiert schon – ist die Platte schon eingerichtet?"
grep -q "^/dev/mapper/$NAME " /etc/fstab && abbruch "In /etc/fstab steht schon ein Eintrag für $NAME."

if grep -qwm1 aes /proc/cpuinfo; then
  CIPHER=aes-xts-plain64; KEYSIZE=512
else
  modprobe adiantum 2>/dev/null || true
  cryptsetup benchmark -c xchacha12,aes-adiantum-plain64 -s 256 >/dev/null 2>&1 \
    || abbruch "Weder AES-Beschleunigung noch Adiantum verfügbar."
  CIPHER=xchacha12,aes-adiantum-plain64; KEYSIZE=256
fi
echo "Verschlüsselung: $CIPHER"
echo
lsblk -o NAME,SIZE,MODEL,SERIAL,FSTYPE,LABEL "$DEV"
echo
echo "ALLE Daten auf dieser Platte werden unwiderruflich gelöscht."
read -r -p "Zum Fortfahren genau  PLATTE LÖSCHEN  eingeben: " antwort
[ "$antwort" = "PLATTE LÖSCHEN" ] || { echo "Abgebrochen, nichts geändert."; exit 1; }

echo
echo "Du vergibst gleich eine PASSPHRASE für deine privaten Daten:"
echo "  - mindestens 5 zufällige Wörter oder 20 Zeichen,"
echo "  - NUR für dich: offline aufschreiben, NICHT beim Verein hinterlegen,"
echo "  - ohne sie sind die Daten auf dieser Platte verloren (die Sicherung auf dem VPS hat ein eigenes Passwort)."
echo

echo "== Alte Kennungen entfernen"
wipefs -a "$DEV" >/dev/null

echo "== Verschlüsseln (LUKS2) – Passphrase zweimal eingeben"
versuch=0
until cryptsetup luksFormat -q --type luks2 --label "$NAME" --cipher "$CIPHER" --key-size "$KEYSIZE" \
        --hash sha256 --pbkdf argon2id --pbkdf-memory 262144 --sector-size 4096 --verify-passphrase "$DEV"; do
  versuch=$((versuch + 1))
  [ "$versuch" -lt 3 ] || abbruch "Drei Fehlversuche."
  echo "Nicht geklappt (z. B. Eingaben unterschiedlich) – bitte noch einmal."
done
LUKS_UUID=$(cryptsetup luksUUID "$DEV")
echo "$LUKS_UUID" > /etc/privat-platte.uuid
cryptsetup luksHeaderBackup "$DEV" --header-backup-file "/root/privat-luks-header-$ts.img"
chmod 600 "/root/privat-luks-header-$ts.img"

echo "== Entsperren – Passphrase zur Kontrolle noch einmal eingeben"
cryptsetup open --tries 3 "/dev/disk/by-uuid/$LUKS_UUID" "$NAME"

echo "== Dateisystem anlegen"
mkfs.ext4 -q -L "$NAME" /dev/mapper/$NAME

echo "== Einhängen"
mkdir -p "$MNT"
mountpoint -q "$MNT" && abbruch "$MNT ist schon belegt."
[ -z "$(ls -A "$MNT")" ] || abbruch "$MNT ist nicht leer."
chattr +i "$MNT"   # ohne entsperrte Platte kann dort nichts auf die SD-Karte geschrieben werden
cp -a /etc/fstab "/etc/fstab.bak-$ts"
echo "/dev/mapper/$NAME  $MNT  ext4  defaults,noatime,noauto,nofail,x-systemd.device-timeout=1s  0  2" >> /etc/fstab
systemctl daemon-reload
mount "$MNT"
install -d -m 700 "$MNT/geheim" "$MNT/sicherungen"
df -h "$MNT"

echo
echo "Fertig. Die Platte ist verschlüsselt und unter $MNT eingehängt."
echo "Sicherung des LUKS-Kopfs: /root/privat-luks-header-$ts.img"
echo "Nächster Schritt:  sudo bash ~/privat-update/server/privat-installieren.sh"
