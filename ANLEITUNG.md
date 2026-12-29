# Private Verwaltung – Anleitung

Die App läuft auf dem Proxmox-Server „aj-hub-server“ im eigenen Container **104 „privat“**
(192.168.1.54), Port 8090. Der Container ist vom Vereins-Container getrennt. Seine Daten liegen auf dem
verschlüsselten ZFS-Speicher des Servers (wie die Nextcloud): ausgebaute SSDs allein sind wertlos, nach
einem Neustart entsperrt der TPM-Chip alles automatisch.

- Zu Hause: https://privat.ajaction.cloud (als App installierbar), notfalls http://192.168.1.54:8090
- Unterwegs: **vorerst nicht** – die Proxmox-Firewall lässt Port 8090 nur aus dem Heimnetz (192.168.1.x) durch.

Alle Befehle mit `ssh` oder `scp` gibst du in PowerShell auf dem PC ein, im Ordner
`Server unter 192.168.178.110`. Am Container meldet sich nur der PC-Schlüssel als `root` an.

## Aufbau

| Teil | Wo |
|---|---|
| Programm | `/opt/privatverwaltung` (Dienst `privatverwaltung`, Benutzer `privatv`) |
| Daten | `/srv/privat/daten` – eigener ZFS-Bereich (20 GB, auf dem Host mit `pct resize 104 mp0 +10G` vergrößerbar) |
| Schlüssel und Passwort der Sicherung | `/srv/privat/geheim` (nur root) |
| Lokale Sicherung | `/srv/privat/sicherungen/restic` |
| Sicherung außer Haus | VPS, Benutzer `privatsicherung`, nur SFTP, nur von der Tunnel-Adresse 10.88.0.7 |
| Tunnel zum VPS | WireGuard `wg0` im Container, 10.88.0.7 – nur ausgehend, über den Tunnel kommt nichts herein |
| Nächtliche Proxmox-Sicherung | Job „nacht-container“ 02:30, ganzer Container samt Daten |

## Erste Einrichtung

Container, App, Tunnel und Sicherungsziel auf dem VPS hat Claude am 11.12.2026 eingerichtet
(`server/pve-container-anlegen.sh`, `privat-installieren.sh`, `ct-wireguard.sh`, `vps-sicherungsziel.sh`).
Zwei Schritte machst du selbst, weil dabei Passwörter entstehen, die nur du kennst:

1. **App-Passwort setzen** (mindestens 12 Zeichen):
   ```powershell
   ssh -t root@192.168.1.54 privatverwaltung-passwort
   ```
2. **Sicherung einrichten**. Am Ende zeigt das Skript das **Sicherungs-Passwort** einmal groß an:
   Schreib es offline auf und hinterlege es **nicht** beim Verein. Dann `notiert` eingeben.
   ```powershell
   ssh -t root@192.168.1.54 "bash /root/privat-update/server/privat-sicherung-einrichten.sh"
   ```

Danach http://192.168.1.54:8090 öffnen und anmelden. Unter **Einstellungen → Mailversand** trägst du
das GMX-Postfach für die Erinnerungen ein und schickst eine Test-Mail:

| Feld | Eintrag |
|---|---|
| SMTP-Server | `mail.gmx.net` (nicht `smtp.gmx.net`) |
| Port | 587 (STARTTLS) |
| Benutzer | die GMX-Adresse, vollständig |
| Passwort | Passwort des GMX-Postfachs (bei Zwei-Faktor-Anmeldung: anwendungsspezifisches Passwort) |
| Absender | dieselbe GMX-Adresse |
| Empfänger | die Adresse, an die die Erinnerungen gehen sollen |

Im GMX-Postfach muss unter **Einstellungen → POP3 & IMAP** „POP3 und IMAP Zugriff erlauben“
eingeschaltet sein, sonst lehnt GMX die Anmeldung ab („Authentication credentials invalid“).
Die Test-Mail landet beim ersten Mal womöglich im Spam-Ordner.

## Nach einem Neustart

Nichts zu tun: Der Server entsperrt den Speicher per TPM, der Container startet als vierter, App und
Tunnel starten von selbst. Eine verpasste Sicherung holt der Timer nach.

## Update einspielen

`/root/privat-update` im Container ist ein Git-Ordner (Lese-Schlüssel `~/.ssh/github_privat`,
bei GitHub als Deploy Key `privat-lxc` eingetragen). Ein Update holt den neuesten Stand von `main`:
```powershell
ssh root@192.168.1.54 "cd /root/privat-update && git pull && bash server/privat-update.sh"
```
Oder direkt im Container (Proxmox: `pct enter 104`):
```bash
cd /root/privat-update && git pull && bash server/privat-update.sh
```
Startet die neue Version nicht, stellt das Skript die alte automatisch wieder her.

## Sicherungen

- Die Sicherung läuft jeden Tag gegen 3:30 Uhr: in den Container (`/srv/privat/sicherungen`) und
  verschlüsselt auf den VPS. Ein Fehler steht als Warnung auf der Startseite der App.
- Zusätzlich sichert Proxmox den ganzen Container jede Nacht um 02:30 auf den Server (7 Tage, 4 Wochen).
  Diese Kopie liegt auf denselben SSDs – sie schützt vor Fehlbedienung, nicht vor dem Verlust des Servers.
- Von Hand starten: `ssh root@192.168.1.54 systemctl start privat-sicherung.service`
- Stände ansehen (im Container, `ssh root@192.168.1.54`):
  ```
  RESTIC_PASSWORD_FILE=/srv/privat/geheim/restic-passwort restic -r /srv/privat/sicherungen/restic snapshots
  ```

### Wiederherstellen

Im Container (`ssh root@192.168.1.54`):

1. App anhalten: `systemctl stop privatverwaltung`
2. Den Stand in einen Probeordner holen (lokal, oder vom VPS mit
   `-r sftp:privatsicherung@10.88.0.1:/repo -o sftp.command="ssh -i /srv/privat/geheim/vps_sicherung -o UserKnownHostsFile=/srv/privat/geheim/known_hosts privatsicherung@10.88.0.1 -s sftp"`):
   ```
   RESTIC_PASSWORD_FILE=/srv/privat/geheim/restic-passwort restic -r /srv/privat/sicherungen/restic restore latest --target /srv/privat/wiederherstellung
   ```
3. Im Probeordner liegt unter `srv/privat/daten/` alles. Die Datenbank heißt dort `schnappschuss.db`.
   Zurückkopieren:
   ```
   cd /srv/privat/wiederherstellung/srv/privat/daten
   cp schnappschuss.db /srv/privat/daten/privat.db
   rm -f /srv/privat/daten/privat.db-wal /srv/privat/daten/privat.db-shm
   cp -r dateien/. /srv/privat/daten/dateien/
   chown -R privatv:privatv /srv/privat/daten
   systemctl start privatverwaltung
   rm -rf /srv/privat/wiederherstellung
   ```

**Ist der Server ganz verloren**, liegt die Sicherung noch auf dem VPS. Zum Wiederherstellen brauchst du
das Sicherungs-Passwort, das du aufgeschrieben hast. Container, Tunnel und VPS-Schlüssel legt Claude
dann neu an.

## Später: Zugriff unterwegs (vorerst nicht eingerichtet)

Dafür bräuchte es wie bei der Nextcloud eine Weiterleitung auf dem VPS (Handy 10.88.0.3 → 192.168.1.54
Port 8090) und eine Freigabe im Tunnel des Containers. Einfach Claude Bescheid geben.

## Was nur du weißt

| Was | Wofür | Ohne geht … |
|---|---|---|
| Sicherungs-Passwort | Sicherung lesen und wiederherstellen | die VPS-Sicherung nicht mehr auf |
| App-Passwort | Anmeldung in der App | mit `ssh -t root@192.168.1.54 privatverwaltung-passwort` neu setzbar |
| Notfall-Schlüssel des Servers (ZFS) | Speicher entsperren, falls der TPM-Chip streikt | der verschlüsselte Speicher nicht mehr auf |

Diese Passwörter gehören **nicht** zum Verein, auch nicht in dessen Notfallunterlagen.

## https im Heimnetz

`privat.ajaction.cloud` hat bei IONOS einen A-Eintrag auf 192.168.1.54. Die Adresse funktioniert deshalb
nur im Heimnetz, aus dem Internet ist nichts erreichbar. Im Container läuft Caddy (Dienst `caddy`) vor der
App und holt das Zertifikat über die IONOS-DNS-API. Der API-Schlüssel liegt nur in `/etc/caddy/ionos.env`.

Einrichten bzw. erneut einrichten, im Container:
```bash
cd /root/privat-update && git pull && bash server/privat-https.sh
```
Auf dem Proxmox-Host gehört in `/etc/pve/firewall/104.fw` unter `[RULES]` diese Zeile:
```
IN ACCEPT -source +heimnetz -p tcp -dport 443 -log nolog # https (Caddy, privat.ajaction.cloud)
```
Neuen API-Schlüssel eintragen: `rm /etc/caddy/ionos.env` und das Skript noch einmal starten.
