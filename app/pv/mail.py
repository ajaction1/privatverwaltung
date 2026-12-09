"""Mailversand, Erinnerungen an Kündigungsfristen und Warnungen für die Startseite."""
import json
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from pv import db, fristen
from pv.auth import ApiFehler
from pv.vertraege import ganzzahl, text, vertrag_liste, fristen_naechste
from pv.web import route

STUFEN = (28, 7)
MAIL_SCHLUESSEL = ("server", "port", "benutzer", "absender", "empfaenger")


def datum_de(iso):
    return f"{iso[8:10]}.{iso[5:7]}.{iso[0:4]}" if iso else ""


def betrag_de(cent):
    s = f"{abs(cent) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if cent < 0 else "") + s + " €"


def _jetzt_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _zeitstempel(iso):
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    if d.tzinfo is None:
        d = d.astimezone()
    return d.timestamp()


def _mail_einstellungen(conn):
    return {k: db.einstellung(conn, "mail_" + k) for k in MAIL_SCHLUESSEL + ("passwort",)}


def mail_eingerichtet(conn):
    e = _mail_einstellungen(conn)
    return bool(e["server"] and e["empfaenger"])


def mail_senden(betreff, inhalt):
    with db.verbindung() as conn:
        e = _mail_einstellungen(conn)
    if not (e["server"] and e["empfaenger"]):
        raise ApiFehler(400, "Der Mailversand ist noch nicht eingerichtet.")
    msg = EmailMessage()
    msg["From"] = e["absender"] or e["benutzer"] or e["empfaenger"]
    msg["To"] = e["empfaenger"]
    msg["Subject"] = betreff
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=(msg["From"].split("@")[-1] or None))
    msg.set_content(inhalt)
    port = int(e["port"] or 587)
    kontext = ssl.create_default_context()
    try:
        if port == 465:
            verbindung = smtplib.SMTP_SSL(e["server"], port, timeout=30, context=kontext)
        else:
            verbindung = smtplib.SMTP(e["server"], port, timeout=30)
        with verbindung as s:
            if port != 465:
                s.starttls(context=kontext)
            if e["benutzer"]:
                try:
                    s.login(e["benutzer"], e["passwort"] or "")
                except (smtplib.SMTPAuthenticationError, smtplib.SMTPServerDisconnected) as fehler:
                    # Gmail trennt bei falschen Zugangsdaten oft einfach die Verbindung
                    raise ApiFehler(502, "Mail konnte nicht verschickt werden: Der Mailserver hat die Anmeldung abgelehnt. "
                                         "Bitte Benutzer und Passwort prüfen – bei Gmail ist ein App-Passwort nötig, "
                                         f"nicht das normale Google-Passwort. (Server: {fehler})")
            s.send_message(msg)
    except UnicodeError:
        raise ApiFehler(502, "Mail konnte nicht verschickt werden: Benutzer oder Passwort enthalten Umlaute oder "
                             "Sonderzeichen, die der Mailserver bei der Anmeldung nicht annimmt.")
    except (smtplib.SMTPException, OSError, ValueError) as fehler:
        raise ApiFehler(502, f"Mail konnte nicht verschickt werden: {fehler}")


def _erinnerungstext(v):
    f = v["frist"]
    zeilen = [f"Erinnerung an eine Kündigungsfrist:", "",
              f"Vertrag:          {v['bezeichnung']}"]
    if v.get("anbieter"):
        zeilen.append(f"Anbieter:         {v['anbieter']}")
    if v.get("vertragsnummer"):
        zeilen.append(f"Vertragsnummer:   {v['vertragsnummer']}")
    zeilen += [f"Laufzeitende:     {datum_de(f['laufzeitende'])}",
               f"Kündigen bis:     {datum_de(f['kuendigen_bis'])} (noch {f['tage_bis']} Tage)",
               f"Kosten:           {betrag_de(v['monat_cent'])} pro Monat", "",
               "Wer nicht rechtzeitig kündigt, verlängert den Vertrag.",
               "Ist schon gekündigt? Dann in der Privaten Verwaltung den Status auf „gekündigt“ setzen."]
    return "\n".join(zeilen)


def erinnerungen_pruefen(heute):
    gesendet = 0
    with db.verbindung() as conn:
        bereit = mail_eingerichtet(conn)
        faellig = [v for v in vertrag_liste(conn, heute) if v["erinnerung"] and v["frist"]["art"] == "befristet"
                   and 0 <= v["frist"]["tage_bis"] <= STUFEN[0]]
        db.setze_einstellung(conn, "fristen_letzte_pruefung", _jetzt_iso())
    if not bereit:
        return 0
    for v in faellig:
        stufe = 7 if v["frist"]["tage_bis"] <= 7 else 28
        bis = v["frist"]["kuendigen_bis"]
        with db.verbindung() as conn:
            schon = {r[0] for r in conn.execute(
                "SELECT stufe FROM erinnerungen WHERE vertrag_id=? AND kuendigen_bis=?", (v["id"], bis))}
        if stufe in schon or 7 in schon:
            continue
        try:
            mail_senden(f"Kündigungsfrist: {v['bezeichnung']} bis {datum_de(bis)}", _erinnerungstext(v))
        except Exception as fehler:  # jeder Fehler muss als Warnung auf der Startseite landen
            text = fehler.text if isinstance(fehler, ApiFehler) else f"Mail konnte nicht verschickt werden: {fehler}"
            with db.verbindung() as conn:
                db.setze_einstellung(conn, "mail_letzter_fehler", text)
                db.setze_einstellung(conn, "mail_letzter_fehler_am", _jetzt_iso())
            print("Erinnerung fehlgeschlagen:", text, flush=True)
            break
        with db.verbindung() as conn:
            for s in ((28, 7) if stufe == 7 else (28,)):
                conn.execute("INSERT OR IGNORE INTO erinnerungen (vertrag_id, kuendigen_bis, stufe, gesendet_am) "
                             "VALUES (?, ?, ?, ?)", (v["id"], bis, s, _jetzt_iso()))
            db.setze_einstellung(conn, "mail_letzter_fehler", None)
            db.setze_einstellung(conn, "mail_letzter_fehler_am", None)
        gesendet += 1
    return gesendet


def _uhrzeit_de(iso):
    ts = _zeitstempel(iso)
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M") if ts else ""


def warnungen(conn, heute, jetzt):
    w = []
    fehler = db.einstellung(conn, "mail_letzter_fehler")
    if fehler:
        w.append(f"Erinnerungs-Mail wurde nicht verschickt ({_uhrzeit_de(db.einstellung(conn, 'mail_letzter_fehler_am'))}): "
                 f"{fehler}")
    if not mail_eingerichtet(conn) and conn.execute(
            "SELECT 1 FROM vertraege WHERE erinnerung=1 AND status='aktiv' LIMIT 1").fetchone():
        w.append("Der Mailversand ist nicht eingerichtet – Erinnerungen an Kündigungsfristen werden nicht verschickt. "
                 "Bitte unter Einstellungen eintragen.")
    pruefung = _zeitstempel(db.einstellung(conn, "fristen_letzte_pruefung"))
    if pruefung is None:
        w.append("Die Kündigungsfristen wurden noch nicht geprüft (erste Prüfung kurz nach dem Start).")
    elif jetzt - pruefung > 26 * 3600:
        w.append("Die Kündigungsfristen wurden seit über 26 Stunden nicht geprüft.")
    try:
        with open(db.pfad("status", "sicherung.json"), encoding="utf-8") as f:
            status = json.load(f)
        zeit = _zeitstempel(status.get("zeit"))
    except (OSError, ValueError, AttributeError):
        status, zeit = None, None
    if status is None or zeit is None:
        w.append("Es liegt keine Meldung zur Sicherung vor.")
    else:
        if jetzt - zeit > 36 * 3600:
            w.append(f"Die letzte Sicherung ist älter als 36 Stunden ({_uhrzeit_de(status['zeit'])}).")
        meldung = str(status.get("meldung") or "").strip()
        if not status.get("lokal_ok"):
            w.append("Die lokale Sicherung ist fehlgeschlagen" + (f": {meldung}" if meldung else "."))
        if not status.get("extern_ok"):
            w.append("Die Sicherung außer Haus ist fehlgeschlagen" + (f": {meldung}" if meldung else "."))
    return w


@route("GET", r"/api/start")
def _start(a):
    from pv import dokumente, finanzen
    heute = fristen.heute()
    with db.verbindung() as conn:
        return {"fristen": fristen_naechste(conn, heute), "fixkosten": finanzen.fixkosten(conn, heute),
                "uebrig": finanzen.uebrig(conn, heute),
                "neueste_dokumente": dokumente.dokument_liste(conn, limit=5, sortierung="neu"),
                "warnungen": warnungen(conn, heute, datetime.now().timestamp()),
                "fristen_letzte_pruefung": db.einstellung(conn, "fristen_letzte_pruefung")}


@route("GET", r"/api/einstellungen/mail")
def _mail_lesen(a):
    with db.verbindung() as conn:
        e = _mail_einstellungen(conn)
    ergebnis = {k: e[k] or "" for k in MAIL_SCHLUESSEL}
    ergebnis["port"] = int(e["port"] or 587)
    ergebnis["passwort_gesetzt"] = bool(e["passwort"])
    return ergebnis


@route("PUT", r"/api/einstellungen/mail")
def _mail_speichern(a):
    d = a.json()
    port = ganzzahl(d, "port", "Port", minimum=1, standard=587)
    if port > 65535:
        raise ApiFehler(400, "Ungültiger Port.")
    werte = {"server": text(d, "server", True, "SMTP-Server"), "port": str(port),
             "benutzer": text(d, "benutzer"), "absender": text(d, "absender"),
             "empfaenger": text(d, "empfaenger", True, "Empfänger")}
    for feld in ("absender", "empfaenger"):
        if werte[feld] and "@" not in werte[feld]:
            raise ApiFehler(400, f"„{feld.capitalize()}“ ist keine gültige Mailadresse.")
    with db.verbindung() as conn:
        for k, v in werte.items():
            db.setze_einstellung(conn, "mail_" + k, v)
        if d.get("passwort"):
            db.setze_einstellung(conn, "mail_passwort", str(d["passwort"]))
    return {"ok": True}


@route("POST", r"/api/einstellungen/mail/test")
def _mail_test(a):
    mail_senden("Test der Privaten Verwaltung",
                "Diese Test-Mail zeigt: Erinnerungen an Kündigungsfristen kommen an.")
    with db.verbindung() as conn:
        db.setze_einstellung(conn, "mail_letzter_fehler", None)
        db.setze_einstellung(conn, "mail_letzter_fehler_am", None)
    return {"ok": True}
