"""Finanzübersicht: Fixkosten aus Verträgen, Einkommen aus Abrechnungen, was übrig bleibt."""
from pv import db, fristen
from pv.auth import ApiFehler
from pv.web import route


def fixkosten(conn, heute):
    """Laufende Vertragskosten. Zählt: begonnen und aktiv, oder gekündigt mit Ende ab heute."""
    h = heute.isoformat()
    rows = conn.execute(
        "SELECT v.betrag_cent, v.rhythmus, COALESCE(k.name, 'Ohne Kategorie') AS kategorie "
        "FROM vertraege v LEFT JOIN kategorien k ON k.id = v.kategorie_id "
        "WHERE v.beginn <= ? AND (v.status = 'aktiv' OR (v.status = 'gekuendigt' AND v.gekuendigt_zum >= ?))",
        (h, h))
    summen = {}
    for r in rows:
        summen[r["kategorie"]] = summen.get(r["kategorie"], 0) + fristen.jahresbetrag_cent(r["betrag_cent"], r["rhythmus"])
    gesamt = sum(summen.values())
    kategorien = [{"kategorie": k, "jahr_cent": j, "monat_cent": round(j / 12)}
                  for k, j in sorted(summen.items(), key=lambda e: (-e[1], e[0]))]
    return {"jahr_cent": gesamt, "monat_cent": round(gesamt / 12), "kategorien": kategorien}


def _einkommen_je_monat(conn, bis_monat=None):
    """{monat: (netto, brutto|None, hat_gehalt)} – Gehalt = Einkommensart mit Brutto-Angabe."""
    sql = ("SELECT a.monat, SUM(a.betrag_cent) AS netto, SUM(a.brutto_cent) AS brutto, "
           "MAX(ar.hat_brutto) AS gehalt FROM abrechnungen a JOIN abrechnungsarten ar ON ar.id = a.art_id "
           "WHERE ar.ist_einkommen = 1 AND a.monat IS NOT NULL")
    werte = []
    if bis_monat:
        sql += " AND a.monat <= ?"
        werte.append(bis_monat)
    sql += " GROUP BY a.monat"
    return {r["monat"]: (r["netto"], r["brutto"], bool(r["gehalt"])) for r in conn.execute(sql, werte)}


def einkommen_monate(conn, jahr, heute):
    daten = _einkommen_je_monat(conn)
    aktuell = f"{heute.year:04d}-{heute.month:02d}"
    ergebnis = []
    for m in range(1, 13):
        monat = f"{jahr:04d}-{m:02d}"
        netto, brutto, gehalt = daten.get(monat, (None, None, False))
        ergebnis.append({"monat": monat, "netto_cent": netto, "brutto_cent": brutto,
                         "fehlt": monat <= aktuell and not gehalt})
    return ergebnis


def _monat_minus(monat, n):
    j, m = int(monat[:4]), int(monat[5:7])
    gesamt = j * 12 + m - 1 - n
    return f"{gesamt // 12:04d}-{gesamt % 12 + 1:02d}"


def uebrig(conn, heute):
    daten = _einkommen_je_monat(conn, f"{heute.year:04d}-{heute.month:02d}")
    if not daten:
        return {"letzter_monat": None, "letzter_monat_cent": None, "schnitt12_cent": None, "monate_mit_daten": 0}
    fix = fixkosten(conn, heute)["monat_cent"]
    letzter = max(daten)
    von = _monat_minus(letzter, 11)
    fenster = [netto for monat, (netto, _, _) in daten.items() if von <= monat <= letzter]
    return {"letzter_monat": letzter, "letzter_monat_cent": daten[letzter][0] - fix,
            "schnitt12_cent": round(sum(fenster) / len(fenster)) - fix, "monate_mit_daten": len(fenster)}


def jahressummen(conn, jahr):
    return [dict(r) for r in conn.execute(
        "SELECT ar.name AS art, SUM(a.betrag_cent) AS summe_cent, SUM(a.brutto_cent) AS brutto_summe_cent, "
        "COUNT(*) AS anzahl FROM abrechnungen a JOIN abrechnungsarten ar ON ar.id = a.art_id "
        "WHERE a.jahr = ? GROUP BY ar.id ORDER BY ar.sortierung, ar.name", (jahr,))]


def jahresvergleich(conn):
    ergebnis = {}
    for r in conn.execute(
            "SELECT ar.name AS art, a.jahr, SUM(a.betrag_cent) AS summe FROM abrechnungen a "
            "JOIN abrechnungsarten ar ON ar.id = a.art_id WHERE ar.ist_einkommen = 0 "
            "GROUP BY ar.id, a.jahr ORDER BY ar.sortierung, ar.name, a.jahr"):
        ergebnis.setdefault(r["art"], {})[str(r["jahr"])] = r["summe"]
    return [{"art": art, "jahre": jahre} for art, jahre in ergebnis.items()]


@route("GET", r"/api/finanzen")
def _finanzen(a):
    heute = fristen.heute()
    try:
        jahr = int(a.q("jahr") or heute.year)
    except ValueError:
        raise ApiFehler(400, "Ungültiges Jahr.")
    with db.verbindung() as conn:
        return {"jahr": jahr, "fixkosten": fixkosten(conn, heute), "uebrig": uebrig(conn, heute),
                "einkommen_monate": einkommen_monate(conn, jahr, heute),
                "jahressummen": jahressummen(conn, jahr), "jahresvergleich": jahresvergleich(conn)}
