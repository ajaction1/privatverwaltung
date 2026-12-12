import unittest
from datetime import date
from unittest import mock

import pv.finanzen  # noqa: F401
from pv import db
from pv.finanzen import einkommen_monate, fixkosten, jahressummen, jahresvergleich, uebrig
from tests.hilfen import ServerTest

HEUTE = date(2026, 12, 9)


class FinanzenTest(ServerTest):
    def setUp(self):
        super().setUp()
        p = mock.patch("pv.fristen.heute", return_value=HEUTE)
        p.start()
        self.addCleanup(p.stop)
        self.n = 0

    def vertrag(self, betrag, rhythmus="monatlich", kategorie=1, beginn="2025-01-01", status="aktiv",
                gekuendigt_zum=None):
        with db.verbindung() as conn:
            conn.execute("INSERT INTO vertraege (bezeichnung, kategorie_id, betrag_cent, rhythmus, beginn, "
                         "status, gekuendigt_zum) VALUES ('v', ?, ?, ?, ?, ?, ?)",
                         (kategorie, betrag, rhythmus, beginn, status, gekuendigt_zum))

    def abrechnung(self, art_id, betrag, monat=None, jahr=None, brutto=None):
        self.n += 1
        with db.verbindung() as conn:
            conn.execute("INSERT INTO dokumente (id, titel, datei_id, datei_name, mime) "
                         "VALUES (?, 'a', 'x', 'a.pdf', 'application/pdf')", (self.n,))
            conn.execute("INSERT INTO abrechnungen (dokument_id, art_id, monat, jahr, betrag_cent, brutto_cent) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (self.n, art_id, monat, jahr or int(monat[:4]), betrag, brutto))

    def mit(self, fn, *args):
        with db.verbindung() as conn:
            return fn(conn, *args)

    def test_fixkosten_umrechnung(self):
        self.vertrag(1999)
        self.vertrag(12000, "jaehrlich", kategorie=2)
        self.vertrag(9000, "vierteljaehrlich", kategorie=2)
        f = self.mit(fixkosten, HEUTE)
        self.assertEqual((f["jahr_cent"], f["monat_cent"]), (71988, 5999))
        self.assertEqual([(k["kategorie"], k["jahr_cent"], k["monat_cent"]) for k in f["kategorien"]],
                         [("Wohnen", 48000, 4000), ("Versicherung", 23988, 1999)])

    def test_fixkosten_gekuendigt_bis_enddatum(self):
        self.vertrag(1000, status="gekuendigt", gekuendigt_zum="2026-12-31")
        self.vertrag(5000, status="gekuendigt", gekuendigt_zum="2026-11-30")
        self.vertrag(7000, status="beendet")
        self.assertEqual(self.mit(fixkosten, HEUTE)["monat_cent"], 1000)

    def test_fixkosten_beginn_zukunft_zaehlt_nicht(self):
        self.vertrag(1000, beginn="2027-01-01")
        self.assertEqual(self.mit(fixkosten, HEUTE)["monat_cent"], 0)

    def test_zwei_gehaelter_ein_monat_addiert(self):
        self.abrechnung(1, 250000, "2026-11", brutto=380000)
        self.abrechnung(1, 50000, "2026-11", brutto=70000)
        self.abrechnung(2, 10000, "2026-11")  # sonstiges Einkommen zählt zum Netto
        nov = self.mit(einkommen_monate, 2026, HEUTE)[10]
        self.assertEqual((nov["monat"], nov["netto_cent"], nov["brutto_cent"], nov["fehlt"]),
                         ("2026-11", 310000, 450000, False))

    def test_fehlt_markierung(self):
        self.abrechnung(1, 250000, "2026-10")
        monate = self.mit(einkommen_monate, 2026, HEUTE)
        self.assertEqual([m["fehlt"] for m in monate], [True] * 9 + [False, True, True])
        self.assertIsNone(monate[11]["netto_cent"])

    def test_fehlt_nicht_in_zukunft(self):
        monate = self.mit(einkommen_monate, 2027, HEUTE)
        self.assertEqual([m["fehlt"] for m in monate], [False] * 12)

    def test_nur_sonstiges_einkommen_fehlt_trotzdem(self):
        self.abrechnung(2, 10000, "2026-12")
        dez = self.mit(einkommen_monate, 2026, HEUTE)[11]
        self.assertEqual((dez["netto_cent"], dez["fehlt"]), (10000, True))

    def test_uebrig_schnitt_ohne_luecken(self):
        self.vertrag(100000)
        self.abrechnung(1, 300000, "2026-10")
        self.abrechnung(1, 360000, "2026-11")
        self.assertEqual(self.mit(uebrig, HEUTE), {"letzter_monat": "2026-11", "letzter_monat_cent": 260000,
                                                   "schnitt12_cent": 230000, "monate_mit_daten": 2})

    def test_uebrig_fenster_12_monate(self):
        self.abrechnung(1, 999999, "2025-11")  # außerhalb des Fensters (Dez 2025 – Nov 2026)
        self.abrechnung(1, 100000, "2026-11")
        self.assertEqual(self.mit(uebrig, HEUTE)["schnitt12_cent"], 100000)

    def test_uebrig_zukunft_ignoriert(self):
        self.abrechnung(1, 100000, "2026-11")
        self.abrechnung(1, 500000, "2027-01")
        self.assertEqual(self.mit(uebrig, HEUTE)["letzter_monat"], "2026-11")

    def test_uebrig_ohne_einkommen(self):
        self.assertEqual(self.mit(uebrig, HEUTE), {"letzter_monat": None, "letzter_monat_cent": None,
                                                   "schnitt12_cent": None, "monate_mit_daten": 0})

    def test_jahressummen(self):
        self.abrechnung(1, 250000, "2026-10", brutto=380000)
        self.abrechnung(1, 250000, "2026-11", brutto=380000)
        self.abrechnung(5, 80000, jahr=2026)
        self.abrechnung(1, 1, "2025-11")
        s = self.mit(jahressummen, 2026)
        self.assertEqual(s, [{"art": "Gehaltsabrechnung", "summe_cent": 500000, "brutto_summe_cent": 760000, "anzahl": 2},
                             {"art": "Steuerbescheid", "summe_cent": 80000, "brutto_summe_cent": None, "anzahl": 1}])

    def test_jahresvergleich_vorzeichen(self):
        self.abrechnung(3, -12000, jahr=2025)
        self.abrechnung(3, 5000, jahr=2026)
        self.abrechnung(1, 250000, "2026-11")  # Einkommen erscheint nicht
        self.assertEqual(self.mit(jahresvergleich), [{"art": "Nebenkostenabrechnung",
                                                      "jahre": {"2025": -12000, "2026": 5000}}])

    def test_route_finanzen(self):
        self.einloggen()
        status, _, body = self.anfrage("GET", "/api/finanzen?jahr=2026")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"jahr", "fixkosten", "uebrig", "einkommen_monate", "jahressummen",
                                     "jahresvergleich"})
        self.assertEqual(self.anfrage("GET", "/api/finanzen?jahr=abc")[0], 400)


if __name__ == "__main__":
    unittest.main()
