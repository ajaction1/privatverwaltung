import shutil
import tempfile
import unittest

from pv import db


class DatenTest(unittest.TestCase):
    """Jeder Test bekommt einen frischen, leeren Datenordner."""

    def setUp(self):
        self.daten_dir = tempfile.mkdtemp(prefix="pv-test-")
        db.init(self.daten_dir)

    def tearDown(self):
        shutil.rmtree(self.daten_dir, ignore_errors=True)


class ServerTest(DatenTest):
    """Startet den Webserver auf einem freien Port; self.anfrage() spricht ihn an."""
    PASSWORT = "test-passwort-lang"

    def setUp(self):
        super().setUp()
        import threading
        from pv import auth, web
        web.PROTOKOLL = False
        alt = auth.PBKDF2_ITERATIONEN
        auth.PBKDF2_ITERATIONEN = 1000  # Tests beschleunigen; die echte Zahl prüft test_auth
        self.addCleanup(setattr, auth, "PBKDF2_ITERATIONEN", alt)
        auth.fehlversuche_zuruecksetzen()
        auth.passwort_setzen(self.PASSWORT)
        self.server = web.server_starten("127.0.0.1", 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.cookie = None

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def anfrage(self, methode, pfad, json=None, roh=None, header=None, csrf=True):
        import http.client
        import json as _json
        h = dict(header or {})
        body = None
        if json is not None:
            body = _json.dumps(json).encode()
            h["Content-Type"] = "application/json"
        elif roh is not None:
            body = roh
        if csrf and methode != "GET":
            h["X-PV"] = "1"
        if self.cookie:
            h["Cookie"] = "sid=" + self.cookie
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(methode, pfad, body=body, headers=h)
        r = c.getresponse()
        daten = r.read()
        c.close()
        try:
            inhalt = _json.loads(daten) if r.getheader("Content-Type", "").startswith("application/json") else daten
        except ValueError:
            inhalt = daten
        return r.status, r, inhalt

    def einloggen(self):
        status, r, _ = self.anfrage("POST", "/api/auth/anmelden", json={"passwort": self.PASSWORT})
        assert status == 200, status
        self.cookie = r.getheader("Set-Cookie").split(";")[0].split("=", 1)[1]
