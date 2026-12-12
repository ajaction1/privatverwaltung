import json
import os
import smtplib
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import pv.dokumente  # noqa: F401
import pv.finanzen  # noqa: F401
import pv.mail  # noqa: F401
import pv.vertraege  # noqa: F401
from pv import db, mail
from tests.hilfen import ServerTest


class FakeSMTP:
    gesendet = []
    fehler = None
    verbindungen = []

    def __init__(self, host, port, timeout=None, context=None):
        FakeSMTP.verbindungen.append((type(self).__name__, host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, benutzer, passwort):
        if FakeSMTP.fehler:
            raise smtplib.SMTPAuthenticationError(535, FakeSMTP.fehler)

    def send_message(self, msg):
        FakeSMTP.gesendet.append(msg)


class FakeSSL(FakeSMTP):
    pass


def vertrag_mit_frist(conn, tage_bis, erinnerung=1, status="aktiv", unbefristet=False):
    """Legt einen Vertrag an, dessen 'kündigen bis' in tage_bis Tagen (ab 2026-12-09) liegt."""
    bis = date(2026, 12, 9) + timedelta(days=tage_bis)
    ende = bis + timedelta(days=30)  # Frist 30 Tage
    beginn = (ende + timedelta(days=1)).replace(year=ende.year - 1)  # Mindestlaufzeit 12 Monate
    conn.execute("INSERT INTO vertraege (bezeichnung, anbieter, vertragsnummer, betrag_cent, rhythmus, beginn, "
                 "mindestlaufzeit_monate, verlaengerung_monate, frist_wert, frist_einheit, status, gekuendigt_zum, "
                 "erinnerung) VALUES ('Handy', 'Telko', 'K-1', 1999, 'monatlich', ?, ?, 12, 30, 'tage', ?, ?, ?)",
                 (beginn.isoformat(), 0 if unbefristet else 12, status,
                  "2027-06-30" if status == "gekuendigt" else None, erinnerung))
    return conn.execute("SELECT MAX(id) FROM vertraege").fetchone()[0]


class MailTest(ServerTest):
    def setUp(self):
        super().setUp()
        FakeSMTP.gesendet, FakeSMTP.fehler, FakeSMTP.verbindungen = [], None, []
        for ziel, ersatz in (("pv.mail.smtplib.SMTP", FakeSMTP), ("pv.mail.smtplib.SMTP_SSL", FakeSSL),
                             ("pv.fristen.heute", lambda: date(2026, 12, 9))):
            p = mock.patch(ziel, ersatz)
            p.start()
            self.addCleanup(p.stop)
        with db.verbindung() as conn:
            for k, v in (("mail_server", "smtp.example.org"), ("mail_port", "587"), ("mail_benutzer", "app@ex.org"),
                         ("mail_passwort", "geheim"), ("mail_absender", "app@ex.org"),
                         ("mail_empfaenger", "ich@ex.org")):
                db.setze_einstellung(conn, k, v)

    def vertrag(self, tage_bis, **k):
        with db.verbindung() as conn:
            return vertrag_mit_frist(conn, tage_bis, **k)

    def lauf(self, heute=date(2026, 12, 9)):
        return mail.erinnerungen_pruefen(heute)

    def test_umlaut_passwort_klare_meldung(self):
        def login(self, b, p):
            p.encode("ascii")
        with db.verbindung() as conn:
            db.setze_einstellung(conn, "mail_passwort", "Grüße§")
        self.einloggen()
        with mock.patch.object(FakeSMTP, "login", login):
            status, _, body = self.anfrage("POST", "/api/einstellungen/mail/test", json={})
        self.assertEqual(status, 502, body)
        self.assertIn("Umlaute", body["fehler"])

    def test_abgelehnte_anmeldung_klare_meldung(self):
        def getrennt(self, b, p):
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
        self.einloggen()
        for ersatz in (None, getrennt):
            FakeSMTP.fehler = b"5.7.8 Username and Password not accepted" if ersatz is None else None
            with mock.patch.object(FakeSMTP, "login", ersatz or FakeSMTP.login):
                status, _, body = self.anfrage("POST", "/api/einstellungen/mail/test", json={})
            self.assertEqual(status, 502, body)
            self.assertIn("Anmeldung abgelehnt", body["fehler"])
            self.assertIn("App-Passwort", body["fehler"])
        self.assertEqual(FakeSMTP.gesendet, [])

    def test_unerwarteter_fehler_setzt_warnung(self):
        self.vertrag(5)
        def kaputt(self, msg):
            raise RuntimeError("unerwartet")
        with mock.patch.object(FakeSMTP, "send_message", kaputt):
            self.assertEqual(self.lauf(), 0)
        with db.verbindung() as conn:
            self.assertTrue(db.einstellung(conn, "mail_letzter_fehler"))

    def test_hilfsvertrag_hat_richtige_frist(self):
        self.vertrag(22)
        self.einloggen()
        f = self.anfrage("GET", "/api/vertraege")[2][0]["frist"]
        self.assertEqual(f["tage_bis"], 22)

    def test_stufe_28(self):
        self.vertrag(22)
        self.assertEqual(self.lauf(), 1)
        msg = FakeSMTP.gesendet[0]
        self.assertEqual(msg["Subject"], "Kündigungsfrist: Handy bis 31.12.2026")
        self.assertEqual(msg["To"], "ich@ex.org")
        inhalt = msg.get_content()
        for teil in ("Telko", "K-1", "31.12.2026", "22 Tage"):
            self.assertIn(teil, inhalt)
        self.assertEqual(FakeSMTP.verbindungen[0][0], "FakeSMTP")

    def test_port_465_ssl(self):
        with db.verbindung() as conn:
            db.setze_einstellung(conn, "mail_port", "465")
        self.vertrag(22)
        self.lauf()
        self.assertEqual(FakeSMTP.verbindungen[0], ("FakeSSL", "smtp.example.org", 465))

    def test_noch_nicht_faellig(self):
        self.vertrag(29)
        self.assertEqual(self.lauf(), 0)

    def test_keine_doppelte_mail(self):
        self.vertrag(22)
        self.lauf()
        self.assertEqual(self.lauf(), 0)

    def test_stufe_7_nach_28(self):
        self.vertrag(22)
        self.lauf()
        self.assertEqual(self.lauf(date(2026, 12, 25)), 1)  # 6 Tage vorher
        self.assertEqual(len(FakeSMTP.gesendet), 2)

    def test_verpasste_28_nur_eine_mail(self):
        self.vertrag(5)
        self.assertEqual(self.lauf(), 1)
        self.assertEqual(self.lauf(), 0)
        self.assertEqual(self.lauf(date(2026, 12, 12)), 0)

    def test_erinnerung_aus_keine_mail(self):
        self.vertrag(22, erinnerung=0)
        self.assertEqual(self.lauf(), 0)

    def test_unbefristet_und_gekuendigt_keine_mail(self):
        self.vertrag(22, unbefristet=True)
        self.vertrag(22, status="gekuendigt")
        self.assertEqual(self.lauf(), 0)

    def test_smtp_fehler_warnung_und_retry(self):
        self.vertrag(22)
        FakeSMTP.fehler = b"Passwort falsch"
        self.assertEqual(self.lauf(), 0)
        with db.verbindung() as conn:
            w = mail.warnungen(conn, date(2026, 12, 9), datetime.now().timestamp())
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM erinnerungen").fetchone()[0], 0)
        self.assertTrue(any("Mail" in x and "nicht verschickt" in x for x in w), w)
        FakeSMTP.fehler = None
        self.assertEqual(self.lauf(), 1)
        with db.verbindung() as conn:
            w = mail.warnungen(conn, date(2026, 12, 9), datetime.now().timestamp())
        self.assertFalse(any("nicht verschickt" in x for x in w), w)

    def test_ohne_einrichtung_keine_mail_aber_warnung(self):
        with db.verbindung() as conn:
            db.setze_einstellung(conn, "mail_server", None)
        self.vertrag(22)
        self.assertEqual(self.lauf(), 0)
        with db.verbindung() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM erinnerungen").fetchone()[0], 0)
            w = mail.warnungen(conn, date(2026, 12, 9), datetime.now().timestamp())
        self.assertTrue(any("nicht eingerichtet" in x for x in w), w)

    def test_noch_nie_geprueft_eigener_text(self):
        with db.verbindung() as conn:
            w = mail.warnungen(conn, date(2026, 12, 9), datetime.now().timestamp())
        self.assertIn("Die Kündigungsfristen wurden noch nicht geprüft (erste Prüfung kurz nach dem Start).", w)

    def test_letzte_pruefung_gesetzt(self):
        self.lauf()
        with db.verbindung() as conn:
            self.assertIsNotNone(db.einstellung(conn, "fristen_letzte_pruefung"))
            w = mail.warnungen(conn, date(2026, 12, 9), datetime.now().timestamp())
            self.assertFalse(any("geprüft" in x for x in w), w)
            w = mail.warnungen(conn, date(2026, 12, 9), datetime.now().timestamp() + 27 * 3600)
        self.assertTrue(any("geprüft" in x for x in w), w)

    def schreibe_status(self, **k):
        d = {"zeit": datetime.now(timezone.utc).isoformat(), "lokal_ok": True, "extern_ok": True, "meldung": ""}
        d.update(k)
        with open(os.path.join(self.daten_dir, "status", "sicherung.json"), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def sicherungswarnungen(self, jetzt=None):
        with db.verbindung() as conn:
            return [w for w in mail.warnungen(conn, date(2026, 12, 9), jetzt or datetime.now().timestamp())
                    if "Sicherung" in w]

    def test_warnung_sicherung_alt_oder_fehlend(self):
        self.assertEqual(len(self.sicherungswarnungen()), 1)
        self.schreibe_status()
        self.assertEqual(self.sicherungswarnungen(), [])
        self.assertEqual(len(self.sicherungswarnungen(datetime.now().timestamp() + 37 * 3600)), 1)

    def test_warnung_extern_fehlgeschlagen(self):
        self.schreibe_status(extern_ok=False, meldung="VPS nicht erreichbar")
        w = self.sicherungswarnungen()
        self.assertEqual(len(w), 1)
        self.assertIn("außer Haus", w[0])
        self.assertIn("VPS nicht erreichbar", w[0])

    def test_warnung_statusdatei_kaputt(self):
        with open(os.path.join(self.daten_dir, "status", "sicherung.json"), "w") as f:
            f.write("{kaputt")
        self.assertEqual(len(self.sicherungswarnungen()), 1)

    def test_start_liefert_alle_felder(self):
        self.vertrag(22)
        self.einloggen()
        status, _, body = self.anfrage("GET", "/api/start")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"fristen", "fixkosten", "uebrig", "neueste_dokumente", "warnungen",
                                     "fristen_letzte_pruefung"})
        self.assertEqual(len(body["fristen"]), 1)

    def test_mail_einstellungen_passwort_nie_ausgeliefert(self):
        self.einloggen()
        status, _, body = self.anfrage("GET", "/api/einstellungen/mail")
        self.assertEqual(status, 200)
        self.assertNotIn("geheim", json.dumps(body))
        self.assertTrue(body["passwort_gesetzt"])
        neu = {"server": "mail.x.de", "port": 465, "benutzer": "a@x.de", "passwort": "",
               "absender": "a@x.de", "empfaenger": "b@y.de"}
        self.assertEqual(self.anfrage("PUT", "/api/einstellungen/mail", json=neu)[0], 200)
        with db.verbindung() as conn:
            self.assertEqual(db.einstellung(conn, "mail_passwort"), "geheim")  # leer = unverändert
            self.assertEqual(db.einstellung(conn, "mail_server"), "mail.x.de")
        self.assertEqual(self.anfrage("PUT", "/api/einstellungen/mail", json=dict(neu, empfaenger="kein"))[0], 400)
        self.assertEqual(self.anfrage("PUT", "/api/einstellungen/mail", json=dict(neu, port=70000))[0], 400)

    def test_testmail(self):
        self.einloggen()
        self.assertEqual(self.anfrage("POST", "/api/einstellungen/mail/test")[0], 200)
        self.assertEqual(len(FakeSMTP.gesendet), 1)
        FakeSMTP.fehler = b"nein"
        status, _, body = self.anfrage("POST", "/api/einstellungen/mail/test")
        self.assertEqual(status, 502)
        self.assertIn("nein", body["fehler"])


if __name__ == "__main__":
    unittest.main()
