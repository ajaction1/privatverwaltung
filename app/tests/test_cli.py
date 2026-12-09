import os
import sqlite3
import unittest
from unittest import mock

import app
from pv import auth, db, mail
from tests.hilfen import DatenTest


class CliTest(DatenTest):
    def test_passwort_setzen_cli(self):
        with mock.patch("app.getpass.getpass", side_effect=["sehr-langes-pw", "sehr-langes-pw"]):
            self.assertEqual(app.main(["--daten", self.daten_dir, "--passwort-setzen"]), 0)
        auth.fehlversuche_zuruecksetzen()
        self.assertTrue(auth.anmelden("sehr-langes-pw", "1.1.1.1"))

    def test_passwort_ungleich_exit1(self):
        with mock.patch("app.getpass.getpass", side_effect=["sehr-langes-pw", "anderes-langes-pw"]):
            self.assertEqual(app.main(["--daten", self.daten_dir, "--passwort-setzen"]), 1)

    def test_passwort_zu_kurz_exit1(self):
        with mock.patch("app.getpass.getpass", side_effect=["kurz", "kurz"]):
            self.assertEqual(app.main(["--daten", self.daten_dir, "--passwort-setzen"]), 1)

    def test_schnappschuss_lesbar(self):
        with db.verbindung() as conn:
            conn.execute("INSERT INTO vertraege (bezeichnung, betrag_cent, rhythmus, beginn) "
                         "VALUES ('Strom', 5000, 'monatlich', '2025-01-01')")
        ziel = os.path.join(self.daten_dir, "kopie.db")
        self.assertEqual(app.main(["--daten", self.daten_dir, "--schnappschuss", ziel]), 0)
        conn = sqlite3.connect(ziel)
        try:
            self.assertEqual(conn.execute("SELECT bezeichnung FROM vertraege").fetchone()[0], "Strom")
        finally:
            conn.close()

    def test_hintergrund_lauf_faengt_fehler(self):
        with mock.patch("pv.mail.erinnerungen_pruefen", side_effect=RuntimeError("kaputt")):
            app.hintergrund_lauf()  # darf nicht werfen
        with mock.patch("pv.mail.erinnerungen_pruefen", return_value=0) as m:
            app.hintergrund_lauf()
        m.assert_called_once()


if __name__ == "__main__":
    unittest.main()
