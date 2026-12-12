"""Private Verwaltung – Verträge, Dokumente und Abrechnungen.

Start:   python app.py --daten ./daten                 (nur auf diesem PC, Port 8090)
         python app.py --daten ./daten --host 0.0.0.0  (im Netzwerk erreichbar)
Sonder:  python app.py --daten ./daten --passwort-setzen
         python app.py --daten ./daten --schnappschuss ZIEL.db
"""
import argparse
import getpass
import os
import signal
import sqlite3
import sys
import threading
import time
import traceback

import pv.dokumente  # noqa: F401  (registriert Routen)
import pv.finanzen  # noqa: F401
import pv.mail  # noqa: F401
import pv.vertraege  # noqa: F401
from pv import auth, db, fristen, web

PRUEF_ABSTAND = 3600


def hintergrund_lauf():
    """Erinnerungen prüfen und alte Uploads aufräumen; Fehler dürfen den Server nie stoppen."""
    try:
        n = pv.mail.erinnerungen_pruefen(fristen.heute())
        if n:
            print(f"{n} Erinnerung(en) verschickt.", flush=True)
    except Exception:
        traceback.print_exc()
    try:
        pv.dokumente.uploads_aufraeumen()
    except Exception:
        traceback.print_exc()


def _hintergrund():
    time.sleep(60)
    while True:
        hintergrund_lauf()
        time.sleep(PRUEF_ABSTAND)


def _passwort_setzen():
    erstes = getpass.getpass("Neues Passwort (mind. 12 Zeichen): ")
    zweites = getpass.getpass("Passwort wiederholen: ")
    if erstes != zweites:
        print("Die beiden Eingaben stimmen nicht überein. Nichts geändert.", file=sys.stderr)
        return 1
    try:
        auth.passwort_setzen(erstes)
    except auth.ApiFehler as e:
        print(e.text, file=sys.stderr)
        return 1
    print("Passwort gesetzt. Alle bisherigen Anmeldungen sind beendet.")
    return 0


def _schnappschuss(ziel):
    tmp = ziel + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    quelle, kopie = sqlite3.connect(db.pfad(db.DB_NAME), timeout=30), sqlite3.connect(tmp)
    try:
        quelle.backup(kopie)
    finally:
        kopie.close()
        quelle.close()
    os.replace(tmp, ziel)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Private Verwaltung")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--daten", default="daten", help="Datenordner")
    p.add_argument("--passwort-setzen", action="store_true", help="Passwort setzen und beenden")
    p.add_argument("--schnappschuss", metavar="ZIEL", help="konsistente Kopie der Datenbank anlegen und beenden")
    args = p.parse_args(argv)
    db.init(args.daten)
    if args.passwort_setzen:
        return _passwort_setzen()
    if args.schnappschuss:
        return _schnappschuss(args.schnappschuss)

    server = web.server_starten(args.host, args.port)
    threading.Thread(target=_hintergrund, daemon=True).start()
    print(f"Private Verwaltung läuft auf http://{args.host}:{args.port}  (Beenden mit Strg+C)", flush=True)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
