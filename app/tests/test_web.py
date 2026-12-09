import json
import unittest

from tests.hilfen import ServerTest


class WebTest(ServerTest):
    def test_status_ohne_sitzung(self):
        status, _, body = self.anfrage("GET", "/api/auth/status")
        self.assertEqual((status, body), (200, {"angemeldet": False}))

    def test_status_mit_sitzung(self):
        self.einloggen()
        self.assertEqual(self.anfrage("GET", "/api/auth/status")[2], {"angemeldet": True})

    def test_api_ohne_sitzung_401(self):
        status, _, body = self.anfrage("GET", "/api/irgendwas")
        self.assertEqual(status, 401)
        self.assertIn("fehler", body)

    def test_unbekannte_route_404(self):
        self.einloggen()
        status, _, body = self.anfrage("GET", "/api/gibtsnicht")
        self.assertEqual(status, 404)
        self.assertIn("fehler", body)

    def test_post_ohne_x_pv_403(self):
        status, _, _ = self.anfrage("POST", "/api/auth/anmelden", json={"passwort": self.PASSWORT},
                                    csrf=False)
        self.assertEqual(status, 403)

    def test_anmelden_setzt_cookie(self):
        status, r, _ = self.anfrage("POST", "/api/auth/anmelden", json={"passwort": self.PASSWORT})
        self.assertEqual(status, 200)
        c = r.getheader("Set-Cookie")
        for teil in ("sid=", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(teil, c)

    def test_anmelden_falsch_401(self):
        self.assertEqual(self.anfrage("POST", "/api/auth/anmelden", json={"passwort": "x"})[0], 401)

    def test_abmelden(self):
        self.einloggen()
        status, r, _ = self.anfrage("POST", "/api/auth/abmelden")
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", r.getheader("Set-Cookie"))
        self.assertEqual(self.anfrage("GET", "/api/auth/status")[2], {"angemeldet": False})

    def test_passwort_aendern(self):
        self.einloggen()
        status, _, _ = self.anfrage("POST", "/api/auth/passwort",
                                    json={"alt": self.PASSWORT, "neu": "ganz-neues-passwort"})
        self.assertEqual(status, 200)
        self.assertEqual(self.anfrage("GET", "/api/auth/status")[2], {"angemeldet": True})

    def test_passwort_aendern_ohne_sitzung_401(self):
        status, _, _ = self.anfrage("POST", "/api/auth/passwort", json={"alt": "a", "neu": "b"})
        self.assertEqual(status, 401)

    def test_sicherheitsheader(self):
        _, r, _ = self.anfrage("GET", "/api/auth/status")
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        self.assertEqual(r.getheader("Referrer-Policy"), "same-origin")

    def test_static_index(self):
        status, r, body = self.anfrage("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"<!DOCTYPE html>", body)

    def test_static_traversal(self):
        for pfad in ("/../app.py", "/%2e%2e/app.py", "/..%5capp.py", "/static/../pv/auth.py"):
            status, _, body = self.anfrage("GET", pfad)
            self.assertNotIn(b"import", body, pfad)

    def test_kaputtes_json_400(self):
        status, _, body = self.anfrage("POST", "/api/auth/anmelden", roh=b"{kaputt",
                                       header={"Content-Type": "application/json"})
        self.assertEqual(status, 400)

    def test_schrift_als_woff2(self):
        import http.client
        for name in ("dm-sans.woff2", "montserrat.woff2"):
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            c.request("GET", "/schriften/" + name)
            r = c.getresponse()
            daten = r.read()
            c.close()
            self.assertEqual(r.status, 200, name)
            self.assertEqual(r.getheader("Content-Type"), "font/woff2", name)
            self.assertEqual(daten[:4], b"wOF2", name)

    def test_zu_grosser_body_mit_daten_413(self):
        self.einloggen()
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.putrequest("POST", "/api/uploads")
        groesse = 26 * 1024 * 1024
        c.putheader("Content-Length", str(groesse))
        c.putheader("X-PV", "1")
        c.putheader("X-Dateiname", "gross.pdf")
        c.putheader("Cookie", "sid=" + self.cookie)
        c.endheaders()
        block = b"%PDF" + b"0" * (1024 * 1024 - 4)
        for _ in range(26):
            c.send(block)
        r = c.getresponse()
        self.assertEqual(r.status, 413)
        self.assertIn("25 MB", json.loads(r.read())["fehler"])
        c.close()

    def test_zu_grosser_body_413(self):
        self.einloggen()
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.putrequest("POST", "/api/uploads")
        c.putheader("Content-Length", str(100 * 1024 * 1024))  # riesig: sofort ablehnen, nicht lesen
        c.putheader("X-PV", "1")
        c.putheader("Cookie", "sid=" + self.cookie)
        c.endheaders()
        r = c.getresponse()
        self.assertEqual(r.status, 413)
        c.close()


if __name__ == "__main__":
    unittest.main()
