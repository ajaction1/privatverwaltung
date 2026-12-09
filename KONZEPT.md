# Private Verwaltung – Konzept

Stand: 09.12.2026

## Worum es geht

Eine eigene kleine Web-App auf dem ServerPi (192.168.1.110), mit der der Besitzer seine **privaten Dokumente und Verträge** an einem Ort, übersichtlich und strukturiert verwaltet. Heute liegen diese Unterlagen verstreut, und man behält schwer den Überblick.

Die App ist **nur für ihn**. Sie läuft neben der Mitgliederverwaltung des Fördervereins, ist aber vollständig von ihr getrennt.

Sie soll vor allem drei Fragen beantworten:
1. **Bis wann muss ich was kündigen?** Fristen und Erinnerungen.
2. **Was kosten mich meine Verträge?** Monatlich, jährlich und nach Kategorie.
3. **Was bleibt vom Einkommen übrig?** Aus Gehalts- und anderen Abrechnungen, abzüglich der Vertragskosten.

## Ziele

- Verträge mit allen wichtigen Angaben erfassen, mit den zugehörigen Dokumenten direkt am Vertrag.
- Den spätesten Kündigungstermin automatisch berechnen und rechtzeitig per E-Mail erinnern.
- Eine Kosten-Übersicht: Summe pro Monat und pro Jahr, nach Kategorien aufgeteilt.
- Dokumente (PDF, Fotos) mit Kategorie, Datum und Stichworten ablegen und über die Suche wiederfinden.
- Abrechnungen (z. B. Gehalt, Nebenkosten, Strom, Steuerbescheid) ablegen und ihren wichtigsten Betrag erfassen. Daraus zeigt die App, was nach den festen Vertragskosten vom Einkommen übrig bleibt, und Verläufe und Jahressummen.
- Zugriff zu Hause und unterwegs, unterwegs nur über VPN.

## Nicht-Ziele (vorerst nicht)

- Mehrere Benutzer, Teilen mit anderen.
- Texterkennung (OCR) in Scans oder Volltextsuche im Dokumentinhalt. Kann später ergänzt werden.
- Bankkonten anbinden, Umsätze importieren, vollständiges Haushaltsbuch mit allen Einnahmen und Ausgaben. Bewusst abgewählt: Erfasst werden nur Abrechnungen und Verträge.
- Dateisynchronisation wie bei Nextcloud oder Dropbox.

## Was auf keinen Fall passieren darf

- **Private Daten sind für den Verein lesbar.** Das betrifft das HDD-Passwort, die Sicherung außer Haus und die Samba-Freigabe; deren Zugangsdaten sind laut `hdd-verschluesseln.sh` beim Verein hinterlegt. Die App braucht deshalb eigene Verschlüsselung, ein eigenes Passwort und eine eigene Sicherung.
- **Die App ist aus dem öffentlichen Internet erreichbar.** Anders als die Vereins-App (server.ajaction.cloud) bekommt sie keine öffentliche Adresse.
- **Eine Frist verstreicht unbemerkt.** Wenn eine Erinnerungs-Mail nicht rausgeht oder die App nach einem Neustart noch gesperrt ist, muss das sichtbar sein.
- **Ein Update bringt die Vereins-App durcheinander.** Dienste, Ports, Dateien und Skripte bleiben getrennt.

## Rahmenbedingungen (vorhanden)

- **Hardware:** Raspberry Pi „ServerPi“, Debian/Raspberry Pi OS. Benutzer `ajaction1`, SSH nur per Schlüssel und nur aus dem Heimnetz (`pi-haertung.sh`).
- **Speicher:** USB-HDD, mit LUKS2/Adiantum verschlüsselt, eingehängt unter `/srv/hdd`. Nach jedem Neustart wird sie von Hand mit `sudo hdd-entsperren` entsperrt. `/srv/hdd` ist zugleich die Samba-Freigabe „HDD“.
- **Firewall:** nftables-Tabelle `inet hostschutz` (`pi-firewall.sh`). Standard ist „verwerfen“. Erlaubt sind SSH und Samba aus 192.168.1.0/24 sowie Port 80 nur vom VPS (10.88.0.1) über `wg0`. Die WireGuard-Tabelle `wgschutz` bleibt unberührt.
- **VPS:** 31.70.86.83, WireGuard-Tunnel zum Pi (Netz 10.88.0.0/24, VPS = 10.88.0.1). Darüber läuft die Vereins-App öffentlich per HTTPS.
- **Vorbild Vereins-App** (`/opt/mitgliederverwaltung`): Python ohne externe Abhängigkeiten (`http.server`, `sqlite3`), statische Oberfläche (`static/index.html`, `app.js`, `style.css`, PWA-Manifest), systemd-Dienst, Login mit PBKDF2 und Sitzungs-Cookie, Upload-Grenze 25 MB, tägliche Sicherung, Update per `app-update.sh` mit Sicherheitskopie und automatischer Rücknahme bei Fehlern.

## Wege, die wir abgewogen haben

| Weg | Vorteile | Nachteile |
|---|---|---|
| **1. Eigene kleine App im Stil der Vereins-App** ✅ gewählt | genau auf Fristen und Kosten zugeschnitten, leicht für den Pi, gleiche Technik und Wartung wie die Vereins-App | muss gebaut werden, keine Texterkennung in Scans |
| 2. Paperless-ngx | Texterkennung und Volltextsuche, fertig | keine Fristen, Erinnerungen oder Kosten (die Hauptwünsche), schwer für den Pi (Docker, viel RAM), zweites System |
| 3. Eigene App für Verträge + Paperless für Dokumente | das Beste aus beiden | zwei Systeme pflegen, Dokumente hängen nicht am Vertrag |

**Warum Weg 1:** Die Hauptwünsche (Fristen und Kosten) kann kein fertiges Dokumentensystem. Die vorhandene Vereins-App zeigt, dass diese Bauweise auf dem Pi gut läuft und sich gut warten lässt.

## Was festgelegt ist

### Verträge

Angaben pro Vertrag:
- Bezeichnung (z. B. „Handyvertrag“), Anbieter, Kategorie, Vertrags- bzw. Kundennummer
- Betrag und Zahlungsrhythmus: monatlich, vierteljährlich, halbjährlich, jährlich
- Beginn, Mindestlaufzeit, Verlängerung nach Ablauf (um X Monate, oder „unbefristet, mit Frist kündbar“)
- Kündigungsfrist (Zahl + Tage/Wochen/Monate), optional „zum Monatsende“ oder „zum Quartalsende“
- Status: aktiv / gekündigt zum [Datum] / beendet
- Erinnerung an/aus, Notizen
- zugehörige Dokumente

Was die App daraus macht:
- **Nächster Kündigungstermin:** Sie berechnet das aktuelle Laufzeitende und daraus den spätesten Tag, an dem die Kündigung beim Anbieter sein muss.
- **Fristen-Liste:** alle aktiven Verträge, deren Kündigungstermin in den nächsten 90 Tagen liegt, der nächste zuerst.
- **E-Mail-Erinnerung** 28 Tage und 7 Tage vor dem Kündigungstermin. Für gekündigte, beendete oder abgeschaltete Verträge gibt es keine Erinnerung.
- **Unbefristete Verträge** („jederzeit mit Frist kündbar“) haben keinen festen Termin. Sie erscheinen nicht in der Fristen-Liste und lösen keine Erinnerung aus. In Liste und Detail steht stattdessen „kündbar mit X Frist, frühestens zum …“. *(Entscheidung von Claude)*
- **Kosten:** Alle Beträge werden auf den Monat umgerechnet. Angezeigt werden die Summe pro Monat und pro Jahr, nach Kategorien aufgeteilt. Gekündigte Verträge zählen nur bis zu ihrem Enddatum.

### Dokumente

- Upload von PDF und Bildern (JPG, PNG; vom Handy auch direkt mit der Kamera).
- Angaben: Titel, Kategorie, Datum, Stichworte, Notiz, optional der zugehörige Vertrag.
- Suche über Titel, Stichworte, Notiz und Anbieter. Filter nach Kategorie und Jahr.
- Ansehen im Browser, Herunterladen, Löschen.

### Abrechnungen

Eine Abrechnung ist ein Dokument mit zusätzlichen Angaben:
- **Art** (bearbeitbare Liste). Startliste und erfasster Betrag:
  - Gehaltsabrechnung: **Netto** (Pflicht), Brutto (optional), Arbeitgeber
  - Sonstiges Einkommen (z. B. Nebenjob, Kindergeld): Betrag
  - Nebenkostenabrechnung, Strom/Gas/Wasser-Abrechnung: **Nachzahlung oder Guthaben** (ein Betrag mit Vorzeichen)
  - Steuerbescheid: **Erstattung oder Nachzahlung**
  - Sonstige Abrechnung: Betrag
- **Zeitraum:** Monat (Gehalt) oder Abrechnungsjahr bzw. -zeitraum (Nebenkosten, Strom, Steuer)
- optional der zugehörige Vertrag, z. B. Stromabrechnung → Stromvertrag

Was die App daraus macht:
- **Übrig nach Fixkosten:** Nettoeinkommen minus monatliche Vertragskosten. Angezeigt für den letzten erfassten Monat und als Durchschnitt der letzten 12 Monate, damit Sonderzahlungen wie Weihnachtsgeld das Bild nicht verzerren. *(Entscheidung von Claude)*
- **Verlauf:** Netto (und Brutto) pro Monat übers Jahr, Jahressummen pro Art (für die Steuererklärung), Nachzahlungen und Guthaben im Jahresvergleich.
- Mehrere Gehaltsabrechnungen im selben Monat (z. B. Korrektur oder Sonderzahlung) werden addiert.
- Monate ohne Gehaltsabrechnung werden als „fehlt“ markiert, nicht als 0 € gerechnet.

### Kategorien

Eine gemeinsame Liste für Verträge und Dokumente, in der App bearbeitbar. Startliste: Versicherung, Wohnen, Energie, Telefon & Internet, Auto & Mobilität, Abos & Mitgliedschaften, Finanzen & Steuer, Gesundheit, Arbeit, Sonstiges.

### Seiten der App

- **Start:** die nächsten Fristen, die monatlichen Gesamtkosten, was nach Fixkosten übrig bleibt, die zuletzt hinzugefügten Dokumente. Dazu ein Warnhinweis, falls Erinnerungen nicht verschickt werden konnten.
- **Verträge:** Liste mit Filter nach Kategorie und Status, Detailansicht mit Dokumenten.
- **Dokumente:** Suche und Filter.
- **Abrechnungen:** Liste nach Art und Jahr, neue Abrechnung mit Upload und Betrag.
- **Finanzen:** Vertragskosten nach Kategorie, Einkommen, was übrig bleibt, Verläufe und Jahressummen.
- **Einstellungen:** Kategorien, Mailversand (SMTP-Zugang, Empfänger, Test-Mail), Passwort ändern.

### Zugriff und Sicherheit

- **Ein Benutzer**, Passwort-Login. Übernommen aus der Vereins-App: PBKDF2, HttpOnly- und SameSite-Cookie, Sperre nach mehreren Fehlversuchen.
- **Zu Hause:** direkt aus dem Heimnetz 192.168.1.0/24 auf einem eigenen Port.
- **Unterwegs:** über WireGuard. Handy und Laptop werden als neue Teilnehmer auf dem VPS eingetragen. Der VPS leitet ihren Verkehr durch den bestehenden Tunnel zum Pi weiter, **ohne** öffentlich erreichbare Adresse oder Weiterleitung von außen.
- Die Firewall auf dem Pi erlaubt den App-Port nur aus dem Heimnetz und von den VPN-Adressen der eigenen Geräte. Die Regel kommt in `inet hostschutz` und läuft wie `pi-firewall.sh` mit Test und automatischer Rücknahme.

### Daten und Verschlüsselung

- Alle Daten (Datenbank und Dateien) liegen auf einer **eigenen, dritten Platte** am Pi. Sie ist komplett mit LUKS2 und **eigener Passphrase** verschlüsselt (wie die Vereinsplatte, falls nötig mit Adiantum). Die Passphrase bekommt **nur der Besitzer**, sie wird nicht beim Verein hinterlegt.
- Die Platte gehört nicht zur Samba-Freigabe und nicht zu den Sicherungen des Vereins.
- Die Platte wird nach einem Neustart wie die HDD von Hand entsperrt, mit einem eigenen Befehl, z. B. `sudo privat-entsperren`. `hdd-entsperren` weist am Ende darauf hin, dass auch der private Bereich noch gesperrt ist. Einen eigenen Wächter außerhalb des Containers gibt es nicht. Neustarts passieren nur noch bei Stromausfall, weil der automatische Neustart nach Updates abgeschaltet ist. Die Startseite zeigt, wann die Fristen zuletzt geprüft wurden. *(Entscheidung von Claude)*
- Die Zugangsdaten für den Mailversand liegen in der App-Datenbank auf der verschlüsselten Platte, nicht unverschlüsselt auf der SD-Karte. *(Entscheidung von Claude)*
- Die App läuft als eigener Systembenutzer (nicht root, nicht `ajaction1`) und als eigener systemd-Dienst `privatverwaltung`.

### Sicherung

Alles ist getrennt von `mv-sicherung` und `mv-offsite`.

- **Täglich auf die dritte Platte:** eine Sicherung von Datenbank und Dateien, mit der man schnell wiederherstellen kann, z. B. nach versehentlichem Löschen. Ältere Stände werden nach einem festen Schema ausgedünnt.
- **Nächtlich außer Haus auf den VPS:** durch den bestehenden WireGuard-Tunnel, **vor dem Senden verschlüsselt** mit einem Passwort, das nur der Besitzer hat. Auf dem VPS liegen nur verschlüsselte Daten. Der Zugang des Pi zum VPS darf nur Sicherungen ablegen und nichts anderes auf dem VPS ändern.
- Schlägt eine Sicherung fehl, zeigt die Startseite der App eine Warnung.

### Technik

- Wie die Vereins-App: Python 3 nur mit Standardbibliothek, SQLite, statische HTML/JS/CSS-Oberfläche, Deutsch, fürs Handy geeignet.
- Eigener Ordner `/opt/privatverwaltung`, eigener Dienst, eigenes Update-Skript nach dem Muster von `app-update.sh`.
- Entwicklung und Test lokal unter Windows (`python app.py`), wie bei der Vereins-App.

## Was der Entwickler selbst entscheidet

- Aufbau der Datenbank-Tabellen, API-Pfade, Aufteilung des Codes.
- Port, Name des Systembenutzers, Einhängepunkt der dritten Platte (z. B. `/srv/privat`).
- Wie die Sicherung verschlüsselt und übertragen wird (z. B. restic oder age + rsync), solange die Bedingungen oben erfüllt sind.
- Hinweis: Drei Platten am Pi können zu viel Strom über USB ziehen. Vorher prüfen, eventuell einen aktiven USB-Hub oder eine Platte mit eigenem Netzteil verwenden.
- Wie die WireGuard-Weiterleitung auf dem VPS genau eingerichtet wird, solange sie nicht öffentlich erreichbar ist.
- Ob die App sich ohne HTTPS als „App“ installieren lässt. Sonst reicht ein Lesezeichen auf dem Startbildschirm. Unterwegs endet der Tunnel des Handys am VPS, und dort ist der Verkehr kurz unverschlüsselt. Das ist in Ordnung, weil nur der Besitzer Admin auf dem VPS ist (siehe unten).
- Netz: Es gelten die Adressen aus den Skripten (192.168.1.110, 192.168.1.0/24), nicht die im Ordnernamen.

## Geklärt

- **Admin-Zugang:** Nur der Besitzer ist und bleibt Admin auf dem VPS und auf dem Pi. Kein HTTPS auf dem Pi nötig. Die eigene Verschlüsselung schützt vor Zugriff über Platte, Samba und Sicherungen.

- **Speicher:** Die privaten Daten kommen auf eine eigene, dritte Platte am Pi.
- **Sicherung außer Haus:** auf den VPS, verschlüsselt.
- **Abrechnungen:** Variante B. Abrechnungen ablegen und den wichtigsten Betrag erfassen, kein vollständiges Haushaltsbuch.
- **Mailversand:** Der Besitzer legt auf seiner eigenen Domain eine eigene Absenderadresse nur für die App an (z. B. `erinnerung@…`). Die App verschickt über den SMTP-Server des Domain-Anbieters mit TLS (Port 587 oder 465) an seine private Adresse. In den Einstellungen gibt es dafür SMTP-Server, Port, Benutzer, Passwort, Empfänger und einen Knopf für eine Test-Mail. Die Zugangsdaten trägt der Besitzer bei der Einrichtung selbst ein.
- Aussehen im Rahmen „übersichtlich, wie die Vereins-App“.
