import os
import time
import unittest
from datetime import date
from unittest import mock
from urllib.parse import quote

import pv.dokumente  # noqa: F401
import pv.vertraege  # noqa: F401
from pv import db, dokumente
from tests.hilfen import ServerTest

PDF = b"%PDF-1.4\n%test\n" + b"x" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 50
JPG = b"\xff\xd8\xff\xe0" + b"x" * 50


class DokumenteTest(ServerTest):
    def setUp(self):
        super().setUp()
        p = mock.patch("pv.fristen.heute", return_value=date(2026, 12, 9))
        p.start()
        self.addCleanup(p.stop)
        self.einloggen()

    def hochladen(self, inhalt=PDF, name="brief.pdf"):
        return self.anfrage("POST", "/api/uploads", roh=inhalt, header={"X-Dateiname": quote(name)})

    def dokument(self, **k):
        status, _, up = self.hochladen()
        self.assertEqual(status, 200, up)
        d = {"upload_id": up["upload_id"], "titel": "Brief", "kategorie_id": 1, "datum": "2026-11-03"}
        d.update(k)
        status, _, body = self.anfrage("POST", "/api/dokumente", json=d)
        return status, body

    def dateien(self, ordner):
        return os.listdir(os.path.join(self.daten_dir, ordner))

    def test_dateityp(self):
        self.assertEqual(dokumente.dateityp(PDF), "application/pdf")
        self.assertEqual(dokumente.dateityp(PNG), "image/png")
        self.assertEqual(dokumente.dateityp(JPG), "image/jpeg")
        self.assertIsNone(dokumente.dateityp(b"MZ\x90\x00"))

    def test_upload_pdf_ok(self):
        status, _, body = self.hochladen()
        self.assertEqual(status, 200)
        self.assertEqual((body["datei_name"], body["mime"], body["groesse"]), ("brief.pdf", "application/pdf", len(PDF)))
        self.assertRegex(body["upload_id"], r"^[0-9a-f]{32}$")

    def test_upload_umlaut_name(self):
        self.assertEqual(self.hochladen(name="Kündigung März.pdf")[2]["datei_name"], "Kündigung März.pdf")

    def test_upload_falscher_typ_415(self):
        status, _, body = self.hochladen(b"MZ\x90\x00" + b"x" * 100, "x.pdf")
        self.assertEqual(status, 415)
        self.assertIn("PDF", body["fehler"])
        self.assertEqual(self.dateien("uploads"), [])

    def test_upload_heic_415(self):
        self.assertEqual(self.hochladen(b"\x00\x00\x00\x18ftypheic" + b"x" * 50, "foto.heic")[0], 415)

    def test_upload_leer_400(self):
        self.assertEqual(self.hochladen(b"", "x.pdf")[0], 400)

    def test_upload_zu_gross_413(self):
        status, _, _ = self.hochladen(b"%PDF-" + b"x" * (25 * 1024 * 1024 + 1))
        self.assertEqual(status, 413)
        self.assertEqual(self.dateien("uploads"), [])

    def test_dokument_anlegen_datei_verschoben(self):
        status, body = self.dokument(stichworte="wichtig, bank")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.dateien("uploads"), [])
        self.assertEqual(len(self.dateien("dateien")), 1)
        d = self.anfrage("GET", f"/api/dokumente/{body['id']}")[2]
        self.assertEqual((d["titel"], d["kategorie"], d["stichworte"], d["abrechnung"]),
                         ("Brief", "Versicherung", "wichtig, bank", None))

    def test_dokument_ohne_upload_400(self):
        status, _, _ = self.anfrage("POST", "/api/dokumente", json={"upload_id": "0" * 32, "titel": "x"})
        self.assertEqual(status, 400)

    def test_upload_id_kein_pfad(self):
        status, _, _ = self.anfrage("POST", "/api/dokumente", json={"upload_id": "../privat.db", "titel": "x"})
        self.assertEqual(status, 400)

    def test_dokument_aendern(self):
        _, body = self.dokument()
        status, _, _ = self.anfrage("PUT", f"/api/dokumente/{body['id']}", json={"titel": "Neu", "kategorie_id": 2})
        self.assertEqual(status, 200)
        self.assertEqual(self.anfrage("GET", f"/api/dokumente/{body['id']}")[2]["titel"], "Neu")

    def test_dokument_loeschen_entfernt_datei(self):
        _, body = self.dokument()
        self.assertEqual(self.anfrage("DELETE", f"/api/dokumente/{body['id']}")[0], 200)
        self.assertEqual(self.dateien("dateien"), [])
        self.assertEqual(self.anfrage("GET", f"/api/dokumente/{body['id']}")[0], 404)

    def test_suche_ueber_anbieter(self):
        _, v = self.anfrage("POST", "/api/vertraege", json={
            "bezeichnung": "Strom", "anbieter": "Stadtwerke Wiesloch", "betrag_cent": 5000,
            "rhythmus": "monatlich", "beginn": "2025-01-01"})[1:]
        self.dokument(titel="Vertrag", vertrag_id=v["id"])
        self.dokument(titel="Anderes")
        treffer = self.anfrage("GET", "/api/dokumente?q=stadtwerke")[2]
        self.assertEqual([d["titel"] for d in treffer], ["Vertrag"])
        detail = self.anfrage("GET", f"/api/vertraege/{v['id']}")[2]
        self.assertEqual([d["titel"] for d in detail["dokumente"]], ["Vertrag"])

    def test_suche_prozent_literal(self):
        self.dokument(titel="100% Rabatt")
        self.dokument(titel="Rabatt")
        self.assertEqual([d["titel"] for d in self.anfrage("GET", "/api/dokumente?q=%25")[2]], ["100% Rabatt"])

    def test_filter_kategorie_jahr(self):
        self.dokument(titel="A", kategorie_id=1, datum="2025-05-01")
        self.dokument(titel="B", kategorie_id=2, datum="2026-05-01")
        self.assertEqual([d["titel"] for d in self.anfrage("GET", "/api/dokumente?jahr=2025")[2]], ["A"])
        self.assertEqual([d["titel"] for d in self.anfrage("GET", "/api/dokumente?kategorie=2")[2]], ["B"])

    def test_vertrag_unbekannt_400(self):
        self.assertEqual(self.dokument(vertrag_id=999)[0], 400)

    def test_abrechnung_gehalt_monat_pflicht_400(self):
        status, body = self.dokument(abrechnung={"art_id": 1, "jahr": 2026, "betrag_cent": 250000})
        self.assertEqual(status, 400)
        self.assertIn("Monat", body["fehler"])

    def test_abrechnung_gehalt_jahr_abgeleitet(self):
        status, body = self.dokument(abrechnung={"art_id": 1, "monat": "2026-11", "betrag_cent": 250000,
                                                 "brutto_cent": 380000, "arbeitgeber": "Firma"})
        self.assertEqual(status, 200, body)
        ab = self.anfrage("GET", f"/api/dokumente/{body['id']}")[2]["abrechnung"]
        self.assertEqual((ab["jahr"], ab["monat"], ab["brutto_cent"], ab["arbeitgeber"], ab["art"]),
                         (2026, "2026-11", 380000, "Firma", "Gehaltsabrechnung"))

    def test_abrechnung_brutto_nur_bei_hat_brutto(self):
        _, body = self.dokument(abrechnung={"art_id": 2, "monat": "2026-11", "betrag_cent": 25000,
                                            "brutto_cent": 1, "arbeitgeber": "x"})
        ab = self.anfrage("GET", f"/api/dokumente/{body['id']}")[2]["abrechnung"]
        self.assertEqual((ab["brutto_cent"], ab["arbeitgeber"]), (None, None))

    def test_abrechnung_monat_ungueltig_400(self):
        self.assertEqual(self.dokument(abrechnung={"art_id": 1, "monat": "2026-13", "betrag_cent": 1})[0], 400)

    def test_abrechnung_nebenkosten_negativ_ok(self):
        status, body = self.dokument(abrechnung={"art_id": 3, "jahr": 2025, "betrag_cent": -12000})
        self.assertEqual(status, 200, body)

    def test_abrechnung_jahr_pflicht(self):
        self.assertEqual(self.dokument(abrechnung={"art_id": 3, "betrag_cent": -12000})[0], 400)

    def test_einkommen_negativ_400(self):
        self.assertEqual(self.dokument(abrechnung={"art_id": 1, "monat": "2026-11", "betrag_cent": -1})[0], 400)

    def test_abrechnung_aendern_und_entfernen(self):
        _, body = self.dokument(abrechnung={"art_id": 3, "jahr": 2025, "betrag_cent": -12000})
        did = body["id"]
        self.anfrage("PUT", f"/api/dokumente/{did}", json={"titel": "NK", "abrechnung": {
            "art_id": 3, "jahr": 2025, "betrag_cent": 5000}})
        self.assertEqual(self.anfrage("GET", f"/api/dokumente/{did}")[2]["abrechnung"]["betrag_cent"], 5000)
        self.anfrage("PUT", f"/api/dokumente/{did}", json={"titel": "NK", "abrechnung": None})
        self.assertIsNone(self.anfrage("GET", f"/api/dokumente/{did}")[2]["abrechnung"])

    def test_filter_nur_abrechnungen_und_art(self):
        self.dokument(titel="Brief")
        self.dokument(titel="Gehalt", abrechnung={"art_id": 1, "monat": "2026-11", "betrag_cent": 1})
        self.dokument(titel="NK", abrechnung={"art_id": 3, "jahr": 2025, "betrag_cent": 1})
        titel = lambda q: [d["titel"] for d in self.anfrage("GET", "/api/dokumente" + q)[2]]
        self.assertEqual(sorted(titel("?nur_abrechnungen=1")), ["Gehalt", "NK"])
        self.assertEqual(titel("?art=1"), ["Gehalt"])

    def ohne_datei(self, **k):
        d = {"titel": "Gehalt Dezember", "kategorie_id": 9, "datum": "2026-12-01",
             "abrechnung": {"art_id": 1, "monat": "2026-12", "betrag_cent": 248000}}
        d.update(k)
        status, _, body = self.anfrage("POST", "/api/dokumente", json=d)
        return status, body

    def test_abrechnung_ohne_datei(self):
        status, body = self.ohne_datei()
        self.assertEqual(status, 200, body)
        did = body["id"]
        dok = self.anfrage("GET", f"/api/dokumente/{did}")[2]
        self.assertFalse(dok["hat_datei"])
        self.assertEqual(dok["abrechnung"]["betrag_cent"], 248000)
        self.assertEqual(self.anfrage("GET", "/api/dokumente?nur_abrechnungen=1")[2][0]["titel"], "Gehalt Dezember")
        status, _, fehler = self.anfrage("GET", f"/api/dokumente/{did}/datei")
        self.assertEqual(status, 404)
        self.assertIn("keine Datei", fehler["fehler"])
        self.assertEqual(self.dateien("dateien"), [])
        self.assertEqual(self.anfrage("DELETE", f"/api/dokumente/{did}")[0], 200)
        self.assertEqual(self.anfrage("GET", f"/api/dokumente/{did}")[0], 404)

    def test_mit_datei_hat_datei(self):
        _, body = self.dokument()
        self.assertTrue(self.anfrage("GET", f"/api/dokumente/{body['id']}")[2]["hat_datei"])

    def test_ohne_datei_und_ohne_abrechnung_400(self):
        status, body = self.ohne_datei(abrechnung=None)
        self.assertEqual(status, 400)
        self.assertIn("Datei", body["fehler"])

    def test_ohne_datei_abrechnung_nicht_entfernbar(self):
        _, body = self.ohne_datei()
        status, _, fehler = self.anfrage("PUT", f"/api/dokumente/{body['id']}", json={"titel": "x", "abrechnung": None})
        self.assertEqual(status, 400)
        self.assertIn("Datei", fehler["fehler"])

    def test_falsche_upload_id_mit_abrechnung_400(self):
        self.assertEqual(self.ohne_datei(upload_id="../privat.db")[0], 400)

    def test_datei_nachreichen(self):
        _, body = self.ohne_datei()
        did = body["id"]
        _, _, up = self.hochladen(name="gehalt-dezember.pdf")
        status, _, antwort = self.anfrage("POST", f"/api/dokumente/{did}/datei", json={"upload_id": up["upload_id"]})
        self.assertEqual(status, 200, antwort)
        dok = self.anfrage("GET", f"/api/dokumente/{did}")[2]
        self.assertEqual((dok["hat_datei"], dok["datei_name"], dok["mime"]), (True, "gehalt-dezember.pdf", "application/pdf"))
        self.assertEqual(dok["abrechnung"]["betrag_cent"], 248000)
        status, _, inhalt = self.anfrage("GET", f"/api/dokumente/{did}/datei")
        self.assertEqual((status, inhalt), (200, PDF))
        self.assertEqual(self.dateien("uploads"), [])
        self.assertEqual(len(self.dateien("dateien")), 1)

    def test_datei_nachreichen_nur_ohne_datei_409(self):
        _, body = self.dokument()
        _, _, up = self.hochladen()
        status, _, fehler = self.anfrage("POST", f"/api/dokumente/{body['id']}/datei", json={"upload_id": up["upload_id"]})
        self.assertEqual(status, 409)
        self.assertIn("bereits", fehler["fehler"])
        self.assertEqual(len(self.dateien("dateien")), 1)

    def test_datei_nachreichen_falsche_upload_id_400(self):
        _, body = self.ohne_datei()
        for uid in ("../privat.db", "0" * 32, ""):
            status, _, _ = self.anfrage("POST", f"/api/dokumente/{body['id']}/datei", json={"upload_id": uid})
            self.assertEqual(status, 400, uid)
        self.assertFalse(self.anfrage("GET", f"/api/dokumente/{body['id']}")[2]["hat_datei"])

    def test_datei_nachreichen_unbekanntes_dokument_404(self):
        _, _, up = self.hochladen()
        self.assertEqual(self.anfrage("POST", "/api/dokumente/999/datei", json={"upload_id": up["upload_id"]})[0], 404)

    def test_datei_download_header(self):
        _, body = self.dokument()
        status, r, inhalt = self.anfrage("GET", f"/api/dokumente/{body['id']}/datei")
        self.assertEqual((status, inhalt), (200, PDF))
        self.assertEqual(r.getheader("Content-Type"), "application/pdf")
        self.assertTrue(r.getheader("Content-Disposition").startswith("inline;"))
        self.assertEqual(r.getheader("Content-Security-Policy"), "sandbox")
        _, r, _ = self.anfrage("GET", f"/api/dokumente/{body['id']}/datei?download=1")
        self.assertIn("attachment;", r.getheader("Content-Disposition"))
        self.assertIn("filename*=UTF-8''brief.pdf", r.getheader("Content-Disposition"))

    def test_uploads_aufraeumen(self):
        _, _, up = self.hochladen()
        alt = os.path.join(self.daten_dir, "uploads", up["upload_id"])
        os.utime(alt, (time.time() - 90000, time.time() - 90000))
        _, _, frisch = self.hochladen()
        dokumente.uploads_aufraeumen()
        self.assertEqual(sorted(self.dateien("uploads")), [frisch["upload_id"], frisch["upload_id"] + ".meta"])


if __name__ == "__main__":
    unittest.main()
