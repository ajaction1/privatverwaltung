import os
import unittest

from pv import db
from tests.hilfen import DatenTest

KATEGORIEN = ["Versicherung", "Wohnen", "Energie", "Telefon & Internet", "Auto & Mobilität",
              "Abos & Mitgliedschaften", "Finanzen & Steuer", "Gesundheit", "Arbeit", "Sonstiges"]
ARTEN = [
    ("Gehaltsabrechnung", 1, 1, "monat", "Netto"),
    ("Sonstiges Einkommen", 1, 0, "monat", "Betrag"),
    ("Nebenkostenabrechnung", 0, 0, "jahr", "Nachzahlung/Guthaben"),
    ("Strom/Gas/Wasser-Abrechnung", 0, 0, "jahr", "Nachzahlung/Guthaben"),
    ("Steuerbescheid", 0, 0, "jahr", "Erstattung/Nachzahlung"),
    ("Sonstige Abrechnung", 0, 0, "jahr", "Betrag"),
]


class DbTest(DatenTest):
    def test_ordner_angelegt(self):
        for name in ("dateien", "uploads", "status"):
            self.assertTrue(os.path.isdir(os.path.join(self.daten_dir, name)))
        self.assertTrue(os.path.isfile(os.path.join(self.daten_dir, "privat.db")))

    def test_startlisten(self):
        with db.verbindung() as conn:
            kat = [r["name"] for r in conn.execute("SELECT name FROM kategorien ORDER BY sortierung")]
            arten = [tuple(r) for r in conn.execute(
                "SELECT name, ist_einkommen, hat_brutto, zeitraum, betrag_bezeichnung "
                "FROM abrechnungsarten ORDER BY sortierung")]
        self.assertEqual(kat, KATEGORIEN)
        self.assertEqual(arten, ARTEN)

    def test_init_zweimal_keine_duplikate(self):
        db.init(self.daten_dir)
        with db.verbindung() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM kategorien").fetchone()[0], 10)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM abrechnungsarten").fetchone()[0], 6)

    def test_einstellung_setzen_lesen_loeschen(self):
        with db.verbindung() as conn:
            self.assertEqual(db.einstellung(conn, "x", "std"), "std")
            db.setze_einstellung(conn, "x", "1")
        with db.verbindung() as conn:
            self.assertEqual(db.einstellung(conn, "x"), "1")
            db.setze_einstellung(conn, "x", None)
            self.assertIsNone(db.einstellung(conn, "x"))

    def test_rollback_bei_fehler(self):
        with self.assertRaises(RuntimeError):
            with db.verbindung() as conn:
                db.setze_einstellung(conn, "y", "1")
                raise RuntimeError
        with db.verbindung() as conn:
            self.assertIsNone(db.einstellung(conn, "y"))

    def test_alte_datenbank_bekommt_vertragsende(self):
        import shutil
        import sqlite3
        import tempfile
        alt_dir = tempfile.mkdtemp(prefix="pv-alt-")
        self.addCleanup(shutil.rmtree, alt_dir, True)
        conn = sqlite3.connect(os.path.join(alt_dir, "privat.db"))
        conn.executescript(db.SCHEMA.replace("    gekuendigt_zum TEXT, vertragsende TEXT,", "    gekuendigt_zum TEXT,"))
        conn.execute("INSERT INTO vertraege (bezeichnung, betrag_cent, beginn) VALUES ('Alt', 100, '2024-01-01')")
        conn.commit()
        conn.close()
        db.init(alt_dir)
        db.init(alt_dir)  # zweimal: darf nicht scheitern
        with db.verbindung() as conn:
            row = conn.execute("SELECT bezeichnung, vertragsende FROM vertraege").fetchone()
        self.assertEqual(tuple(row), ("Alt", None))
        db.init(self.daten_dir)

    def test_alte_datenbank_erlaubt_frist_zum_vertragsende(self):
        import shutil
        import sqlite3
        import tempfile
        alt_dir = tempfile.mkdtemp(prefix="pv-alt-")
        self.addCleanup(shutil.rmtree, alt_dir, True)
        alt_schema = db.SCHEMA.replace("    gekuendigt_zum TEXT, vertragsende TEXT,", "    gekuendigt_zum TEXT,")             .replace(",'vertragsende'))", "))")
        self.assertNotIn("'vertragsende'", alt_schema)
        conn = sqlite3.connect(os.path.join(alt_dir, "privat.db"))
        conn.executescript(alt_schema)
        conn.execute("INSERT INTO vertraege (bezeichnung, betrag_cent, beginn) VALUES ('Alt', 100, '2024-01-01')")
        conn.execute("INSERT INTO dokumente (titel, datei_id, datei_name, mime, vertrag_id) "
                     "VALUES ('Brief', 'x', 'b.pdf', 'application/pdf', 1)")
        conn.commit()
        conn.close()
        db.init(alt_dir)
        db.init(alt_dir)
        with db.verbindung() as conn:
            conn.execute("UPDATE vertraege SET frist_zum='vertragsende', vertragsende='2027-01-01'")
            self.assertEqual(conn.execute("SELECT bezeichnung, frist_zum FROM vertraege").fetchone()[:], ("Alt", "vertragsende"))
            conn.execute("DELETE FROM vertraege")  # Fremdschlüssel greift weiterhin
            self.assertIsNone(conn.execute("SELECT vertrag_id FROM dokumente").fetchone()[0])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.init(self.daten_dir)

    def test_fremdschluessel_aktiv(self):
        with db.verbindung() as conn:
            conn.execute("INSERT INTO dokumente (titel, datei_id, datei_name, mime) "
                         "VALUES ('a', 'x', 'a.pdf', 'application/pdf')")
            did = conn.execute("SELECT id FROM dokumente").fetchone()[0]
            conn.execute("INSERT INTO abrechnungen (dokument_id, art_id, jahr, betrag_cent) "
                         "VALUES (?, 1, 2026, 100)", (did,))
            conn.execute("DELETE FROM dokumente WHERE id=?", (did,))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM abrechnungen").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
