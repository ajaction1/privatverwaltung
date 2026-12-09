"""Private Verwaltung – Verträge, Dokumente und Abrechnungen.

Start:   python app.py --daten ./daten               (nur auf diesem PC, Port 8090)
         python app.py --daten ./daten --host 0.0.0.0 (im Netzwerk erreichbar)
"""
import argparse
import signal
import sys
import threading

from pv import db, web


def main(argv=None):
    p = argparse.ArgumentParser(description="Private Verwaltung")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--daten", default="daten", help="Datenordner")
    args = p.parse_args(argv)
    db.init(args.daten)
    server = web.server_starten(args.host, args.port)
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
