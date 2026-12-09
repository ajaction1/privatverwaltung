"""Verträge, Kategorien und Abrechnungsarten."""
import sqlite3
from datetime import date, datetime

from pv import db, fristen
from pv.auth import ApiFehler
from pv.web import route

RHYTHMEN = tuple(fristen.RHYTHMUS_PRO_JAHR)
EINHEITEN = ("tage", "wochen", "monate")
ZUM = ("", "monatsende", "quartalsende", "vertragsende")
STATUS = ("aktiv", "gekuendigt", "beendet")
FELDER = ["bezeichnung", "anbieter", "kategorie_id", "vertragsnummer", "betrag_cent", "rhythmus",
          "beginn", "mindestlaufzeit_monate", "verlaengerung_monate", "frist_wert", "frist_einheit",
          "frist_zum", "status", "gekuendigt_zum", "vertragsende", "erinnerung", "notizen"]


# --- Prüfhilfen (auch von anderen Modulen genutzt)
def text(d, feld, pflicht=False, name=None):
    wert = d.get(feld)
    wert = "" if wert is None else str(wert).strip()
    if pflicht and not wert:
        raise ApiFehler(400, f"Bitte „{name or feld}“ angeben.")
    return wert


def ganzzahl(d, feld, name=None, minimum=None, standard=None, pflicht=False, maximum=None):
    wert = d.get(feld)
    if wert is None or wert == "":
        if pflicht:
            raise ApiFehler(400, f"Bitte „{name or feld}“ angeben.")
        return standard
    if isinstance(wert, bool) or not isinstance(wert, (int, str)):
        raise ApiFehler(400, f"„{name or feld}“ muss eine ganze Zahl sein.")
    try:
        wert = int(wert)
    except ValueError:
        raise ApiFehler(400, f"„{name or feld}“ muss eine ganze Zahl sein.")
    if minimum is not None and wert < minimum:
        raise ApiFehler(400, f"„{name or feld}“ darf nicht kleiner als {minimum} sein.")
    if maximum is not None and wert > maximum:
        raise ApiFehler(400, f"„{name or feld}“ darf nicht größer als {maximum} sein.")
    return wert


def datum(d, feld, name=None, pflicht=False):
    wert = text(d, feld)
    if not wert:
        if pflicht:
            raise ApiFehler(400, f"Bitte „{name or feld}“ angeben.")
        return None
    try:
        tag = date.fromisoformat(wert)
    except ValueError:
        raise ApiFehler(400, f"„{name or feld}“ ist kein gültiges Datum (JJJJ-MM-TT).")
    if not 1900 <= tag.year <= 2200:
        raise ApiFehler(400, f"„{name or feld}“: Jahr muss zwischen 1900 und 2200 liegen.")
    return tag.isoformat()


def auswahl(d, feld, erlaubt, name=None, standard=None):
    wert = d.get(feld, standard)
    if wert is None:
        wert = standard
    if wert not in erlaubt:
        raise ApiFehler(400, f"Ungültiger Wert für „{name or feld}“.")
    return wert


def kategorie_pruefen(conn, kid):
    if kid is not None and not conn.execute("SELECT 1 FROM kategorien WHERE id=?", (kid,)).fetchone():
        raise ApiFehler(400, "Diese Kategorie gibt es nicht.")
    return kid


def jetzt_text():
    return datetime.now().isoformat(timespec="seconds")


# --- Verträge
def vertrag_pruefen(conn, d):
    v = {
        "bezeichnung": text(d, "bezeichnung", True, "Bezeichnung"),
        "anbieter": text(d, "anbieter"),
        "kategorie_id": kategorie_pruefen(conn, ganzzahl(d, "kategorie_id", "Kategorie")),
        "vertragsnummer": text(d, "vertragsnummer"),
        "betrag_cent": ganzzahl(d, "betrag_cent", "Betrag", minimum=0, pflicht=True),
        "rhythmus": auswahl(d, "rhythmus", RHYTHMEN, "Zahlungsrhythmus"),
        "beginn": datum(d, "beginn", "Beginn", pflicht=True),
        "mindestlaufzeit_monate": ganzzahl(d, "mindestlaufzeit_monate", "Mindestlaufzeit", 0, 0, maximum=600),
        "verlaengerung_monate": ganzzahl(d, "verlaengerung_monate", "Verlängerung", 0, 0, maximum=120),
        "frist_wert": ganzzahl(d, "frist_wert", "Kündigungsfrist", 0, 0, maximum=3650),
        "frist_einheit": d.get("frist_einheit") or None,
        "frist_zum": auswahl(d, "frist_zum", ZUM, "Frist zum", ""),
        "status": auswahl(d, "status", STATUS, "Status", "aktiv"),
        "gekuendigt_zum": datum(d, "gekuendigt_zum", "gekündigt zum"),
        "vertragsende": datum(d, "vertragsende", "Vertragsende"),
        "erinnerung": 0 if d.get("erinnerung") is False or d.get("erinnerung") == 0 else 1,
        "notizen": text(d, "notizen"),
    }
    if v["frist_einheit"] is not None and v["frist_einheit"] not in EINHEITEN:
        raise ApiFehler(400, "Ungültige Einheit der Kündigungsfrist.")
    if v["frist_wert"] > 0 and v["frist_einheit"] is None:
        raise ApiFehler(400, "Bitte die Einheit der Kündigungsfrist angeben (Tage, Wochen, Monate).")
    if v["frist_einheit"] is None:
        v["frist_einheit"] = "monate"
    if v["vertragsende"] and v["vertragsende"] < v["beginn"]:
        raise ApiFehler(400, "„Vertragsende“ darf nicht vor dem Beginn liegen.")
    if v["frist_zum"] == "vertragsende" and not v["vertragsende"]:
        raise ApiFehler(400, "Für „Frist endet zum Vertragsende“ bitte ein Vertragsende eintragen.")
    if v["status"] == "gekuendigt" and not v["gekuendigt_zum"]:
        raise ApiFehler(400, "Bitte angeben, zu welchem Datum gekündigt wurde.")
    return v


def _vertragsdaten(row):
    return fristen.Vertragsdaten(
        beginn=date.fromisoformat(row["beginn"]),
        mindestlaufzeit_monate=row["mindestlaufzeit_monate"],
        verlaengerung_monate=row["verlaengerung_monate"],
        frist_wert=row["frist_wert"], frist_einheit=row["frist_einheit"] or "monate",
        frist_zum=row["frist_zum"] or "", status=row["status"],
        gekuendigt_zum=date.fromisoformat(row["gekuendigt_zum"]) if row["gekuendigt_zum"] else None,
        vertragsende=date.fromisoformat(row["vertragsende"]) if row["vertragsende"] else None)


def _iso(d):
    return d.isoformat() if d else None


def _mit_frist(row, heute):
    v = dict(row)
    f = fristen.fristinfo(_vertragsdaten(row), heute)
    v["frist"] = {"art": f.art, "laufzeitende": _iso(f.laufzeitende), "kuendigen_bis": _iso(f.kuendigen_bis),
                  "fruehestens_zum": _iso(f.fruehestens_zum),
                  "tage_bis": (f.kuendigen_bis - heute).days if f.kuendigen_bis else None}
    v["monat_cent"] = round(fristen.jahresbetrag_cent(row["betrag_cent"], row["rhythmus"]) / 12)
    v["erinnerung"] = bool(row["erinnerung"])
    return v


VERTRAG_SQL = ("SELECT v.*, k.name AS kategorie FROM vertraege v "
               "LEFT JOIN kategorien k ON k.id = v.kategorie_id")


def vertrag_liste(conn, heute, kategorie=None, status=None):
    sql, werte = VERTRAG_SQL + " WHERE 1=1", []
    if kategorie:
        sql += " AND v.kategorie_id=?"
        werte.append(kategorie)
    if status:
        sql += " AND v.status=?"
        werte.append(status)
    sql += " ORDER BY v.bezeichnung COLLATE NOCASE"
    return [_mit_frist(r, heute) for r in conn.execute(sql, werte)]


def fristen_naechste(conn, heute, tage=90):
    liste = [v for v in vertrag_liste(conn, heute) if v["frist"]["art"] == "befristet"
             and 0 <= v["frist"]["tage_bis"] <= tage]
    return sorted(liste, key=lambda v: v["frist"]["tage_bis"])


def vertrag_holen(conn, vid, heute):
    row = conn.execute(VERTRAG_SQL + " WHERE v.id=?", (vid,)).fetchone()
    if not row:
        raise ApiFehler(404, "Vertrag nicht gefunden.")
    return _mit_frist(row, heute)


@route("GET", r"/api/vertraege")
def _liste(a):
    with db.verbindung() as conn:
        return vertrag_liste(conn, fristen.heute(), a.q("kategorie"), a.q("status"))


@route("POST", r"/api/vertraege")
def _anlegen(a):
    with db.verbindung() as conn:
        v = vertrag_pruefen(conn, a.json())
        v["erstellt_am"] = v["geaendert_am"] = jetzt_text()
        cur = conn.execute(f"INSERT INTO vertraege ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})",
                           list(v.values()))
        return {"id": cur.lastrowid}


@route("GET", r"/api/vertraege/(\d+)")
def _detail(a):
    from pv import dokumente
    vid = int(a.treffer[1])
    with db.verbindung() as conn:
        v = vertrag_holen(conn, vid, fristen.heute())
        v["dokumente"] = dokumente.dokument_liste(conn, vertrag=vid)
        return v


@route("PUT", r"/api/vertraege/(\d+)")
def _aendern(a):
    vid = int(a.treffer[1])
    with db.verbindung() as conn:
        vertrag_holen(conn, vid, fristen.heute())
        v = vertrag_pruefen(conn, a.json())
        v["geaendert_am"] = jetzt_text()
        conn.execute(f"UPDATE vertraege SET {', '.join(k + '=?' for k in v)} WHERE id=?",
                     list(v.values()) + [vid])
        return {"ok": True}


@route("DELETE", r"/api/vertraege/(\d+)")
def _loeschen(a):
    vid = int(a.treffer[1])
    with db.verbindung() as conn:
        vertrag_holen(conn, vid, fristen.heute())
        conn.execute("DELETE FROM erinnerungen WHERE vertrag_id=?", (vid,))
        conn.execute("DELETE FROM vertraege WHERE id=?", (vid,))
        return {"ok": True}


# --- Kategorien
@route("GET", r"/api/kategorien")
def _kategorien(a):
    with db.verbindung() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, name, sortierung FROM kategorien ORDER BY sortierung, name")]


def _kategorie_daten(conn, d, kid=None):
    alt = conn.execute("SELECT * FROM kategorien WHERE id=?", (kid,)).fetchone() if kid else None
    name = text(d, "name", pflicht=True, name="Name")
    sortierung = ganzzahl(d, "sortierung", "Sortierung", standard=alt["sortierung"] if alt else None)
    if sortierung is None:
        sortierung = (conn.execute("SELECT MAX(sortierung) FROM kategorien").fetchone()[0] or 0) + 1
    return name, sortierung


def _eindeutig(fn):
    try:
        return fn()
    except sqlite3.IntegrityError:
        raise ApiFehler(400, "Diesen Namen gibt es schon.")


@route("POST", r"/api/kategorien")
def _kategorie_neu(a):
    with db.verbindung() as conn:
        name, sortierung = _kategorie_daten(conn, a.json())
        cur = _eindeutig(lambda: conn.execute(
            "INSERT INTO kategorien (name, sortierung) VALUES (?, ?)", (name, sortierung)))
        return {"id": cur.lastrowid}


@route("PUT", r"/api/kategorien/(\d+)")
def _kategorie_aendern(a):
    kid = int(a.treffer[1])
    with db.verbindung() as conn:
        if not conn.execute("SELECT 1 FROM kategorien WHERE id=?", (kid,)).fetchone():
            raise ApiFehler(404, "Kategorie nicht gefunden.")
        name, sortierung = _kategorie_daten(conn, a.json(), kid)
        _eindeutig(lambda: conn.execute("UPDATE kategorien SET name=?, sortierung=? WHERE id=?",
                                        (name, sortierung, kid)))
        return {"ok": True}


@route("DELETE", r"/api/kategorien/(\d+)")
def _kategorie_loeschen(a):
    kid = int(a.treffer[1])
    with db.verbindung() as conn:
        n = conn.execute("SELECT (SELECT COUNT(*) FROM vertraege WHERE kategorie_id=?) + "
                         "(SELECT COUNT(*) FROM dokumente WHERE kategorie_id=?)", (kid, kid)).fetchone()[0]
        if n:
            raise ApiFehler(409, f"Die Kategorie wird noch {n}-mal verwendet. "
                                 "Bitte zuerst die Verträge bzw. Dokumente umstellen.")
        conn.execute("DELETE FROM kategorien WHERE id=?", (kid,))
        return {"ok": True}


# --- Abrechnungsarten
ART_FELDER = ("name", "ist_einkommen", "hat_brutto", "zeitraum", "betrag_bezeichnung", "sortierung")


@route("GET", r"/api/arten")
def _arten(a):
    with db.verbindung() as conn:
        return [dict(r, ist_einkommen=bool(r["ist_einkommen"]), hat_brutto=bool(r["hat_brutto"]))
                for r in conn.execute("SELECT * FROM abrechnungsarten ORDER BY sortierung, name")]


def _art_daten(conn, d):
    sortierung = ganzzahl(d, "sortierung", "Sortierung")
    if sortierung is None:
        sortierung = (conn.execute("SELECT MAX(sortierung) FROM abrechnungsarten").fetchone()[0] or 0) + 1
    return (text(d, "name", True, "Name"), 1 if d.get("ist_einkommen") else 0,
            1 if d.get("hat_brutto") else 0, auswahl(d, "zeitraum", ("monat", "jahr"), "Zeitraum"),
            text(d, "betrag_bezeichnung", True, "Betragsbezeichnung"), sortierung)


@route("POST", r"/api/arten")
def _art_neu(a):
    with db.verbindung() as conn:
        werte = _art_daten(conn, a.json())
        cur = _eindeutig(lambda: conn.execute(
            f"INSERT INTO abrechnungsarten ({', '.join(ART_FELDER)}) VALUES (?, ?, ?, ?, ?, ?)", werte))
        return {"id": cur.lastrowid}


@route("PUT", r"/api/arten/(\d+)")
def _art_aendern(a):
    aid = int(a.treffer[1])
    with db.verbindung() as conn:
        if not conn.execute("SELECT 1 FROM abrechnungsarten WHERE id=?", (aid,)).fetchone():
            raise ApiFehler(404, "Art nicht gefunden.")
        werte = _art_daten(conn, a.json())
        _eindeutig(lambda: conn.execute(
            f"UPDATE abrechnungsarten SET {', '.join(f + '=?' for f in ART_FELDER)} WHERE id=?",
            werte + (aid,)))
        return {"ok": True}


@route("DELETE", r"/api/arten/(\d+)")
def _art_loeschen(a):
    aid = int(a.treffer[1])
    with db.verbindung() as conn:
        n = conn.execute("SELECT COUNT(*) FROM abrechnungen WHERE art_id=?", (aid,)).fetchone()[0]
        if n:
            raise ApiFehler(409, f"Diese Art wird noch von {n} Abrechnung(en) verwendet.")
        conn.execute("DELETE FROM abrechnungsarten WHERE id=?", (aid,))
        return {"ok": True}
