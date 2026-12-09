# Private Verwaltung – Anleitung

Die App läuft auf dem ServerPi (192.168.1.110), Port 8090. Deine Daten liegen auf der dritten,
verschlüsselten Platte unter `/srv/privat`. Nur du kennst die Passphrase und das Sicherungs-Passwort.

- Zu Hause: http://192.168.1.110:8090
- Unterwegs: **vorerst nicht** – die App ist bewusst nur im Heimnetz erreichbar (siehe „Später: Zugriff unterwegs“).

Alle Befehle mit `ssh` gibst du in PowerShell auf dem PC ein.

## Erste Einrichtung (einmalig, zusammen mit Claude)

Jeder Schritt zeigt am Ende, was als Nächstes kommt. Wenn etwas mit `ABBRUCH` endet, ist nichts kaputt:
Gib Claude die Ausgabe.

1. **Dateien auf den Pi kopieren** (aus dem Ordner `Server unter 192.168.178.110`):
   ```powershell
   ssh ajaction1@192.168.1.110 "mkdir -p ~/privat-update"
   scp -r privatverwaltung/app privatverwaltung/server ajaction1@192.168.1.110:~/privat-update/
   scp pi-firewall.sh ajaction1@192.168.1.110:~/
   ```
2. **Bestandsaufnahme** auf dem Pi und auf dem VPS (ändert nichts). Die beiden Ausgaben gibst du Claude.
   Erst danach geht es weiter, weil Plattenpfad, Tunnel-Adresse und Firewall des VPS daraus kommen.
   ```powershell
   ssh -t ajaction1@192.168.1.110 "sudo bash ~/privat-update/server/bestandsaufnahme-pi.sh > ~/bestandsaufnahme-pi.txt 2>&1"
   ```
3. **Platte verschlüsseln**. Den Pfad liefert die Bestandsaufnahme. Hier vergibst du die **Passphrase**:
   Schreib sie offline auf und hinterlege sie **nicht** beim Verein.
   ```powershell
   ssh -t ajaction1@192.168.1.110 "sudo bash ~/privat-update/server/privat-platte-einrichten.sh /dev/disk/by-id/…"
   ```
4. **App installieren**. Dabei vergibst du das App-Passwort, mindestens 12 Zeichen.
   ```powershell
   ssh -t ajaction1@192.168.1.110 "sudo bash ~/privat-update/server/privat-installieren.sh"
   ```
5. **Firewall** (Port 8090 nur aus dem Heimnetz):
   ```powershell
   ssh -t ajaction1@192.168.1.110 "sudo bash ~/pi-firewall.sh"
   ```
   Danach http://192.168.1.110:8090 öffnen und anmelden. Unter **Einstellungen → Mailversand** trägst du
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
6. **Sicherung**. Das Skript auf dem Pi sagt dir, wann du auf dem VPS `vps-sicherungsziel.sh` ausführen
   sollst. Kopiere das Skript vorher auf den VPS. Am Ende zeigt es das **Sicherungs-Passwort** einmal groß an:
   Schreib es offline auf, ebenfalls **nicht** beim Verein.
   ```powershell
   ssh -t ajaction1@192.168.1.110 "sudo bash ~/privat-update/server/privat-sicherung-einrichten.sh"
   ```
## Nach jedem Neustart des Pi

Die private Platte bleibt gesperrt, bis du sie entsperrst. `hdd-entsperren` erinnert dich daran.
```powershell
ssh -t ajaction1@192.168.1.110 "sudo hdd-entsperren"
```
```powershell
ssh -t ajaction1@192.168.1.110 "sudo privat-entsperren"
```
Solange die Platte gesperrt ist, läuft weder die App noch die Sicherung. Eine verpasste Sicherung wird
nach dem Entsperren nachgeholt.

## Update einspielen

```powershell
scp -r privatverwaltung/app ajaction1@192.168.1.110:~/privat-update/
```
```powershell
ssh -t ajaction1@192.168.1.110 "sudo bash ~/privat-update/server/privat-update.sh"
```
Startet die neue Version nicht, stellt das Skript die alte automatisch wieder her.

## Sicherungen

- Die Sicherung läuft jeden Tag gegen 3:30 Uhr: auf die private Platte (`/srv/privat/sicherungen`) und
  verschlüsselt auf den VPS. Ein Fehler steht als Warnung auf der Startseite der App.
- Von Hand starten: `sudo systemctl start privat-sicherung.service`
- Stände ansehen (auf dem Pi):
  ```
  sudo RESTIC_PASSWORD_FILE=/srv/privat/geheim/restic-passwort restic -r /srv/privat/sicherungen/restic snapshots
  ```

### Wiederherstellen

1. App anhalten: `sudo systemctl stop privatverwaltung`
2. Den Stand in einen Probeordner holen (lokal, oder vom VPS mit
   `-r sftp:privatsicherung@10.88.0.1:/repo -o sftp.command="ssh -i /srv/privat/geheim/vps_sicherung -o UserKnownHostsFile=/srv/privat/geheim/known_hosts privatsicherung@10.88.0.1 -s sftp"`):
   ```
   sudo RESTIC_PASSWORD_FILE=/srv/privat/geheim/restic-passwort restic -r /srv/privat/sicherungen/restic restore latest --target /srv/privat/wiederherstellung
   ```
3. Im Probeordner liegt unter `srv/privat/daten/` alles. Die Datenbank heißt dort `schnappschuss.db`.
   Zurückkopieren:
   ```
   cd /srv/privat/wiederherstellung/srv/privat/daten
   sudo cp schnappschuss.db /srv/privat/daten/privat.db
   sudo rm -f /srv/privat/daten/privat.db-wal /srv/privat/daten/privat.db-shm
   sudo cp -r dateien/. /srv/privat/daten/dateien/
   sudo chown -R privatv:privatv /srv/privat/daten
   sudo systemctl start privatverwaltung
   sudo rm -rf /srv/privat/wiederherstellung
   ```

**Ist der Pi oder die Platte ganz verloren**, liegt die Sicherung noch auf dem VPS. Zum Wiederherstellen
brauchst du das Sicherungs-Passwort, das du aufgeschrieben hast. Den Schlüssel für den VPS-Zugang legt
Claude dann neu an.

## Später: Zugriff unterwegs (vorerst nicht eingerichtet)

Die Skripte dafür liegen schon bereit (`server/vps-geraete.sh`, `server/pi-wg-geraete.sh`). Für den Zugriff
unterwegs kommen zwei Teile dazu:
- in `pi-firewall.sh` die Regel für die VPN-Geräte (Port 8090 über `wg0`), die bewusst herausgenommen ist;
- auf dem VPS je Gerät ein WireGuard-Zugang (QR-Code fürs Handy), der nur den Pi auf Port 8090 erreicht.

Dafür einfach Claude Bescheid geben.

## Was nur du weißt

| Was | Wofür | Ohne geht … |
|---|---|---|
| Passphrase der privaten Platte | nach jedem Neustart entsperren | die Platte nicht mehr auf |
| Sicherungs-Passwort | Sicherung lesen und wiederherstellen | die VPS-Sicherung nicht mehr auf |
| App-Passwort | Anmeldung in der App | per `--passwort-setzen` auf dem Pi neu setzbar |

Beide Passwörter gehören **nicht** zum Verein, auch nicht in dessen Notfallunterlagen.
