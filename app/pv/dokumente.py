"""Dokumente, Uploads und Abrechnungen."""
import os
import re
import secrets
import time
from urllib.parse import quote, unquote

from pv import db
from pv.auth import ApiFehler
from pv.vertraege import auswahl, datum, ganzzahl, jetzt_text, kategorie_pruefen, text
from pv.web import MAX_UPLOAD, Antwort, route

ID_MUSTER = re.compile(r"[0-9a-f]{32}\Z")


def dateityp(kopf):
    if kopf.startswith(b"%PDF-"):
        return "application/pdf"
    if kopf.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if kopf.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def _dateiname(roh):
    name = os.path.basename(unquote(roh or "").replace("\\", "/"))
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '"<>|*?:').strip()
    return (name or "datei")[:200]


def upload_speichern(roh, dateiname):
    if not roh:
        raise ApiFehler(400, "Die Datei ist leer.")
    if len(roh) > MAX_UPLOAD:
        raise ApiFehler(413, f"Datei zu groß (max. {MAX_UPLOAD // 1024 // 1024} MB).")
    mime = dateityp(roh[:16])
    if not mime:
        raise ApiFehler(415, "Nur PDF, JPG und PNG können hochgeladen werden.")
    upload_id = secrets.token_hex(16)
    ziel = db.pfad("uploads", upload_id)
    with open(ziel + ".tmp", "wb") as f:
        f.write(roh)
    os.replace(ziel + ".tmp", ziel)
    with open(ziel + ".meta", "w", encoding="utf-8") as f:
        f.write(f"{mime}\n{_dateiname(dateiname)}")
    return {"upload_id": upload_id, "datei_name": _dateiname(dateiname), "groesse": len(roh), "mime": mime}


def uploads_aufraeumen(max_alter_s=86400):
    grenze = time.time() - max_alter_s
    for name in os.listdir(db.pfad("uploads")):
        if name.endswith(".meta"):
            continue
        p = db.pfad("uploads", name)
        try:
            if os.path.getmtime(p) < grenze:
                os.remove(p)
                os.remove(p + ".meta")
        except OSError:
            pass


# --- Abrechnungen
def _abrechnung_pruefen(conn, d):
    if not isinstance(d, dict):
        raise ApiFehler(400, "Ungültige Angaben zur Abrechnung.")
    art_id = ganzzahl(d, "art_id", "Art", pflicht=True)
    art = conn.execute("SELECT * FROM abrechnungsarten WHERE id=?", (art_id,)).fetchone()
    if not art:
        raise ApiFehler(400, "Diese Abrechnungsart gibt es nicht.")
    betrag = ganzzahl(d, "betrag_cent", art["betrag_bezeichnung"], pflicht=True)
    if art["ist_einkommen"] and betrag < 0:
        raise ApiFehler(400, "Ein Einkommen kann nicht negativ sein.")
    monat = None
    if art["zeitraum"] == "monat":
        monat = text(d, "monat", True, "Monat")
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", monat):
            raise ApiFehler(400, "Der Monat muss als JJJJ-MM angegeben werden.")
        jahr = int(monat[:4])
    else:
        jahr = ganzzahl(d, "jahr", "Jahr", pflicht=True)
    if not 1900 <= jahr <= 2200:
        raise ApiFehler(400, "Ungültiges Jahr.")
    brutto = arbeitgeber = None
    if art["hat_brutto"]:
        brutto = ganzzahl(d, "brutto_cent", "Brutto", minimum=0)
        arbeitgeber = text(d, "arbeitgeber") or None
    return {"art_id": art_id, "monat": monat, "jahr": jahr, "betrag_cent": betrag,
            "brutto_cent": brutto, "arbeitgeber": arbeitgeber}


def _abrechnung_speichern(conn, did, ab):
    conn.execute("DELETE FROM abrechnungen WHERE dokument_id=?", (did,))
    if ab:
        conn.execute("INSERT INTO abrechnungen (dokument_id, art_id, monat, jahr, betrag_cent, brutto_cent, "
                     "arbeitgeber) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (did, ab["art_id"], ab["monat"], ab["jahr"], ab["betrag_cent"], ab["brutto_cent"],
                      ab["arbeitgeber"]))


# --- Dokumente
def _metadaten(conn, d):
    vertrag_id = ganzzahl(d, "vertrag_id", "Vertrag")
    if vertrag_id is not None and not conn.execute("SELECT 1 FROM vertraege WHERE id=?", (vertrag_id,)).fetchone():
        raise ApiFehler(400, "Diesen Vertrag gibt es nicht.")
    return {"titel": text(d, "titel", True, "Titel"),
            "kategorie_id": kategorie_pruefen(conn, ganzzahl(d, "kategorie_id", "Kategorie")),
            "datum": datum(d, "datum", "Datum"), "stichworte": text(d, "stichworte"),
            "notiz": text(d, "notiz"), "vertrag_id": vertrag_id}


OHNE_DATEI = "Bitte eine Datei anhängen – nur Abrechnungen lassen sich ohne Datei speichern."


def dokument_anlegen(conn, d):
    upload_id = str(d.get("upload_id") or "")
    if not upload_id:
        # Abrechnung ohne Beleg: nur die Zahlen, keine Datei (datei_id leer)
        meta = _metadaten(conn, d)
        ab = _abrechnung_pruefen(conn, d["abrechnung"]) if d.get("abrechnung") else None
        if not ab:
            raise ApiFehler(400, OHNE_DATEI)
        meta.update(datei_id="", datei_name="", mime="", groesse=None, erstellt_am=jetzt_text())
        cur = conn.execute(f"INSERT INTO dokumente ({', '.join(meta)}) VALUES ({', '.join('?' * len(meta))})",
                           list(meta.values()))
        _abrechnung_speichern(conn, cur.lastrowid, ab)
        return cur.lastrowid
    quelle, datei = _upload_holen(upload_id)
    meta = _metadaten(conn, d)
    ab = _abrechnung_pruefen(conn, d["abrechnung"]) if d.get("abrechnung") else None
    meta.update(datei, erstellt_am=jetzt_text())
    cur = conn.execute(f"INSERT INTO dokumente ({', '.join(meta)}) VALUES ({', '.join('?' * len(meta))})",
                       list(meta.values()))
    _abrechnung_speichern(conn, cur.lastrowid, ab)
    _upload_ablegen(quelle, datei["datei_id"])  # erst nach erfolgreichem INSERT
    return cur.lastrowid


def _upload_holen(upload_id):
    """Prüft eine Upload-ID und liefert (Pfad, Dateiangaben für die Tabelle)."""
    upload_id = str(upload_id or "")
    quelle = db.pfad("uploads", upload_id)
    if not ID_MUSTER.match(upload_id) or not os.path.isfile(quelle):
        raise ApiFehler(400, "Die hochgeladene Datei wurde nicht gefunden. Bitte erneut hochladen.")
    with open(quelle + ".meta", encoding="utf-8") as f:
        mime, datei_name = f.read().split("\n", 1)
    return quelle, {"datei_id": secrets.token_hex(16), "datei_name": datei_name, "mime": mime,
                    "groesse": os.path.getsize(quelle)}


def _upload_ablegen(quelle, datei_id):
    os.replace(quelle, db.pfad("dateien", datei_id))
    os.remove(quelle + ".meta")


DOKUMENT_SQL = (
    "SELECT d.*, k.name AS kategorie, v.bezeichnung AS vertrag, v.anbieter AS anbieter, "
    "a.art_id, a.monat, a.jahr, a.betrag_cent, a.brutto_cent, a.arbeitgeber, "
    "ar.name AS art, ar.ist_einkommen, ar.betrag_bezeichnung "
    "FROM dokumente d LEFT JOIN kategorien k ON k.id = d.kategorie_id "
    "LEFT JOIN vertraege v ON v.id = d.vertrag_id "
    "LEFT JOIN abrechnungen a ON a.dokument_id = d.id "
    "LEFT JOIN abrechnungsarten ar ON ar.id = a.art_id")
AB_FELDER = ("art_id", "monat", "jahr", "betrag_cent", "brutto_cent", "arbeitgeber", "art",
             "ist_einkommen", "betrag_bezeichnung")


def _dokument_dict(row):
    d = {k: row[k] for k in row.keys() if k not in AB_FELDER}
    d["hat_datei"] = bool(row["datei_id"])
    if row["art_id"] is None:
        d["abrechnung"] = None
    else:
        d["abrechnung"] = {k: row[k] for k in AB_FELDER}
        d["abrechnung"]["ist_einkommen"] = bool(row["ist_einkommen"])
    return d


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def dokument_liste(conn, q=None, kategorie=None, jahr=None, vertrag=None, art=None,
                   nur_abrechnungen=False, limit=None, sortierung="datum"):
    sql, werte = DOKUMENT_SQL + " WHERE 1=1", []
    if q:
        sql += (" AND (d.titel LIKE ? ESCAPE '\\' OR d.stichworte LIKE ? ESCAPE '\\' "
                "OR d.notiz LIKE ? ESCAPE '\\' OR v.anbieter LIKE ? ESCAPE '\\')")
        werte += [_like(q)] * 4
    if kategorie:
        sql += " AND d.kategorie_id=?"
        werte.append(kategorie)
    if jahr:
        sql += " AND substr(d.datum, 1, 4)=?"
        werte.append(str(jahr))
    if vertrag:
        sql += " AND d.vertrag_id=?"
        werte.append(vertrag)
    if art:
        sql += " AND a.art_id=?"
        werte.append(art)
    if nur_abrechnungen:
        sql += " AND a.art_id IS NOT NULL"
    if sortierung == "neu":
        sql += " ORDER BY d.id DESC"
    else:
        sql += " ORDER BY COALESCE(d.datum, substr(d.erstellt_am, 1, 10)) DESC, d.id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [_dokument_dict(r) for r in conn.execute(sql, werte)]


def _holen(conn, did):
    row = conn.execute(DOKUMENT_SQL + " WHERE d.id=?", (did,)).fetchone()
    if not row:
        raise ApiFehler(404, "Dokument nicht gefunden.")
    return _dokument_dict(row)


@route("POST", r"/api/uploads")
def _upload(a):
    return upload_speichern(a.roh(), a.header.get("X-Dateiname"))


@route("GET", r"/api/dokumente")
def _liste(a):
    with db.verbindung() as conn:
        return dokument_liste(conn, a.q("q"), a.q("kategorie"), a.q("jahr"), a.q("vertrag"), a.q("art"),
                              a.q("nur_abrechnungen") == "1")


@route("POST", r"/api/dokumente")
def _anlegen(a):
    with db.verbindung() as conn:
        return {"id": dokument_anlegen(conn, a.json())}


@route("GET", r"/api/dokumente/(\d+)")
def _detail(a):
    with db.verbindung() as conn:
        return _holen(conn, int(a.treffer[1]))


@route("PUT", r"/api/dokumente/(\d+)")
def _aendern(a):
    did = int(a.treffer[1])
    d = a.json()
    with db.verbindung() as conn:
        alt = _holen(conn, did)
        if not alt["hat_datei"] and "abrechnung" in d and not d["abrechnung"]:
            raise ApiFehler(400, "Dieser Eintrag hat keine Datei – die Abrechnungsangaben können nicht entfernt werden. "
                                 "Lösche ihn stattdessen.")
        meta = _metadaten(conn, d)
        conn.execute(f"UPDATE dokumente SET {', '.join(k + '=?' for k in meta)} WHERE id=?",
                     list(meta.values()) + [did])
        if "abrechnung" in d:
            _abrechnung_speichern(conn, did, _abrechnung_pruefen(conn, d["abrechnung"]) if d["abrechnung"] else None)
        return {"ok": True}


@route("POST", r"/api/dokumente/(\d+)/datei")
def _datei_nachreichen(a):
    """Hängt an einen Eintrag ohne Datei (z. B. eine Abrechnung) nachträglich eine Datei an."""
    did = int(a.treffer[1])
    with db.verbindung() as conn:
        if _holen(conn, did)["hat_datei"]:
            raise ApiFehler(409, "Dieser Eintrag hat bereits eine Datei.")
        quelle, datei = _upload_holen(a.json().get("upload_id"))
        conn.execute("UPDATE dokumente SET datei_id=?, datei_name=?, mime=?, groesse=? WHERE id=? AND datei_id=''",
                     (datei["datei_id"], datei["datei_name"], datei["mime"], datei["groesse"], did))
        _upload_ablegen(quelle, datei["datei_id"])  # wie beim Anlegen: erst nach erfolgreichem UPDATE
    return {"ok": True}


@route("DELETE", r"/api/dokumente/(\d+)")
def _loeschen(a):
    did = int(a.treffer[1])
    with db.verbindung() as conn:
        dok = _holen(conn, did)
        conn.execute("DELETE FROM dokumente WHERE id=?", (did,))
    if not dok["hat_datei"]:
        return {"ok": True}
    try:
        os.remove(db.pfad("dateien", dok["datei_id"]))
    except FileNotFoundError:
        pass
    return {"ok": True}


@route("GET", r"/api/dokumente/(\d+)/datei")
def _datei(a):
    with db.verbindung() as conn:
        dok = _holen(conn, int(a.treffer[1]))
    if not dok["hat_datei"]:
        raise ApiFehler(404, "Zu diesem Eintrag gibt es keine Datei.")
    try:
        with open(db.pfad("dateien", dok["datei_id"]), "rb") as f:
            inhalt = f.read()
    except FileNotFoundError:
        raise ApiFehler(404, "Die Datei fehlt.")
    art = "attachment" if a.q("download") == "1" else "inline"
    return Antwort(200, inhalt, dok["mime"], {
        "Content-Disposition": f"{art}; filename*=UTF-8''{quote(dok['datei_name'])}",
        "Content-Security-Policy": "sandbox"})
