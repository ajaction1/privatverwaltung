# Private Verwaltung (AJ Privat)

Web-App für Verträge, Dokumente und Abrechnungen, genau ein Benutzer. Python mit Standardbibliothek, SQLite, Vanilla JS. Betrieb: `ANLEITUNG.md`, Hintergrund: `KONZEPT.md`.

## Befehle
```bash
cd app
python3 -m unittest discover -s tests -t .       # alle Tests, ca. 20 s
python3 -m unittest tests.test_fristen           # eine Datei
python3 app.py --daten ./daten                   # http://localhost:8090
```

## Aufbau
`app/pv/web.py` Server und Routing (`@route(methode, muster)`) · `auth.py` Anmeldung · `db.py` Schema · `vertraege.py`, `dokumente.py`, `finanzen.py` · `fristen.py` reine Datumslogik · `mail.py` Erinnerungen · `app/static/` Oberfläche · `server/` Einrichtung, Update, Sicherung

## Regeln
- Keine fremden Python-Pakete: Der Container hat kein venv, das Update kopiert nur Dateien.
- Kündigungsfristen folgen BGB § 188. Änderungen an `fristen.py` immer mit Tests (Monatsende, Schaltjahr).
- Neue Spalten in `NACHTRAEGE` in `db.py` eintragen. Bestehende Daten müssen erhalten bleiben.
- Sehr private Daten: keine echten Daten in Tests oder Commits, keine externen Dienste oder CDNs einbauen.
- Die App ist mit Absicht nur im Heimnetz erreichbar. Nicht ohne Auftrag öffnen.

## Server
Container 104, nach dem Push auf `main`:
`cd /root/privat-update && git pull && bash server/privat-update.sh`
Startet die neue Version nicht, holt das Skript die alte zurück.
