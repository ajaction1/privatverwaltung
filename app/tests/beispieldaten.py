"""Legt einen Datenordner mit Beispieldaten für manuelle Tests an.

Aufruf:  python -m tests.beispieldaten DATENORDNER PASSWORT
"""
import sys
from datetime import date

from pv import auth, db, dokumente

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


def main(daten, passwort):
    db.init(daten)
    auth.passwort_setzen(passwort)
    with db.verbindung() as conn:
        if conn.execute("SELECT COUNT(*) FROM vertraege").fetchone()[0]:
            print("Beispieldaten sind schon vorhanden.")
            return
        for v in (("Handyvertrag", "Telko", 4, 1999, "monatlich", "2025-04-01", 24, 12, 3, "monate", ""),
                  ("Hausrat", "Versicherung AG", 1, 9600, "jaehrlich", "2024-02-01", 12, 12, 3, "monate", ""),
                  ("Streaming", "Film+", 6, 1399, "monatlich", "2023-05-10", 0, 0, 1, "monate", "monatsende")):
            conn.execute("INSERT INTO vertraege (bezeichnung, anbieter, kategorie_id, betrag_cent, rhythmus, beginn, "
                         "mindestlaufzeit_monate, verlaengerung_monate, frist_wert, frist_einheit, frist_zum) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", v)
        heute = date.today()
        vormonat = date(heute.year - (heute.month == 1), (heute.month - 2) % 12 + 1, 1).strftime("%Y-%m")
        for titel, vertrag, ab in (("Handy Vertragsunterlagen", 1, None), ("Hausrat Police", 2, None),
                                   ("Gehalt Vormonat", None, {"art_id": 1, "monat": vormonat,
                                                              "betrag_cent": 285000, "brutto_cent": 420000,
                                                              "arbeitgeber": "Beispiel GmbH"})):
            up = dokumente.upload_speichern(PDF, titel + ".pdf")
            dokumente.dokument_anlegen(conn, {"upload_id": up["upload_id"], "titel": titel, "datum": heute.isoformat(),
                                              "vertrag_id": vertrag, "kategorie_id": 9 if ab else None, "abrechnung": ab})
    print("Beispieldaten angelegt.")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
