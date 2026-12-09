"""SQLite-Datenbank: Schema, Startdaten, Einstellungen."""
import os
import sqlite3
from contextlib import contextmanager

DATEN_DIR = None
DB_NAME = "privat.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS kategorien (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, sortierung INT
);
CREATE TABLE IF NOT EXISTS abrechnungsarten (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, ist_einkommen INT NOT NULL,
    hat_brutto INT NOT NULL, zeitraum TEXT CHECK(zeitraum IN ('monat','jahr')),
    betrag_bezeichnung TEXT NOT NULL, sortierung INT
);
CREATE TABLE IF NOT EXISTS vertraege (
    id INTEGER PRIMARY KEY, bezeichnung TEXT NOT NULL, anbieter TEXT,
    kategorie_id INT REFERENCES kategorien, vertragsnummer TEXT,
    betrag_cent INT NOT NULL CHECK(betrag_cent >= 0),
    rhythmus TEXT CHECK(rhythmus IN ('monatlich','vierteljaehrlich','halbjaehrlich','jaehrlich')),
    beginn TEXT NOT NULL, mindestlaufzeit_monate INT NOT NULL DEFAULT 0,
    verlaengerung_monate INT NOT NULL DEFAULT 0,
    frist_wert INT NOT NULL DEFAULT 0,
    frist_einheit TEXT CHECK(frist_einheit IN ('tage','wochen','monate')),
    frist_zum TEXT NOT NULL DEFAULT '' CHECK(frist_zum IN ('','monatsende','quartalsende')),
    status TEXT NOT NULL DEFAULT 'aktiv' CHECK(status IN ('aktiv','gekuendigt','beendet')),
    gekuendigt_zum TEXT, erinnerung INT NOT NULL DEFAULT 1, notizen TEXT,
    erstellt_am TEXT, geaendert_am TEXT
);
CREATE TABLE IF NOT EXISTS dokumente (
    id INTEGER PRIMARY KEY, titel TEXT NOT NULL, kategorie_id INT REFERENCES kategorien,
    datum TEXT, stichworte TEXT, notiz TEXT,
    vertrag_id INT REFERENCES vertraege ON DELETE SET NULL,
    datei_id TEXT NOT NULL, datei_name TEXT NOT NULL, mime TEXT NOT NULL, groesse INT,
    erstellt_am TEXT
);
CREATE TABLE IF NOT EXISTS abrechnungen (
    dokument_id INT PRIMARY KEY REFERENCES dokumente ON DELETE CASCADE,
    art_id INT NOT NULL REFERENCES abrechnungsarten, monat TEXT, jahr INT NOT NULL,
    betrag_cent INT NOT NULL, brutto_cent INT, arbeitgeber TEXT
);
CREATE TABLE IF NOT EXISTS erinnerungen (
    vertrag_id INT, kuendigen_bis TEXT, stufe INT, gesendet_am TEXT,
    PRIMARY KEY (vertrag_id, kuendigen_bis, stufe)
);
CREATE TABLE IF NOT EXISTS einstellungen (schluessel TEXT PRIMARY KEY, wert TEXT);
CREATE TABLE IF NOT EXISTS sitzungen (token_hash TEXT PRIMARY KEY, ablauf REAL NOT NULL);
"""

START_KATEGORIEN = ["Versicherung", "Wohnen", "Energie", "Telefon & Internet", "Auto & Mobilität",
                    "Abos & Mitgliedschaften", "Finanzen & Steuer", "Gesundheit", "Arbeit", "Sonstiges"]
START_ARTEN = [
    ("Gehaltsabrechnung", 1, 1, "monat", "Netto"),
    ("Sonstiges Einkommen", 1, 0, "monat", "Betrag"),
    ("Nebenkostenabrechnung", 0, 0, "jahr", "Nachzahlung/Guthaben"),
    ("Strom/Gas/Wasser-Abrechnung", 0, 0, "jahr", "Nachzahlung/Guthaben"),
    ("Steuerbescheid", 0, 0, "jahr", "Erstattung/Nachzahlung"),
    ("Sonstige Abrechnung", 0, 0, "jahr", "Betrag"),
]


def pfad(*teile):
    return os.path.join(DATEN_DIR, *teile)


def init(daten_dir):
    global DATEN_DIR
    DATEN_DIR = os.path.abspath(daten_dir)
    for name in ("dateien", "uploads", "status"):
        os.makedirs(pfad(name), exist_ok=True)
    conn = sqlite3.connect(pfad(DB_NAME))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM kategorien").fetchone()[0] == 0:
            conn.executemany("INSERT INTO kategorien (name, sortierung) VALUES (?, ?)",
                             [(n, i) for i, n in enumerate(START_KATEGORIEN, 1)])
        if conn.execute("SELECT COUNT(*) FROM abrechnungsarten").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO abrechnungsarten (name, ist_einkommen, hat_brutto, zeitraum, "
                "betrag_bezeichnung, sortierung) VALUES (?, ?, ?, ?, ?, ?)",
                [a + (i,) for i, a in enumerate(START_ARTEN, 1)])
        conn.commit()
    finally:
        conn.close()


@contextmanager
def verbindung():
    conn = sqlite3.connect(pfad(DB_NAME), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def einstellung(conn, schluessel, standard=None):
    row = conn.execute("SELECT wert FROM einstellungen WHERE schluessel=?", (schluessel,)).fetchone()
    return row[0] if row else standard


def setze_einstellung(conn, schluessel, wert):
    if wert is None:
        conn.execute("DELETE FROM einstellungen WHERE schluessel=?", (schluessel,))
    else:
        conn.execute("INSERT INTO einstellungen (schluessel, wert) VALUES (?, ?) "
                     "ON CONFLICT(schluessel) DO UPDATE SET wert=excluded.wert", (schluessel, wert))
