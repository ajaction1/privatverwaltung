import unittest
from unittest import mock

from pv import auth, db
from tests.hilfen import DatenTest

PW = "richtig-langes-pw"


class AuthTest(DatenTest):
    def setUp(self):
        super().setUp()
        auth.fehlversuche_zuruecksetzen()
        auth.passwort_setzen(PW)

    def test_hash_nicht_klartext(self):
        with db.verbindung() as conn:
            gespeichert = db.einstellung(conn, "passwort_hash")
        self.assertNotIn(PW, gespeichert)
        self.assertTrue(gespeichert.startswith("pbkdf2_sha256$310000$"))

    def test_anmelden_richtig_falsch(self):
        self.assertTrue(auth.sitzung_gueltig(auth.anmelden(PW, "1.1.1.1")))
        with self.assertRaises(auth.ApiFehler) as e:
            auth.anmelden("falsch-falsch-falsch", "1.1.1.1")
        self.assertEqual(e.exception.status, 401)

    def test_ohne_passwort_keine_anmeldung(self):
        with db.verbindung() as conn:
            db.setze_einstellung(conn, "passwort_hash", None)
        with self.assertRaises(auth.ApiFehler) as e:
            auth.anmelden("", "1.1.1.1")
        self.assertEqual(e.exception.status, 401)

    def test_sperre_nach_5_fehlversuchen(self):
        for _ in range(5):
            with self.assertRaises(auth.ApiFehler):
                auth.anmelden("falsch-falsch-falsch", "2.2.2.2")
        with self.assertRaises(auth.ApiFehler) as e:
            auth.anmelden(PW, "2.2.2.2")
        self.assertEqual(e.exception.status, 429)
        self.assertTrue(auth.anmelden(PW, "3.3.3.3"))  # andere IP nicht betroffen

    def test_sitzung_ablauf(self):
        start = 1_000_000.0
        with mock.patch("pv.auth.time.time", return_value=start):
            token = auth.anmelden(PW, "1.1.1.1")
        with mock.patch("pv.auth.time.time", return_value=start + 8 * 3600 - 1):
            self.assertTrue(auth.sitzung_gueltig(token))  # verlängert
        with mock.patch("pv.auth.time.time", return_value=start + 2 * 8 * 3600 - 1):
            self.assertTrue(auth.sitzung_gueltig(token))
        with mock.patch("pv.auth.time.time", return_value=start + 3 * 8 * 3600):
            self.assertFalse(auth.sitzung_gueltig(token))

    def test_unbekanntes_token(self):
        self.assertFalse(auth.sitzung_gueltig(None))
        self.assertFalse(auth.sitzung_gueltig("gibtsnicht"))

    def test_abmelden(self):
        token = auth.anmelden(PW, "1.1.1.1")
        auth.abmelden(token)
        self.assertFalse(auth.sitzung_gueltig(token))

    def test_passwort_zu_kurz(self):
        with self.assertRaises(auth.ApiFehler) as e:
            auth.passwort_setzen("x" * 11)
        self.assertEqual(e.exception.status, 400)

    def test_passwort_aendern_beendet_andere_sitzungen(self):
        eigene = auth.anmelden(PW, "1.1.1.1")
        andere = auth.anmelden(PW, "1.1.1.1")
        auth.passwort_aendern(PW, "neues-langes-pw", eigene)
        self.assertTrue(auth.sitzung_gueltig(eigene))
        self.assertFalse(auth.sitzung_gueltig(andere))
        self.assertTrue(auth.anmelden("neues-langes-pw", "1.1.1.1"))

    def test_passwort_aendern_altes_falsch(self):
        eigene = auth.anmelden(PW, "1.1.1.1")
        with self.assertRaises(auth.ApiFehler) as e:
            auth.passwort_aendern("falsch-falsch-falsch", "neues-langes-pw", eigene)
        self.assertEqual(e.exception.status, 400)


if __name__ == "__main__":
    unittest.main()
