"""Anmeldung für genau einen Benutzer: Passwort, Sitzungen, Sperre nach Fehlversuchen."""
import hashlib
import hmac
import secrets
import threading
import time

from pv import db

PBKDF2_ITERATIONEN = 310_000
MIN_PASSWORT = 12
SITZUNG_SEKUNDEN = 8 * 3600
MAX_FEHLVERSUCHE = 5
SPERRE_SEKUNDEN = 15 * 60

_fehlversuche = {}
_lock = threading.Lock()


class ApiFehler(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status
        self.text = text


def _hash(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PBKDF2_ITERATIONEN)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONEN}${salt.hex()}${dk.hex()}"


def _pruefe(pw, gespeichert):
    try:
        _, iterationen, salt, dk = gespeichert.split("$")
        test = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(iterationen))
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(test.hex(), dk)


_DUMMY = _hash(secrets.token_hex(8))  # gleiche Rechenzeit, auch wenn noch kein Passwort gesetzt ist


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def fehlversuche_zuruecksetzen():
    with _lock:
        _fehlversuche.clear()


def _gesperrt(ip):
    jetzt = time.time()
    with _lock:
        liste = [t for t in _fehlversuche.get(ip, []) if t > jetzt - SPERRE_SEKUNDEN]
        _fehlversuche[ip] = liste
        return len(liste) >= MAX_FEHLVERSUCHE


def _fehlversuch(ip):
    with _lock:
        if len(_fehlversuche) > 5000:
            grenze = time.time() - SPERRE_SEKUNDEN
            for k in [k for k, v in _fehlversuche.items() if not v or v[-1] < grenze]:
                del _fehlversuche[k]
        _fehlversuche.setdefault(ip, []).append(time.time())


def passwort_setzen(neu):
    if len(neu or "") < MIN_PASSWORT:
        raise ApiFehler(400, f"Das Passwort muss mindestens {MIN_PASSWORT} Zeichen lang sein.")
    with db.verbindung() as conn:
        db.setze_einstellung(conn, "passwort_hash", _hash(neu))
        conn.execute("DELETE FROM sitzungen")


def _neue_sitzung(conn):
    token = secrets.token_urlsafe(32)
    jetzt = time.time()
    conn.execute("DELETE FROM sitzungen WHERE ablauf < ?", (jetzt,))
    conn.execute("INSERT INTO sitzungen (token_hash, ablauf) VALUES (?, ?)",
                 (_token_hash(token), jetzt + SITZUNG_SEKUNDEN))
    return token


def anmelden(passwort, ip):
    if _gesperrt(ip):
        raise ApiFehler(429, "Zu viele Fehlversuche. Bitte in 15 Minuten erneut versuchen.")
    with db.verbindung() as conn:
        gespeichert = db.einstellung(conn, "passwort_hash")
        ok = _pruefe(passwort or "", gespeichert or _DUMMY) and gespeichert is not None
        if not ok:
            _fehlversuch(ip)
            raise ApiFehler(401, "Passwort falsch.")
        with _lock:
            _fehlversuche.pop(ip, None)
        return _neue_sitzung(conn)


def sitzung_gueltig(token):
    if not token:
        return False
    jetzt = time.time()
    with db.verbindung() as conn:
        row = conn.execute("SELECT ablauf FROM sitzungen WHERE token_hash=?",
                           (_token_hash(token),)).fetchone()
        if not row or row["ablauf"] < jetzt:
            return False
        conn.execute("UPDATE sitzungen SET ablauf=? WHERE token_hash=?",
                     (jetzt + SITZUNG_SEKUNDEN, _token_hash(token)))
        return True


def abmelden(token):
    if token:
        with db.verbindung() as conn:
            conn.execute("DELETE FROM sitzungen WHERE token_hash=?", (_token_hash(token),))


def passwort_aendern(alt, neu, token):
    with db.verbindung() as conn:
        if not _pruefe(alt or "", db.einstellung(conn, "passwort_hash") or _DUMMY):
            raise ApiFehler(400, "Das bisherige Passwort ist falsch.")
    passwort_setzen(neu)  # löscht alle Sitzungen …
    with db.verbindung() as conn:  # … die eigene bleibt bestehen
        conn.execute("INSERT INTO sitzungen (token_hash, ablauf) VALUES (?, ?)",
                     (_token_hash(token), time.time() + SITZUNG_SEKUNDEN))
