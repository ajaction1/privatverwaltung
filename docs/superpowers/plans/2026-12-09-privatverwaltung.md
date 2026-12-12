# Private Verwaltung – Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Ziel:** Eine private Web-App auf dem ServerPi für Verträge (Fristen, Kosten), Dokumente und Abrechnungen (Einkommen, „was übrig bleibt“). Sie läuft auf einer eigenen verschlüsselten Platte, ist nur aus dem Heimnetz und per WireGuard über den VPS erreichbar und wird lokal und auf dem VPS gesichert.

**Architektur:** Python-App nur mit Standardbibliothek. `http.server` plus SQLite, dazu eine statische Single-Page-Oberfläche in Vanilla JS, aufgebaut wie die Vereins-App, aber in kleine Module zerlegt. Die reine Fristen- und Finanzlogik ist von HTTP getrennt und einzeln getestet. Der Serverteil besteht aus Bash-Skripten, die der Besitzer mit `sudo` auf dem Pi bzw. VPS ausführt, nach dem Muster der vorhandenen Skripte: Prüfungen vorab, Sicherheitskopie, automatische Rücknahme.

**Tech Stack:** Python 3 (stdlib: `http.server`, `sqlite3`, `smtplib`, `unittest`), HTML/CSS/JS ohne Build, systemd, LUKS2/cryptsetup, nftables, WireGuard, restic (Debian-Paket) mit SFTP-Ziel auf dem VPS.

**Spec:** `privatverwaltung/KONZEPT.md`

## Global Constraints

- Nur Python-Standardbibliothek, kein pip. Der Code muss auf **Python 3.11** laufen (Pi-Version in Task 11 prüfen). Keine Syntax ab 3.12: keine gleichen Anführungszeichen in verschachtelten f-Strings, kein `type`-Statement, keine PEP-695-Generics. `cgi` gibt es nicht (ab 3.13 entfernt).
- Lokal testen: `cd privatverwaltung/app` und `python -m unittest discover -s tests -v`
- Beträge intern immer als **ganze Cent (`int`)**. Datum `YYYY-MM-DD`, Monat `YYYY-MM`.
- Oberfläche auf Deutsch, Datumsanzeige `TT.MM.JJJJ`, Beträge `1.234,56 €`.
- Festwerte: Port **8090**, Systembenutzer **`privatv`**, Dienst **`privatverwaltung`**, Programm **`/opt/privatverwaltung`**, Platte eingehängt unter **`/srv/privat`**, LUKS-Mapper **`privat`**, Daten **`/srv/privat/daten`**, Geheimnisse **`/srv/privat/geheim`** (root, 700), lokale Sicherung **`/srv/privat/sicherungen`**.
- Fristen-Liste: **90 Tage**. Erinnerungen **28 und 7 Tage** vor „kündigen bis“.
- Upload höchstens **25 MB**, nur **PDF, JPG, PNG**, geprüft an den ersten Bytes.
- Login: PBKDF2-SHA256 mit **310 000** Iterationen, Passwort mindestens **12** Zeichen, Sitzung läuft nach **8 h** ohne Aktivität ab, Cookie `sid` mit `HttpOnly; SameSite=Strict; Path=/`, Sperre nach **5** Fehlversuchen je IP für **15 Min**.
- Startliste Kategorien: Versicherung, Wohnen, Energie, Telefon & Internet, Auto & Mobilität, Abos & Mitgliedschaften, Finanzen & Steuer, Gesundheit, Arbeit, Sonstiges.
- **Nichts** davon darf angefasst werden: `/opt/mitgliederverwaltung`, Dienst `mitgliederverwaltung`, `mv-sicherung*`, `mv-offsite*`, `/srv/hdd`, `/etc/samba/smb.conf`, Port 80. Einzige Ausnahmen: die zwei Ergänzungen in Task 12 (`hdd-entsperren`-Hinweis, Firewall-Regel).
- Netz: Pi `192.168.1.110`, Heimnetz `192.168.1.0/24`, VPS `10.88.0.1` im Tunnel.
- Skripte für Pi und VPS: `set -eo pipefail`, Root-Prüfung, Sicherheitskopie geänderter Dateien mit Zeitstempel. Wer Zugänge ändert, braucht wie `pi-firewall.sh` einen Bestätigungstest mit automatischer Rücknahme.
- Versionsverwaltung: Git-Repository in `privatverwaltung/`.

## Review Focus

1. **App war mehrere Tage aus oder gesperrt**, die 28-Tage-Marke ist verpasst und es sind nur noch ≤ 7 Tage übrig: Es geht genau **eine** Mail raus (Stufe 7), nicht zwei. → Test in Task 8.
2. **Mailserver nicht erreichbar oder Passwort falsch:** Die App stürzt nicht ab, die Startseite zeigt eine Warnung, nach einer Stunde wird es erneut versucht, und nach einem Erfolg verschwindet die Warnung. → Test in Task 8.
3. **Falsche oder zu große Datei** (HEIC, umbenannte `.exe` als `.pdf`, 26 MB): Es gibt eine klare deutsche Fehlermeldung (415 bzw. 413), und es bleibt keine halbe Datei liegen. → Test in Task 6.
4. **Löschen mit Abhängigkeiten:** Eine Kategorie oder Abrechnungsart, die noch benutzt wird, gibt 409 mit Erklärung. Wird ein Vertrag gelöscht, bleiben seine Dokumente erhalten (`vertrag_id` → NULL). → Tests in Task 5 und 6.
5. **Sicherung außer Haus schlägt fehl** (VPS nicht erreichbar): Die lokale Sicherung läuft trotzdem, die Statusdatei meldet `extern_ok: false`, und die Startseite warnt. Eine Statusdatei, die älter als 36 h ist oder fehlt, führt ebenfalls zur Warnung. → Test in Task 8, Skriptprüfung in Task 14.

---

## Dateistruktur

```
privatverwaltung/
  KONZEPT.md
  docs/superpowers/plans/2026-12-09-privatverwaltung.md
  app/
    app.py               Start, Kommandozeile, Hintergrund-Threads
    pv/__init__.py
    pv/fristen.py        reine Datumslogik: Laufzeitende, kündigen bis, frühestens zum, Monats-/Jahresbetrag
    pv/db.py             Verbindung, Schema, Startdaten, Einstellungen
    pv/auth.py           Passwort, Sitzungen, Fehlversuche
    pv/vertraege.py      Verträge: Prüfen, Speichern, Liste mit Fristinfo
    pv/dokumente.py      Uploads, Dateien, Dokumente, Abrechnungen
    pv/finanzen.py       Fixkosten, Einkommen, übrig, Jahressummen
    pv/mail.py           SMTP-Versand, Erinnerungslauf, Warnungen
    pv/web.py            Handler, Routing, Header, Fehler → JSON
    static/index.html, app.js, style.css, manifest.webmanifest, icon-192.png
    tests/test_fristen.py, test_db.py, test_auth.py, test_web.py, test_vertraege.py,
          test_dokumente.py, test_finanzen.py, test_mail.py, test_cli.py, hilfen.py
  server/
    privat-platte-einrichten.sh   dritte Platte verschlüsseln (einmalig)
    privat-entsperren             nach Neustart entsperren (→ /usr/local/sbin)
    privat-installieren.sh        Benutzer, /opt, systemd, Startpasswort, hdd-entsperren-Hinweis
    privat-update.sh              Update mit Rücknahme (Muster: app-update.sh)
    privatverwaltung.service
    privat-sicherung.sh + privat-sicherung.service + privat-sicherung.timer
    privat-sicherung-einrichten.sh  restic-Repos, Schlüssel, Passwort
    vps-sicherungsziel.sh         SFTP-only-Benutzer auf dem VPS
    vps-geraete.sh                WireGuard-Peers für Handy/Laptop auf dem VPS
  ../pi-firewall.sh               (Änderung: Regel für Port 8090)
```

## Datenbank (in `pv/db.py`, für alle Tasks verbindlich)

```sql
kategorien(id INTEGER PK, name TEXT UNIQUE NOT NULL, sortierung INT)
abrechnungsarten(id INTEGER PK, name TEXT UNIQUE NOT NULL, ist_einkommen INT NOT NULL,
                 hat_brutto INT NOT NULL, zeitraum TEXT CHECK(zeitraum IN ('monat','jahr')),
                 betrag_bezeichnung TEXT NOT NULL, sortierung INT)
vertraege(id INTEGER PK, bezeichnung TEXT NOT NULL, anbieter TEXT, kategorie_id INT REFERENCES kategorien,
          vertragsnummer TEXT, betrag_cent INT NOT NULL CHECK(betrag_cent>=0),
          rhythmus TEXT CHECK(rhythmus IN ('monatlich','vierteljaehrlich','halbjaehrlich','jaehrlich')),
          beginn TEXT NOT NULL, mindestlaufzeit_monate INT NOT NULL DEFAULT 0,
          verlaengerung_monate INT NOT NULL DEFAULT 0,          -- 0 = unbefristet nach Mindestlaufzeit
          frist_wert INT NOT NULL DEFAULT 0, frist_einheit TEXT CHECK(frist_einheit IN ('tage','wochen','monate')),
          frist_zum TEXT NOT NULL DEFAULT '' CHECK(frist_zum IN ('','monatsende','quartalsende')),
          status TEXT NOT NULL DEFAULT 'aktiv' CHECK(status IN ('aktiv','gekuendigt','beendet')),
          gekuendigt_zum TEXT, erinnerung INT NOT NULL DEFAULT 1, notizen TEXT,
          erstellt_am TEXT, geaendert_am TEXT)
dokumente(id INTEGER PK, titel TEXT NOT NULL, kategorie_id INT REFERENCES kategorien, datum TEXT,
          stichworte TEXT, notiz TEXT, vertrag_id INT REFERENCES vertraege ON DELETE SET NULL,
          datei_id TEXT NOT NULL, datei_name TEXT NOT NULL, mime TEXT NOT NULL, groesse INT, erstellt_am TEXT)
abrechnungen(dokument_id INT PRIMARY KEY REFERENCES dokumente ON DELETE CASCADE,
             art_id INT NOT NULL REFERENCES abrechnungsarten, monat TEXT, jahr INT NOT NULL,
             betrag_cent INT NOT NULL, brutto_cent INT, arbeitgeber TEXT)
erinnerungen(vertrag_id INT, kuendigen_bis TEXT, stufe INT, gesendet_am TEXT,
             PRIMARY KEY(vertrag_id, kuendigen_bis, stufe))
einstellungen(schluessel TEXT PRIMARY KEY, wert TEXT)
sitzungen(token_hash TEXT PRIMARY KEY, ablauf REAL NOT NULL)
```

Startliste `abrechnungsarten` als (name, ist_einkommen, hat_brutto, zeitraum, betrag_bezeichnung):
`Gehaltsabrechnung, 1, 1, monat, Netto` · `Sonstiges Einkommen, 1, 0, monat, Betrag` · `Nebenkostenabrechnung, 0, 0, jahr, Nachzahlung/Guthaben` · `Strom/Gas/Wasser-Abrechnung, 0, 0, jahr, Nachzahlung/Guthaben` · `Steuerbescheid, 0, 0, jahr, Erstattung/Nachzahlung` · `Sonstige Abrechnung, 0, 0, jahr, Betrag`.

**Vorzeichen bei Abrechnungen, die kein Einkommen sind:** positiv = Geld kommt zu dir (Guthaben, Erstattung), negativ = du zahlst nach. Bei monatlichen Arten wird `jahr` aus `monat` abgeleitet. Beim Zeitraum gibt es nur Monat oder Jahr; freie Zeiträume entfallen (Entscheidung von Claude, siehe Rückfragen).

Einstellungs-Schlüssel: `passwort_hash`, `mail_server`, `mail_port`, `mail_benutzer`, `mail_passwort`, `mail_absender`, `mail_empfaenger`, `mail_letzter_fehler`, `mail_letzter_fehler_am`, `fristen_letzte_pruefung`.

## HTTP-Schnittstelle (für alle Tasks verbindlich)

Alle Antworten sind JSON. Fehler kommen als `{"fehler": "<deutscher Text>"}` mit passendem Status. Jede Anfrage an `/api/*`, die nicht GET ist, braucht den Header `X-PV: 1`, sonst kommt **403**. Das ist der CSRF-Schutz. Alle `/api/*` außer `/api/auth/*` brauchen eine gültige Sitzung, sonst **401**.

| Methode & Pfad | Ein / Aus |
|---|---|
| `GET /api/auth/status` | → `{angemeldet: bool}` |
| `POST /api/auth/anmelden` | `{passwort}` → `{ok}` + Cookie; 401 / 429 |
| `POST /api/auth/abmelden` | → `{ok}`, Cookie gelöscht |
| `POST /api/auth/passwort` | `{alt, neu}` → `{ok}`; alle anderen Sitzungen ungültig |
| `GET/POST /api/kategorien`, `PUT/DELETE /api/kategorien/{id}` | `{name, sortierung}`; DELETE bei Benutzung → 409 |
| `GET/POST /api/arten`, `PUT/DELETE /api/arten/{id}` | Felder wie Tabelle; DELETE bei Benutzung → 409 |
| `GET /api/vertraege?kategorie=&status=` | → Liste, jedes Element mit Feldern + `frist` (s. Task 5) + `monat_cent` |
| `POST /api/vertraege`, `GET/PUT/DELETE /api/vertraege/{id}` | GET-Detail zusätzlich `dokumente: [...]` |
| `POST /api/uploads` | Rohdaten im Body, Header `X-Dateiname` (URL-kodiert) → `{upload_id, datei_name, groesse, mime}` |
| `GET /api/dokumente?q=&kategorie=&jahr=&vertrag=&art=&nur_abrechnungen=1` | → Liste, neueste zuerst |
| `POST /api/dokumente` | `{upload_id, titel, kategorie_id, datum, stichworte, notiz, vertrag_id, abrechnung?: {art_id, monat\|jahr, betrag_cent, brutto_cent, arbeitgeber}}` |
| `GET/PUT/DELETE /api/dokumente/{id}` | PUT ohne Dateitausch; DELETE löscht auch die Datei |
| `GET /api/dokumente/{id}/datei[?download=1]` | Datei, `inline` oder `attachment` |
| `GET /api/finanzen?jahr=YYYY` | → `{fixkosten, uebrig, einkommen_monate, jahressummen, jahresvergleich}` |
| `GET /api/start` | → `{fristen, fixkosten, uebrig, neueste_dokumente, warnungen, fristen_letzte_pruefung}` |
| `GET/PUT /api/einstellungen/mail` | `{server, port, benutzer, passwort, absender, empfaenger}`; GET liefert `passwort_gesetzt: bool` statt des Passworts; ein leeres `passwort` beim PUT lässt das alte stehen |
| `POST /api/einstellungen/mail/test` | → `{ok}` oder 502 mit Fehlertext |

---

### Task 1: Gerüst und Fristenlogik

**Files:**
- Create: `privatverwaltung/.gitignore` (`__pycache__/`, `daten/`, `*.db`), `app/pv/__init__.py`, `app/pv/fristen.py`
- Test: `app/tests/test_fristen.py`

**Interfaces:**
- Produces (`pv/fristen.py`):
  - `@dataclass Vertragsdaten(beginn: date, mindestlaufzeit_monate: int, verlaengerung_monate: int, frist_wert: int, frist_einheit: str, frist_zum: str, status: str, gekuendigt_zum: date | None)`
  - `@dataclass Fristinfo(art: str, laufzeitende: date | None, kuendigen_bis: date | None, fruehestens_zum: date | None)`, wobei `art` ∈ `befristet | unbefristet | gekuendigt | beendet`
  - `fristinfo(v: Vertragsdaten, heute: date) -> Fristinfo`
  - `periodenende(beginn: date, monate: int) -> date`, `minus_frist(stichtag: date, wert: int, einheit: str) -> date`, `plus_frist(d: date, wert: int, einheit: str) -> date` (Tage/Wochen addieren; Monate addieren mit Kappung am Monatsende), `aufrunden(d: date, zum: str) -> date`
  - `jahresbetrag_cent(betrag_cent: int, rhythmus: str) -> int` (×12 / ×4 / ×2 / ×1, exakt)

Rechenregeln (nach BGB § 188):
- `periodenende(beginn, n)`: der Tag vor dem entsprechenden Tag n Monate später. Gibt es diesen Tag im Zielmonat nicht, ist es der letzte Tag des Zielmonats.
- `minus_frist`: Tage = stichtag − wert; Wochen = stichtag − 7·wert; Monate = (stichtag + 1 Tag) − wert Monate − 1 Tag, wobei der Monatstag am Monatsende gekappt wird.
- `aufrunden`: `''` → unverändert, `monatsende` → letzter Tag des Monats, `quartalsende` → 31.03./30.06./30.09./31.12.
- **Befristet**, wenn `mindestlaufzeit_monate > 0`: Laufzeitenden sind `aufrunden(periodenende(beginn, m + k·v), frist_zum)` für k = 0, 1, 2, … Gewählt wird das erste Ende mit `minus_frist(ende) >= heute`. Ist `v == 0` und der Termin für k = 0 schon vorbei, wird der Vertrag als unbefristet behandelt.
- **Unbefristet:** `fruehestens_zum = aufrunden(plus_frist(heute, wert, einheit), frist_zum)`, `kuendigen_bis = None`.
- Status `gekuendigt` → `art='gekuendigt'`, `laufzeitende=gekuendigt_zum`. Status `beendet` → alles None.

- [ ] **Step 1: `git init` in `privatverwaltung/`, `.gitignore` anlegen**
- [ ] **Step 2: Failing tests schreiben** (`heute = date(2026,12,9)`, falls nicht anders angegeben)

```python
def test_periodenende_normal(): assert periodenende(date(2024,3,15), 1) == date(2024,4,14)
def test_periodenende_kappung(): assert periodenende(date(2024,1,31), 1) == date(2024,2,29)
def test_minus_frist_monate(): assert minus_frist(date(2027,3,31), 3, "monate") == date(2026,12,31)
def test_minus_frist_monate_mitte(): assert minus_frist(date(2027,4,14), 1, "monate") == date(2027,3,14)
def test_minus_frist_tage(): assert minus_frist(date(2027,3,31), 30, "tage") == date(2027,3,1)
def test_minus_frist_wochen(): assert minus_frist(date(2027,3,31), 2, "wochen") == date(2027,3,17)
def test_befristet_erste_periode():
    f = fristinfo(V(beginn=date(2025,4,1), mind=24, verl=12, wert=3, einheit="monate"), heute)
    assert (f.art, f.laufzeitende, f.kuendigen_bis) == ("befristet", date(2027,3,31), date(2026,12,31))
def test_befristet_verlaengert():
    f = fristinfo(V(beginn=date(2025,4,1), mind=24, verl=12, wert=3, einheit="monate"), date(2027,1,5))
    assert (f.laufzeitende, f.kuendigen_bis) == (date(2028,3,31), date(2027,12,31))
def test_kuendigen_bis_heute_zaehlt_noch():
    f = fristinfo(V(beginn=date(2025,4,1), mind=24, verl=12, wert=3, einheit="monate"), date(2026,12,31))
    assert f.kuendigen_bis == date(2026,12,31)
def test_nach_mindestlaufzeit_unbefristet():
    f = fristinfo(V(beginn=date(2025,1,1), mind=12, verl=0, wert=1, einheit="monate"), heute)
    assert (f.art, f.fruehestens_zum, f.kuendigen_bis) == ("unbefristet", date(2027,1,9), None)
def test_unbefristet_monatsende():
    f = fristinfo(V(beginn=date(2024,1,15), mind=0, verl=0, wert=1, einheit="monate", zum="monatsende"), heute)
    assert f.fruehestens_zum == date(2027,1,31)
def test_unbefristet_quartalsende():
    f = fristinfo(V(beginn=date(2024,1,15), mind=0, verl=0, wert=6, einheit="wochen", zum="quartalsende"), heute)
    assert f.fruehestens_zum == date(2027,3,31)
def test_gekuendigt():
    f = fristinfo(V(..., status="gekuendigt", gekuendigt_zum=date(2027,2,28)), heute)
    assert (f.art, f.laufzeitende, f.kuendigen_bis) == ("gekuendigt", date(2027,2,28), None)
def test_beendet(): assert fristinfo(V(..., status="beendet"), heute).art == "beendet"
def test_jahresbetrag():
    assert [jahresbetrag_cent(1000, r) for r in ("monatlich","vierteljaehrlich","halbjaehrlich","jaehrlich")] == [12000, 4000, 2000, 1000]
```
(`V(...)` ist eine Test-Hilfe mit Standardwerten: `frist_zum=''`, `status='aktiv'`, `gekuendigt_zum=None`.)

- [ ] **Step 3:** `python -m unittest tests.test_fristen -v` → FAIL (Import-Fehler)
- [ ] **Step 4:** `pv/fristen.py` nach den Regeln oben implementieren
- [ ] **Step 5:** Test erneut ausführen → alle PASS
- [ ] **Step 6:** Commit `feat: Fristenlogik`

### Task 2: Datenbank

**Files:** Create `app/pv/db.py`, Test `app/tests/test_db.py`, `app/tests/hilfen.py`

**Interfaces:**
- Produces: `init(daten_dir: str) -> None` (legt Ordner `dateien/`, `uploads/`, `status/` und die DB `privat.db` an, ist idempotent, setzt `PRAGMA foreign_keys=ON` und `journal_mode=WAL`, füllt die Startlisten nur bei leerer Tabelle) · `verbindung() -> sqlite3.Connection` (Context-Manager mit Commit/Rollback, `row_factory=sqlite3.Row`) · `einstellung(conn, schluessel, standard=None) -> str | None` · `setze_einstellung(conn, schluessel, wert: str | None) -> None` (None löscht) · Modulvariable `DATEN_DIR`
- `tests/hilfen.py`: `class DatenTest(unittest.TestCase)` mit temporärem Datenordner, `db.init()` in `setUp` und Aufräumen in `tearDown`

- [ ] **Step 1: Failing tests:** `test_startlisten` (10 Kategorien in der Reihenfolge aus den Global Constraints, 6 Arten mit den Werten aus „Datenbank“) · `test_init_zweimal_keine_duplikate` · `test_einstellung_setzen_lesen_loeschen` · `test_fremdschluessel_aktiv` (Dokument löschen → zugehörige Abrechnung weg)
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** `pv/db.py` mit dem Schema oben implementieren
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Datenbankschema`

### Task 3: Anmeldung

**Files:** Create `app/pv/auth.py`, Test `app/tests/test_auth.py`

**Interfaces:**
- Consumes: `db.verbindung`, `db.einstellung`, `db.setze_einstellung`
- Produces: `class ApiFehler(Exception)` mit `(status: int, text: str)` (zentral, liegt in `auth.py` und wird von allen Modulen importiert) · `passwort_setzen(neu: str) -> None` (prüft die Mindestlänge 12, sonst `ApiFehler(400)`, und löscht alle Sitzungen) · `anmelden(passwort: str, ip: str) -> str` (Token; `ApiFehler(401)` oder `(429)`) · `sitzung_gueltig(token: str | None) -> bool` (verlängert die Sitzung um 8 h) · `abmelden(token)` · `passwort_aendern(alt, neu, token)` (die eigene Sitzung bleibt bestehen)

- [ ] **Step 1: Failing tests:** `test_hash_nicht_klartext` · `test_anmelden_richtig_falsch` · `test_sperre_nach_5_fehlversuchen` (der 6. Versuch mit dem richtigen Passwort → 429) · `test_sitzung_ablauf` (`time.time` patchen, nach 8 h + 1 s ungültig) · `test_passwort_zu_kurz` (11 Zeichen → 400) · `test_passwort_aendern_beendet_andere_sitzungen`
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren. Das Hashformat übernehmen aus der Vereins-App (`pbkdf2_sha256$iter$salt$hash`, Vergleich mit `hmac.compare_digest`). In der DB nur den SHA-256 des Tokens speichern.
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Anmeldung`

### Task 4: Webserver-Grundgerüst

**Files:** Create `app/pv/web.py`, `app/app.py`, `app/static/index.html` (Platzhalter), Test `app/tests/test_web.py`

**Interfaces:**
- Consumes: `auth.*`, `db.init`
- Produces: `class Handler(BaseHTTPRequestHandler)` · `ROUTEN: list[tuple[str, re.Pattern, Callable]]`, wobei jede Route `fn(anfrage: Anfrage) -> dict | list | Antwort` ist · `@dataclass Anfrage(methode, pfad, query: dict, json: Callable[[], dict], roh: Callable[[], bytes], header, ip, token, treffer: re.Match)` · `@dataclass Antwort(status, body: bytes, content_type, header: dict)` für Dateien · `route(methode: str, muster: str)` als Decorator, mit dem die Module ihre Routen eintragen · `server_starten(host, port) -> ThreadingHTTPServer`
- `app.py`: `main(argv)` mit `--port 8090 --host 0.0.0.0 --daten DIR`. Sonderbefehle kommen in Task 9.

Pflichtheader bei jeder Antwort: `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`. Unbekannte `/api`-Pfade → 404 JSON. Nicht-`/api`-Pfade → Datei aus `static/` (Path-Traversal blockiert), sonst `index.html`. Body-Grenze 25 MB + 1 KB → 413.

- [ ] **Step 1: Failing tests** (Server auf einem freien Port im Thread, Zugriff mit `http.client`): `test_status_ohne_sitzung` · `test_api_ohne_sitzung_401` · `test_post_ohne_x_pv_403` · `test_anmelden_setzt_cookie` (prüft `HttpOnly`, `SameSite=Strict`) · `test_sicherheitsheader` · `test_static_traversal` (`/../app.py` → kein Quelltext) · `test_zu_grosser_body_413`
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren, inklusive Auth-Routen
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Webserver und Auth-Routen`

### Task 5: Verträge und Kategorien

**Files:** Create `app/pv/vertraege.py`, Test `app/tests/test_vertraege.py`

**Interfaces:**
- Consumes: `fristen.fristinfo`, `fristen.jahresbetrag_cent`, `web.route`, `db.verbindung`
- Produces: `vertrag_liste(conn, heute, kategorie=None, status=None) -> list[dict]`. Jedes Element enthält alle Spalten, `kategorie` (Name), `monat_cent = round(jahresbetrag/12)` und `frist: {art, laufzeitende, kuendigen_bis, fruehestens_zum, tage_bis}` (Daten als ISO-Strings, `tage_bis` = Tage bis `kuendigen_bis` oder None) · `fristen_naechste(conn, heute, tage=90) -> list[dict]` (nur `art=='befristet'`, `0 <= tage_bis <= 90`, aufsteigend sortiert) · Routen für `/api/vertraege*`, `/api/kategorien*`, `/api/arten*`

Prüfung beim Speichern → 400 mit Feldnamen im Text: Pflichtfelder sind `bezeichnung`, `betrag_cent >= 0`, `rhythmus` aus der Liste und gültiges `beginn`. Bei `status=='gekuendigt'` ist `gekuendigt_zum` Pflicht. `frist_einheit` ist Pflicht, sobald `frist_wert > 0`.

- [ ] **Step 1: Failing tests:** `test_anlegen_und_liste_mit_frist` (Vertrag aus Task 1 `test_befristet_erste_periode` → `frist.kuendigen_bis == "2026-12-31"`, `tage_bis == 22`, `monat_cent` bei 1999/monatlich = 1999) · `test_pflichtfelder_400` · `test_gekuendigt_ohne_datum_400` · `test_fristen_naechste_filtert` (Termin in 22 Tagen drin, in 120 Tagen draußen, unbefristet draußen, gekündigt draußen) · `test_vertrag_loeschen_dokumente_bleiben` · `test_kategorie_in_benutzung_409` · `test_art_in_benutzung_409` · `test_filter_kategorie_status`
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Verträge und Kategorien`

### Task 6: Dokumente, Uploads, Abrechnungen

**Files:** Create `app/pv/dokumente.py`, Test `app/tests/test_dokumente.py`

**Interfaces:**
- Consumes: `web.route`, `web.Antwort`, `db.*`
- Produces: `dateityp(kopf: bytes) -> str | None` (`%PDF-` → `application/pdf`, `\x89PNG\r\n\x1a\n` → `image/png`, `\xff\xd8\xff` → `image/jpeg`) · `upload_speichern(roh: bytes, dateiname: str) -> dict` (legt `uploads/<hex32>` an) · `uploads_aufraeumen(max_alter_s=86400)` · `dokument_anlegen(conn, daten: dict) -> int` (verschiebt den Upload nach `dateien/<datei_id>`, bei `abrechnung` zusätzlich einen Eintrag in `abrechnungen`) · `dokument_liste(conn, q, kategorie, jahr, vertrag, art, nur_abrechnungen) -> list[dict]` (jedes Element mit `abrechnung` oder None) · Routen für `/api/uploads`, `/api/dokumente*`

Regeln:
- Die Suche `q` durchsucht `titel`, `stichworte`, `notiz` und den Anbieter des verknüpften Vertrags, ohne Rücksicht auf Groß-/Kleinschreibung, mit LIKE und escapten `%`/`_`.
- `jahr` filtert nach `datum`.
- Bei einer Abrechnung prüft die Art den Zeitraum: Arten mit `zeitraum='monat'` verlangen `monat` (dann `jahr = int(monat[:4])`), Arten mit `zeitraum='jahr'` verlangen `jahr`. `brutto_cent` und `arbeitgeber` werden nur bei `hat_brutto` gespeichert. Bei `ist_einkommen` muss `betrag_cent >= 0` sein.
- Datei-Auslieferung: `Content-Type` aus der DB, `Content-Disposition: inline|attachment; filename*=UTF-8''…`, zusätzlich `Content-Security-Policy: sandbox`.

- [ ] **Step 1: Failing tests:** `test_upload_pdf_ok` · `test_upload_falscher_typ_415` (Bytes `MZ…` mit Name `x.pdf`; danach ist `uploads/` leer) · `test_upload_zu_gross_413` · `test_dokument_anlegen_datei_verschoben` · `test_dokument_loeschen_entfernt_datei` · `test_suche_ueber_anbieter` · `test_suche_prozent_literal` · `test_abrechnung_gehalt_monat_pflicht_400` · `test_abrechnung_gehalt_jahr_abgeleitet` (`monat="2026-11"` → `jahr==2026`) · `test_abrechnung_nebenkosten_negativ_ok` · `test_einkommen_negativ_400` · `test_datei_download_header` · `test_uploads_aufraeumen`
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Dokumente und Abrechnungen`

### Task 7: Finanzen

**Files:** Create `app/pv/finanzen.py`, Test `app/tests/test_finanzen.py`

**Interfaces:**
- Consumes: `fristen.jahresbetrag_cent`, `db.verbindung`
- Produces:
  - `fixkosten(conn, heute) -> {"jahr_cent", "monat_cent", "kategorien": [{"kategorie", "jahr_cent", "monat_cent"}]}`. Es zählt ein Vertrag mit `beginn <= heute`, der `aktiv` ist oder `gekuendigt` mit `gekuendigt_zum >= heute`. `monat_cent = round(jahr_cent / 12)`.
  - `einkommen_monate(conn, jahr, heute) -> list` mit 12 Einträgen `{"monat", "netto_cent", "brutto_cent", "fehlt"}`. `netto_cent` ist die Summe aller Einkommens-Arten, `brutto_cent` die Summe der Bruttowerte (sonst None). `fehlt` ist True, wenn der Monat ≤ dem aktuellen Monat liegt und keine Gehaltsabrechnung hat; Monate in der Zukunft haben `fehlt=False` und `netto_cent=None`.
  - `uebrig(conn, heute) -> {"letzter_monat", "letzter_monat_cent", "schnitt12_cent", "monate_mit_daten"}`. `letzter_monat` ist der späteste Monat ≤ heute mit Einkommen. Der Schnitt läuft über die Monate mit Einkommen im Fenster [letzter_monat − 11, letzter_monat]; Monate ohne Einkommen zählen nicht mit. Beide Werte sind Einkommen minus `fixkosten.monat_cent`. Ohne Einkommen ist alles None bzw. 0.
  - `jahressummen(conn, jahr) -> [{"art", "summe_cent", "brutto_summe_cent", "anzahl"}]`
  - `jahresvergleich(conn) -> [{"art", "jahre": {jahr: summe_cent}}]` (nur Arten, die kein Einkommen sind)
  - Route `GET /api/finanzen`

- [ ] **Step 1: Failing tests** (heute = 2026-12-09): `test_fixkosten_umrechnung` (1999 monatlich + 12000 jährlich + 9000 vierteljährlich → `jahr_cent == 23988+12000+36000 == 71988`, `monat_cent == 5999`) · `test_fixkosten_gekuendigt_bis_enddatum` (gekündigt zum 2026-12-31 zählt, zum 2026-11-30 nicht) · `test_fixkosten_beginn_zukunft_zaehlt_nicht` · `test_zwei_gehaelter_ein_monat_addiert` · `test_fehlt_markierung` (Gehalt nur für 2026-10 → Nov und Dez `fehlt`, Jan bis Sep `fehlt`, Okt nicht) · `test_uebrig_schnitt_ohne_luecken` (Okt 300000, Nov 360000, Fixkosten 100000/Monat → letzter Monat 260000, Schnitt 230000, `monate_mit_daten == 2`) · `test_uebrig_ohne_einkommen` · `test_jahresvergleich_vorzeichen` (Nebenkosten 2025 −12000, 2026 +5000)
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Finanzübersicht`

### Task 8: Mail, Erinnerungen, Startseite

**Files:** Create `app/pv/mail.py`, Modify `app/app.py` (Hintergrund-Thread), Test `app/tests/test_mail.py`

**Interfaces:**
- Consumes: `vertraege.vertrag_liste`, `vertraege.fristen_naechste`, `finanzen.fixkosten`, `finanzen.uebrig`, `db.*`
- Produces:
  - `mail_senden(betreff: str, text: str) -> None`. Port 465 → `smtplib.SMTP_SSL`, sonst `SMTP` + `starttls`, jeweils mit `ssl.create_default_context()` und Timeout 30 s. Ist nichts eingerichtet → `ApiFehler(400)`. SMTP-Fehler → `ApiFehler(502, Text)`.
  - `erinnerungen_pruefen(heute: date) -> int` (Anzahl gesendeter Mails). Für jeden Vertrag mit `art=='befristet'`, `erinnerung==1` und `tage_bis` ≤ 28 gilt: Stufe = 7, wenn `tage_bis <= 7`, sonst 28. Gesendet wird, wenn für (vertrag_id, kuendigen_bis) weder diese Stufe noch Stufe 7 eingetragen ist. Bei Stufe 7 werden 28 und 7 eingetragen. Nach jedem Lauf wird `fristen_letzte_pruefung` gesetzt. Bei Fehlern wird `mail_letzter_fehler(_am)` gesetzt und **nichts** eingetragen; ein erfolgreicher Versand löscht den Fehler.
  - Mailtext: Betreff `Kündigungsfrist: <bezeichnung> bis <TT.MM.JJJJ>`, im Text Anbieter, Vertragsnummer, Laufzeitende, „kündigen bis“, verbleibende Tage.
  - `warnungen(conn, heute, jetzt: float) -> list[str]`. Mögliche Warnungen: Mailfehler (mit Datum); Mail nicht eingerichtet, obwohl Verträge mit Erinnerung existieren; `status/sicherung.json` fehlt oder `zeit` ist älter als 36 h; `lokal_ok` oder `extern_ok` ist false (mit `meldung`); `fristen_letzte_pruefung` älter als 26 h.
  - Format von `status/sicherung.json` (wird in Task 14 geschrieben): `{"zeit": "<ISO mit Zeitzone>", "lokal_ok": bool, "extern_ok": bool, "meldung": str}`
  - Routen `GET /api/start` (neueste_dokumente = 5) und `/api/einstellungen/mail*`
  - `app.py`: Hintergrund-Thread, der 60 s nach dem Start und dann stündlich `erinnerungen_pruefen(date.today())` und `uploads_aufraeumen()` ausführt. Ausnahmen werden protokolliert und brechen den Thread nicht ab.

- [ ] **Step 1: Failing tests** (`smtplib.SMTP`/`SMTP_SSL` durch eine Fake-Klasse ersetzt, die Nachrichten sammelt oder eine Ausnahme wirft): `test_stufe_28` (tage_bis 22 → 1 Mail) · `test_keine_doppelte_mail` (zweiter Lauf → 0) · `test_stufe_7_nach_28` (erst 22 Tage, dann 6 Tage → insgesamt 2) · `test_verpasste_28_nur_eine_mail` (direkt 5 Tage → 1 Mail, zweiter Lauf 0) · `test_erinnerung_aus_keine_mail` · `test_unbefristet_keine_mail` · `test_smtp_fehler_warnung_und_retry` (Fehler → Warnung, nichts eingetragen; nächster Lauf ok → Mail gesendet, Warnung weg) · `test_passwort_nie_ausgeliefert` · `test_warnung_sicherung_alt_oder_fehlend` · `test_warnung_extern_fehlgeschlagen` · `test_start_liefert_alle_felder`
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Erinnerungen und Startseite`

### Task 9: Kommandozeile (Passwort, Schnappschuss)

**Files:** Modify `app/app.py`, Test `app/tests/test_cli.py`

**Interfaces:**
- Produces:
  - `python3 app.py --daten DIR --passwort-setzen` fragt das Passwort zweimal mit `getpass` ab, setzt es und beendet sich mit Exit 0. Bei Fehlern gibt es Exit 1 mit deutschem Text.
  - `python3 app.py --daten DIR --schnappschuss ZIEL.db` erzeugt eine konsistente Kopie per `sqlite3.Connection.backup` und beendet sich. Wird in Task 14 vor jeder Sicherung aufgerufen.

- [ ] **Step 1: Failing tests:** `test_passwort_setzen_cli` (`getpass` gepatcht, danach klappt `auth.anmelden`) · `test_passwort_ungleich_exit1` · `test_schnappschuss_lesbar` (enthält die angelegten Verträge)
- [ ] **Step 2:** Tests ausführen → FAIL
- [ ] **Step 3:** Implementieren
- [ ] **Step 4:** Tests ausführen → PASS
- [ ] **Step 5:** Commit `feat: Kommandozeile`

### Task 10: Oberfläche

**Files:** Create `app/static/index.html`, `app.js`, `style.css`, `manifest.webmanifest`, `icon-192.png`. Zusätzlich die Konfiguration `privatverwaltung-test` in `.claude/launch.json` (Port 8091, Datenordner im Scratchpad).

**Interfaces:**
- Consumes: alle Routen aus der Tabelle „HTTP-Schnittstelle“. Jeder `fetch` setzt `X-PV: 1` und `credentials: 'same-origin'`; bei 401 wird die Login-Ansicht gezeigt.

Vorgaben:
- Hash-Routing: `#/start`, `#/vertraege`, `#/vertraege/{id}`, `#/dokumente`, `#/abrechnungen`, `#/finanzen`, `#/einstellungen`.
- Fürs Handy zuerst gestaltet, ab 900 px breiter. Eigene Grundfarbe, damit die App nicht mit der Vereins-App verwechselt wird.
- Formulare nehmen Beträge im Format `12,99` an, intern Cent.
- **Start:** Warnungen ganz oben (rot), Fristenkarten (Bezeichnung, „kündigen bis TT.MM.JJJJ“, „noch X Tage“, ab ≤ 28 Tage gelb, ab ≤ 7 Tage rot), Fixkosten Monat/Jahr, „übrig“ (letzter Monat + Ø 12 Monate), 5 neueste Dokumente, „zuletzt geprüft …“.
- **Vertrag-Formular:** Bei „Verlängerung“ gibt es die Wahl zwischen „um [n] Monate“ und „unbefristet, jederzeit mit Frist kündbar“ (→ 0). Bei `status=gekuendigt` erscheint das Datumsfeld. Die Detailansicht zeigt die Fristinfo im Klartext, bei unbefristeten Verträgen „kündbar mit X Frist, frühestens zum …“, dazu die Dokumente und „Dokument hinzufügen“.
- **Upload:** zwei Knöpfe. „Datei wählen“ (`accept="application/pdf,image/jpeg,image/png"`) und „Foto aufnehmen“ (`accept="image/jpeg,image/png" capture="environment"`). Danach folgt das Metadaten-Formular; ist die gewählte Art eine Abrechnungsart, kommen die Felder der Art dazu (Monat- oder Jahr-Eingabe, Betragsbezeichnung aus `betrag_bezeichnung`, bei `hat_brutto` Brutto und Arbeitgeber). Bei Arten, die kein Einkommen sind, gibt es die Umschaltung „Nachzahlung / Guthaben“ statt eines Minuszeichens.
- **Finanzen:** Jahresauswahl, Tabelle Fixkosten nach Kategorie, 12-Monats-Tabelle Netto/Brutto mit „fehlt“, Jahressummen, Jahresvergleich. Tabellen reichen, Diagramme sind nicht nötig.
- **Einstellungen:** Kategorien und Arten bearbeiten, Mail inklusive Test-Knopf, Passwort ändern, Abmelden.
- Alle Ausgaben von Nutzertext laufen über `textContent` bzw. eine Escape-Funktion. Kein `innerHTML` mit Daten.

- [ ] **Step 1:** Seiten bauen
- [ ] **Step 2:** `app/tests/beispieldaten.py DATENORDNER PASSWORT` schreiben: Es ruft `db.init`, `auth.passwort_setzen` auf und legt drei Verträge, zwei Dokumente und eine Gehaltsabrechnung an. Das Testpasswort wird zufällig erzeugt und nur in einer Datei im Scratchpad abgelegt, nicht im Repo. Testserver auf Port 8091 starten und mit dem eingebauten Browser in Desktop- und Handybreite (375 px) durchklicken: anmelden; Vertrag aus `test_befristet_erste_periode` anlegen → Startseite zeigt „kündigen bis 31.12.2026“; PDF hochladen und dem Vertrag zuordnen; Gehaltsabrechnung Nov 2026 anlegen → Finanzen zeigt Netto und „fehlt“ für Dezember; falschen Dateityp hochladen → Fehlermeldung sichtbar; Abmelden.
- [ ] **Step 3:** Konsole ohne Fehler (`read_console_messages`), keine horizontale Scrollleiste bei 375 px
- [ ] **Step 4:** Commit `feat: Oberfläche`

### Task 11: Bestandsaufnahme Pi und VPS (nur lesen)

**Files:** Create `server/bestandsaufnahme-pi.sh`, `server/bestandsaufnahme-vps.sh`. Beide geben nur aus und ändern nichts; **private Schlüssel werden herausgefiltert** (`grep -v -i privatekey`).

- Pi: `python3 --version`, `lsblk -o NAME,SIZE,MODEL,SERIAL,TYPE,MOUNTPOINTS`, `ls -l /dev/disk/by-id/`, `cat /proc/cpuinfo | grep -m1 -i features` (AES vorhanden?), `cat /etc/wireguard/*.conf | grep -vi privatekey`, `wg show`, `nft list ruleset`, `apt-cache policy restic`, `free -h`, `vcgencmd get_throttled` (Unterspannung bei 3 Platten?).
- VPS: `cat /etc/os-release`, `cat /etc/wireguard/*.conf | grep -vi privatekey`, `wg show`, `sysctl net.ipv4.ip_forward`, `nft list ruleset; iptables -S; ufw status verbose` (was vorhanden ist), `sshd -T | grep -Ei 'subsystem|permitroot|passwordauth|match'`, `df -h`.

- [ ] **Step 1:** Skripte schreiben, `bash -n` auf beiden → keine Ausgabe
- [ ] **Step 2:** Besitzer kopiert und führt aus (`scp` + `ssh ... sudo bash`). Die Ausgaben werden hier eingefügt, **nicht** ins Repo committet.
- [ ] **Step 3:** Festhalten (in diesem Plan unter „Ergebnisse Bestandsaufnahme“ ergänzen): Python-Version, Gerätepfad der dritten Platte (`/dev/disk/by-id/...`), AES ja/nein (→ Cipher), Tunnel-IP des Pi, Firewall-Werkzeug des VPS, freie VPN-Adressen für Handy (Vorschlag `10.88.0.10`) und Laptop (`10.88.0.11`), Platz auf dem VPS. **Wenn Python < 3.11 oder es keine dritte Platte gibt: anhalten und den Besitzer fragen.**
- [ ] **Step 4:** Commit `chore: Bestandsaufnahme-Skripte`

### Task 12: Dritte Platte, Installation, Dienst, Firewall

**Files:** Create `server/privat-platte-einrichten.sh`, `server/privat-entsperren`, `server/privat-installieren.sh`, `server/privat-update.sh`, `server/privatverwaltung.service`. Modify `../pi-firewall.sh`.

Vorgaben:
- `privat-platte-einrichten.sh <by-id-Pfad>`:
  - **Abbruch**, wenn das Gerät gemountet ist, zu `/dev/md0`, `/dev/mmcblk0` oder der Vereinsplatte gehört oder bereits LUKS ist. Davor `lsblk` des Geräts zeigen und „PLATTE LÖSCHEN“ tippen lassen.
  - LUKS2 mit Label `privat`, `argon2id`. Cipher `aes-xts-plain64` bei AES, sonst `xchacha12,aes-adiantum-plain64` wie in `hdd-verschluesseln.sh`.
  - Header-Backup nach `/root/privat-luks-header-<ts>.img`, ext4, fstab-Zeile `/dev/mapper/privat /srv/privat ext4 defaults,noatime,noauto,nofail,x-systemd.device-timeout=1s 0 2`, `chattr +i /srv/privat` im leeren Zustand.
  - Am Ende deutlich ausgeben: Passphrase **nur selbst offline** aufbewahren, **nicht** beim Verein. Ohne sie ist alles weg, außer der VPS-Sicherung, die ein eigenes Passwort hat.
- `privat-entsperren` (→ `/usr/local/sbin`): `cryptsetup open` mit 3 Versuchen, `mount`, dann `systemctl start privatverwaltung privat-sicherung.timer`, Statuszeile ausgeben.
- `privatverwaltung.service`:
  - `User=privatv`, `ExecStart=/usr/bin/python3 /opt/privatverwaltung/app.py --host 0.0.0.0 --port 8090 --daten /srv/privat/daten`
  - `RequiresMountsFor=/srv/privat`, `ConditionPathIsMountPoint=/srv/privat`, `Restart=on-failure`
  - Härtung: `NoNewPrivileges`, `ProtectSystem=strict`, `ReadWritePaths=/srv/privat/daten`, `ProtectHome`, `PrivateTmp`
  - **Nicht** `enable`, der Dienst wird von `privat-entsperren` gestartet.
- `privat-installieren.sh`:
  - legt den Systembenutzer `privatv` an (ohne Login), installiert aus `~/privat-update/app` nach `/opt/privatverwaltung` (root:root 644/755), legt `/srv/privat/daten` (privatv, 700) an und installiert Unit und `privat-entsperren`
  - setzt das Startpasswort über `sudo -u privatv python3 app.py --daten … --passwort-setzen`
  - hängt an `/usr/local/sbin/hdd-entsperren` **idempotent** (über eine Markerzeile) an: `[ -e /dev/mapper/privat ] || echo "Hinweis: Private Verwaltung ist noch gesperrt → sudo privat-entsperren"`. Vorher Sicherheitskopie.
- `privat-update.sh`: wie `app-update.sh` (py_compile, Backup, install, Neustart, Rücknahme bei Fehler), aber nur `/opt/privatverwaltung` und Dienst `privatverwaltung`. Ist `/srv/privat` nicht gemountet → Abbruch mit Hinweis.
- `pi-firewall.sh` bekommt im Set-Stil zwei Regeln: `ip saddr 192.168.1.0/24 tcp dport 8090 accept` und `iifname "wg0" ip saddr { <Handy-IP>, <Laptop-IP> } tcp dport 8090 accept` (IPs aus Task 11). Sonst bleibt alles unverändert, ebenso die Rücknahme-Logik. In die Testanweisung kommt zusätzlich `http://192.168.1.110:8090` aus dem Heimnetz.

- [ ] **Step 1:** Skripte schreiben, `bash -n` auf allen → keine Ausgabe
- [ ] **Step 2:** Mit dem Besitzer ausführen, in dieser Reihenfolge: Platte einrichten → installieren → `sudo privat-entsperren` → `sudo bash ~/pi-firewall.sh`
- [ ] **Step 3: Prüfen:** Im Browser vom PC `http://192.168.1.110:8090` → Login funktioniert. `systemctl is-active mitgliederverwaltung` → `active`, die Vereins-App ist über server.ajaction.cloud weiter erreichbar. `ls /srv/hdd` zeigt nichts von der privaten App. `sudo reboot`, danach `sudo hdd-entsperren` → der Hinweis auf `privat-entsperren` erscheint.
- [ ] **Step 4:** Commit `feat: Pi-Einrichtung`

### Task 13: Zugriff unterwegs (WireGuard über den VPS)

> **Zurückgestellt (Besitzer, 09.12.2026):** vorerst nur Heimnetz. Skripte bleiben im Repo, werden aber nicht ausgeführt; die `wg0`-Regel für Port 8090 ist aus `pi-firewall.sh` wieder entfernt. Die Sicherung auf den VPS (Task 14) bleibt.

**Files:** Create `server/vps-geraete.sh`. Modify die Pi-WireGuard-Konfiguration per Skriptabschnitt in `server/privat-installieren.sh` oder in einem eigenen `server/pi-wg-geraete.sh`, je nachdem, was Task 11 zeigt.

Vorgaben:
- Auf dem VPS je Gerät einen Peer anlegen (Schlüssel werden **auf dem VPS** erzeugt). Die Client-Konfiguration kommt nach `/root/wg-<gerät>.conf` (600) und wird zusätzlich mit `qrencode -t ansiutf8` als QR-Code angezeigt. In der Client-Konfiguration ist `AllowedIPs = <Pi-Tunnel-IP>/32` (Split-Tunnel), dazu `PersistentKeepalive = 25`.
- VPS-Weiterleitung: `ip_forward=1` und Forward-Regeln, die **nur** `wg0 → wg0` von den Geräte-IPs zu `<Pi-Tunnel-IP>` auf `tcp/8090` erlauben. Alles andere aus diesen Quellen wird verworfen, und es gibt **keine** DNAT- oder Portfreigabe nach außen. Werkzeug je nach Task 11 (nftables bzw. ufw). Rücknahme-Muster mit Bestätigung.
- Pi: Die `AllowedIPs` des VPS-Peers werden um die Geräte-IPs erweitert, damit die Antworten zurück durch den Tunnel gehen. Vorher Sicherheitskopie, Rücknahme-Muster, und der Tunnel der Vereins-App muss danach weiterlaufen.

- [ ] **Step 1:** Skripte schreiben, `bash -n` → keine Ausgabe
- [ ] **Step 2:** Mit dem Besitzer ausführen, den QR-Code mit der WireGuard-App auf dem Handy scannen
- [ ] **Step 3: Prüfen:** Handy im Mobilfunk mit aktivem VPN → `http://<Pi-Tunnel-IP>:8090` lädt die Anmeldeseite. Ohne VPN → nicht erreichbar. Von außen gibt `curl -m 5 http://31.70.86.83:8090` Timeout bzw. Verbindungsfehler. https://server.ajaction.cloud funktioniert weiter.
- [ ] **Step 4:** Commit `feat: VPN-Zugang`

### Task 14: Sicherungen

**Files:** Create `server/vps-sicherungsziel.sh`, `server/privat-sicherung-einrichten.sh`, `server/privat-sicherung.sh`, `server/privat-sicherung.service`, `server/privat-sicherung.timer`

Vorgaben:
- **VPS (`vps-sicherungsziel.sh`):** Benutzer `privatsicherung` ohne Shell. Ein `Match User privatsicherung`-Block in einer eigenen Datei `/etc/ssh/sshd_config.d/40-privatsicherung.conf` mit `ChrootDirectory /srv/privatsicherung`, `ForceCommand internal-sftp`, `AllowTcpForwarding no`, `X11Forwarding no`, `PasswordAuthentication no`. Beschreibbar ist nur `/srv/privatsicherung/repo`. In `authorized_keys` steht `from="<Pi-Tunnel-IP>",restrict` vor dem Pi-Schlüssel. Vor `reload` läuft `sshd -t`.
- **Pi (`privat-sicherung-einrichten.sh`):**
  - `apt install restic`
  - Ed25519-Schlüssel nach `/srv/privat/geheim/vps_sicherung`, `known_hosts` für den VPS über die Tunnel-IP
  - zufälliges restic-Passwort (32 Byte, base64) nach `/srv/privat/geheim/restic-passwort` (600)
  - `restic init` für `/srv/privat/sicherungen/restic` und `sftp:privatsicherung@10.88.0.1:/repo`
  - **gibt das Passwort einmal groß aus**, mit dem Hinweis „offline aufschreiben, nicht beim Verein“. Weiter geht es erst nach Eingabe von „notiert“.
- **`privat-sicherung.sh`** (als root):
  1. `python3 app.py --daten … --schnappschuss /srv/privat/sicherungen/privat.db`
  2. `restic backup` von `/srv/privat/daten` (ohne `privat.db*` und `uploads/`) plus Schnappschuss ins lokale Repo, danach `forget --keep-daily 14 --keep-weekly 8 --keep-monthly 24 --prune` sonntags
  3. dasselbe ins VPS-Repo mit `--keep-daily 7 --keep-weekly 8 --keep-monthly 24`
  4. Status nach `/srv/privat/daten/status/sicherung.json` schreiben, im Format aus Task 8, `chown privatv`. Schlägt Schritt 3 fehl, laufen 1 und 2 trotzdem, dann `extern_ok:false` mit `meldung`. Der Exit-Code ist ≠ 0, wenn irgendetwas fehlschlug.
  - Das externe Repo steht in der Variablen `EXTERN_REPO` mit dem Standard oben; die Umgebungsvariable `PRIVAT_EXTERN_REPO` überschreibt sie (nur für den Fehlertest).
- **Timer:** täglich 03:30 mit `RandomizedDelaySec=15min` und `Persistent=true`. Die Unit hat `ConditionPathIsMountPoint=/srv/privat`.

- [ ] **Step 1:** Skripte schreiben, `bash -n` → keine Ausgabe
- [ ] **Step 2:** Mit dem Besitzer ausführen: zuerst das VPS-Ziel, dann die Einrichtung auf dem Pi, dann `sudo systemctl start privat-sicherung.service`
- [ ] **Step 3: Prüfen:**
  - `restic snapshots` zeigt je einen Snapshot lokal und auf dem VPS.
  - **Probe-Wiederherstellung:** `restic restore latest --target /tmp/probe` vom VPS-Repo; die Datenbank öffnet sich und enthält die Verträge. Danach `/tmp/probe` löschen.
  - Als `privatsicherung` ist `ssh` ohne SFTP nicht möglich, und außerhalb von `/repo` lässt sich nichts schreiben.
  - Fehlertest: `sudo PRIVAT_EXTERN_REPO=sftp:privatsicherung@10.88.0.254:/repo bash privat-sicherung.sh` → die lokale Sicherung entsteht, der Exit-Code ist ≠ 0, und die Startseite der App zeigt „Sicherung außer Haus fehlgeschlagen“. Danach einmal normal ausführen, und die Warnung verschwindet.
- [ ] **Step 4:** Commit `feat: Sicherungen`

### Task 15: Abnahme

- [ ] **Step 1:** `python -m unittest discover -s tests -v` lokal → alle PASS
- [ ] **Step 2:** Auf dem Pi mit echten Daten: Mail-Einstellungen eintragen → Test-Mail kommt an. Einen Vertrag mit „kündigen bis“ in ≤ 28 Tagen anlegen → innerhalb einer Stunde kommt die Erinnerung, die Startseite zeigt „zuletzt geprüft“ mit aktueller Zeit.
- [ ] **Step 3:** Prüfliste gegen KONZEPT.md: kein Zugriff aus dem Internet (Task 13), Vereins-App unverändert (Task 12), Sicherung wiederherstellbar (Task 14), Passphrase und restic-Passwort sind beim Besitzer notiert (nachfragen).
- [ ] **Step 4:** Kurze Bedienungsanleitung `privatverwaltung/ANLEITUNG.md`: Neustart → `hdd-entsperren` + `privat-entsperren`, Update einspielen, Wiederherstellen aus der Sicherung, neues Gerät für VPN hinzufügen. Commit `docs: Anleitung`.

---

## Rückfragen / Entscheidungen von Claude in diesem Plan

- Abrechnungszeitraum nur **Monat oder Jahr**, keine freien Zeiträume (z. B. 01.07.–30.06.).
- Passwort mindestens **12** Zeichen (die Vereins-App hat 8).
- Die Sicherung läuft mit **restic**, extern über einen SFTP-only-Benutzer auf dem VPS. Kompromiss: Der Pi könnte alte Stände auf dem VPS löschen, aber sonst nichts tun. Ein Append-only-Ziel (rest-server) wäre strenger, braucht aber einen Dienst auf dem VPS und manuelles Aufräumen.
- Wird ein Vertrag gelöscht, **bleiben seine Dokumente erhalten** und verlieren nur die Zuordnung.
- Zugriff unterwegs über die Pi-Tunnel-IP (z. B. `http://10.88.0.2:8090`), zu Hause zusätzlich über `http://192.168.1.110:8090`.
