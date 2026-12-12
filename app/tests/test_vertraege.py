import unittest
from datetime import date
from unittest import mock

import pv.vertraege  # noqa: F401  (registriert Routen)
from pv import db
from pv.vertraege import fristen_naechste, vertrag_liste
from tests.hilfen import ServerTest

HEUTE = date(2026, 12, 9)


def vertrag(**k):
    d = {"bezeichnung": "Handy", "anbieter": "Telko", "kategorie_id": 4, "betrag_cent": 1999,
         "rhythmus": "monatlich", "beginn": "2025-04-01", "mindestlaufzeit_monate": 24,
         "verlaengerung_monate": 12, "frist_wert": 3, "frist_einheit": "monate"}
    d.update(k)
    return d


class VertraegeTest(ServerTest):
    def setUp(self):
        super().setUp()
        p = mock.patch("pv.fristen.heute", return_value=HEUTE)
        p.start()
        self.addCleanup(p.stop)
        self.einloggen()

    def neu(self, **k):
        status, _, body = self.anfrage("POST", "/api/vertraege", json=vertrag(**k))
        self.assertEqual(status, 200, body)
        return body["id"]

    def test_anlegen_und_liste_mit_frist(self):
        vid = self.neu()
        status, _, liste = self.anfrage("GET", "/api/vertraege")
        self.assertEqual(status, 200)
        v = liste[0]
        self.assertEqual(v["id"], vid)
        self.assertEqual(v["kategorie"], "Telefon & Internet")
        self.assertEqual(v["monat_cent"], 1999)
        self.assertEqual(v["frist"], {"art": "befristet", "laufzeitende": "2027-03-31",
                                      "kuendigen_bis": "2026-12-31", "fruehestens_zum": None,
                                      "tage_bis": 22})

    def test_detail_aendern_loeschen(self):
        vid = self.neu()
        status, _, v = self.anfrage("GET", f"/api/vertraege/{vid}")
        self.assertEqual((status, v["bezeichnung"], v["dokumente"]), (200, "Handy", []))
        status, _, _ = self.anfrage("PUT", f"/api/vertraege/{vid}", json=vertrag(bezeichnung="Neu"))
        self.assertEqual(status, 200)
        self.assertEqual(self.anfrage("GET", f"/api/vertraege/{vid}")[2]["bezeichnung"], "Neu")
        self.assertEqual(self.anfrage("DELETE", f"/api/vertraege/{vid}")[0], 200)
        self.assertEqual(self.anfrage("GET", f"/api/vertraege/{vid}")[0], 404)

    def test_vertragsende_freiwillig(self):
        ohne = self.neu()
        self.assertIsNone(self.anfrage("GET", f"/api/vertraege/{ohne}")[2]["vertragsende"])
        mit = self.neu(vertragsende="2027-03-31")
        self.assertEqual(self.anfrage("GET", f"/api/vertraege/{mit}")[2]["vertragsende"], "2027-03-31")
        self.assertEqual(self.anfrage("GET", "/api/vertraege")[2][1]["vertragsende"], "2027-03-31")
        status, _, _ = self.anfrage("PUT", f"/api/vertraege/{mit}", json=vertrag(vertragsende=""))
        self.assertEqual(status, 200)
        self.assertIsNone(self.anfrage("GET", f"/api/vertraege/{mit}")[2]["vertragsende"])

    def test_vertragsende_pruefung_400(self):
        for wert in ("2025-03-31", "31.03.2027", "2300-01-01"):
            status, _, body = self.anfrage("POST", "/api/vertraege", json=vertrag(vertragsende=wert))
            self.assertEqual(status, 400, wert)
            self.assertIn("Vertragsende", body["fehler"])

    def test_frist_zum_vertragsende(self):
        status, _, body = self.anfrage("POST", "/api/vertraege", json=vertrag(frist_zum="vertragsende"))
        self.assertEqual(status, 400)
        self.assertIn("Vertragsende", body["fehler"])
        vid = self.neu(frist_zum="vertragsende", vertragsende="2027-03-15", frist_wert=1)
        f = self.anfrage("GET", f"/api/vertraege/{vid}")[2]["frist"]
        self.assertEqual((f["laufzeitende"], f["kuendigen_bis"]), ("2027-03-15", "2027-02-15"))

    def test_monat_cent_jaehrlich(self):
        self.neu(betrag_cent=9999, rhythmus="jaehrlich")
        self.assertEqual(self.anfrage("GET", "/api/vertraege")[2][0]["monat_cent"], 833)

    def test_pflichtfelder_400(self):
        for feld, wert in (("bezeichnung", ""), ("betrag_cent", -1), ("betrag_cent", "abc"),
                           ("rhythmus", "woechentlich"), ("beginn", "2025-13-01"),
                           ("frist_einheit", "jahre"), ("status", "pausiert"),
                           ("frist_zum", "jahresende"), ("kategorie_id", 999)):
            status, _, body = self.anfrage("POST", "/api/vertraege", json=vertrag(**{feld: wert}))
            self.assertEqual(status, 400, (feld, wert, body))
            self.assertIn("fehler", body)

    def test_unsinnige_zahlen_400(self):
        for feld, wert in (("mindestlaufzeit_monate", 200000), ("verlaengerung_monate", 5000),
                           ("frist_wert", 10 ** 7), ("beginn", "0001-01-01"), ("beginn", "9999-12-31")):
            status, _, body = self.anfrage("POST", "/api/vertraege", json=vertrag(**{feld: wert}))
            self.assertEqual(status, 400, (feld, wert, body))

    def test_frist_ohne_einheit_400(self):
        status, _, _ = self.anfrage("POST", "/api/vertraege", json=vertrag(frist_einheit=None))
        self.assertEqual(status, 400)

    def test_gekuendigt_ohne_datum_400(self):
        status, _, body = self.anfrage("POST", "/api/vertraege", json=vertrag(status="gekuendigt"))
        self.assertEqual(status, 400)
        self.assertIn("gekündigt", body["fehler"])

    def test_fristen_naechste_filtert(self):
        drin = self.neu()  # kündigen bis 31.12.2026 → 22 Tage
        self.neu(beginn="2025-08-01")  # kündigen bis 30.04.2027 → 142 Tage
        self.neu(mindestlaufzeit_monate=0, verlaengerung_monate=0, frist_wert=1)  # unbefristet
        self.neu(status="gekuendigt", gekuendigt_zum="2027-01-31")
        with db.verbindung() as conn:
            ids = [v["id"] for v in fristen_naechste(conn, HEUTE)]
        self.assertEqual(ids, [drin])

    def test_fristen_naechste_sortiert(self):
        spaeter = self.neu(beginn="2025-05-01")  # 31.01.2027
        frueher = self.neu()  # 31.12.2026
        with db.verbindung() as conn:
            self.assertEqual([v["id"] for v in fristen_naechste(conn, HEUTE)], [frueher, spaeter])

    def test_unbefristet_fruehestens(self):
        self.neu(mindestlaufzeit_monate=0, verlaengerung_monate=0, frist_wert=1, frist_zum="monatsende")
        f = self.anfrage("GET", "/api/vertraege")[2][0]["frist"]
        self.assertEqual((f["art"], f["fruehestens_zum"], f["tage_bis"]), ("unbefristet", "2027-01-31", None))

    def test_filter_kategorie_status(self):
        a = self.neu()
        b = self.neu(kategorie_id=1, status="beendet")
        self.assertEqual([v["id"] for v in self.anfrage("GET", "/api/vertraege?kategorie=1")[2]], [b])
        self.assertEqual([v["id"] for v in self.anfrage("GET", "/api/vertraege?status=aktiv")[2]], [a])

    def test_vertrag_loeschen_dokumente_bleiben(self):
        vid = self.neu()
        with db.verbindung() as conn:
            conn.execute("INSERT INTO dokumente (titel, vertrag_id, datei_id, datei_name, mime) "
                         "VALUES ('Vertrag', ?, 'x', 'v.pdf', 'application/pdf')", (vid,))
        self.anfrage("DELETE", f"/api/vertraege/{vid}")
        with db.verbindung() as conn:
            row = conn.execute("SELECT titel, vertrag_id FROM dokumente").fetchone()
        self.assertEqual(tuple(row), ("Vertrag", None))

    def test_kategorien_crud(self):
        status, _, body = self.anfrage("POST", "/api/kategorien", json={"name": "Hobby", "sortierung": 11})
        self.assertEqual(status, 200)
        kid = body["id"]
        self.assertEqual(self.anfrage("PUT", f"/api/kategorien/{kid}", json={"name": "Freizeit"})[0], 200)
        namen = [k["name"] for k in self.anfrage("GET", "/api/kategorien")[2]]
        self.assertIn("Freizeit", namen)
        self.assertEqual(self.anfrage("POST", "/api/kategorien", json={"name": "Freizeit"})[0], 400)
        self.assertEqual(self.anfrage("DELETE", f"/api/kategorien/{kid}")[0], 200)

    def test_kategorie_in_benutzung_409(self):
        self.neu(kategorie_id=1)
        status, _, body = self.anfrage("DELETE", "/api/kategorien/1")
        self.assertEqual(status, 409)
        self.assertIn("fehler", body)

    def test_arten_crud_und_pruefung(self):
        neu = {"name": "Rente", "ist_einkommen": True, "hat_brutto": False, "zeitraum": "monat",
               "betrag_bezeichnung": "Betrag"}
        status, _, body = self.anfrage("POST", "/api/arten", json=neu)
        self.assertEqual(status, 200)
        self.assertEqual(self.anfrage("POST", "/api/arten", json=dict(neu, name="X", zeitraum="woche"))[0], 400)
        self.assertEqual(self.anfrage("DELETE", f"/api/arten/{body['id']}")[0], 200)

    def test_art_in_benutzung_409(self):
        with db.verbindung() as conn:
            conn.execute("INSERT INTO dokumente (id, titel, datei_id, datei_name, mime) "
                         "VALUES (1, 'G', 'x', 'g.pdf', 'application/pdf')")
            conn.execute("INSERT INTO abrechnungen (dokument_id, art_id, monat, jahr, betrag_cent) "
                         "VALUES (1, 1, '2026-11', 2026, 250000)")
        self.assertEqual(self.anfrage("DELETE", "/api/arten/1")[0], 409)


class ListeDirektTest(ServerTest):
    def test_vertrag_liste_ohne_vertraege(self):
        with db.verbindung() as conn:
            self.assertEqual(vertrag_liste(conn, HEUTE), [])


if __name__ == "__main__":
    unittest.main()
