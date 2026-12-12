"""HTTP-Server: Routing, Anmeldung, statische Dateien, Sicherheitsheader."""
import json
import mimetypes
import os
import re
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, unquote, urlparse

from pv import auth
from pv.auth import ApiFehler

MAX_UPLOAD = 25 * 1024 * 1024
mimetypes.add_type("font/woff2", ".woff2")  # nicht jedes System kennt den Typ
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
JSON_CT = "application/json; charset=utf-8"

ROUTEN = []
PROTOKOLL = True  # Zugriffe auf der Konsole ausgeben (in Tests aus)


def route(methode, muster):
    """Decorator: registriert fn(anfrage) für Methode und Pfad-Regex (ganzer Pfad)."""
    def deko(fn):
        ROUTEN.append((methode, re.compile(muster + r"\Z"), fn))
        return fn
    return deko


@dataclass
class Anfrage:
    methode: str
    pfad: str
    query: dict
    json: Callable
    roh: Callable
    header: object
    ip: str
    token: object
    treffer: object = None

    def q(self, name, standard=None):
        werte = self.query.get(name)
        return werte[0] if werte else standard


@dataclass
class Antwort:
    status: int
    body: bytes
    content_type: str = JSON_CT
    header: dict = field(default_factory=dict)


def _json_antwort(status, daten, header=None):
    return Antwort(status, json.dumps(daten, ensure_ascii=False).encode("utf-8"), JSON_CT, header or {})


def _cookie(token, max_age=auth.SITZUNG_SEKUNDEN):
    return f"sid={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}"


def _auth_route(a):
    if a.pfad == "/api/auth/status" and a.methode == "GET":
        return _json_antwort(200, {"angemeldet": auth.sitzung_gueltig(a.token)})
    if a.pfad == "/api/auth/anmelden" and a.methode == "POST":
        token = auth.anmelden(str(a.json().get("passwort") or ""), a.ip)
        return _json_antwort(200, {"ok": True}, {"Set-Cookie": _cookie(token)})
    if a.pfad == "/api/auth/abmelden" and a.methode == "POST":
        auth.abmelden(a.token)
        return _json_antwort(200, {"ok": True}, {"Set-Cookie": _cookie("", 0)})
    if a.pfad == "/api/auth/passwort" and a.methode == "POST":
        if not auth.sitzung_gueltig(a.token):
            raise ApiFehler(401, "Bitte anmelden.")
        d = a.json()
        auth.passwort_aendern(str(d.get("alt") or ""), str(d.get("neu") or ""), a.token)
        return _json_antwort(200, {"ok": True})
    raise ApiFehler(404, "Nicht gefunden.")


class Handler(BaseHTTPRequestHandler):
    server_version = "privatverwaltung"
    sys_version = ""
    timeout = 60  # langsame oder hängende Verbindungen nicht ewig offen halten

    def log_message(self, fmt, *args):
        if not PROTOKOLL:
            return
        print(f"[{datetime.now():%H:%M:%S}] {self.command} {urlparse(self.path).path} "
              f"-> {args[1] if len(args) > 1 else ''}", flush=True)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    # --- Hilfen
    def _senden(self, a):
        self.send_response(a.status)
        self.send_header("Content-Type", a.content_type)
        self.send_header("Content-Length", str(len(a.body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in a.header.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(a.body)

    def _laenge(self):
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiFehler(400, "Ungültige Anfrage.")
        if laenge < 0:
            raise ApiFehler(400, "Ungültige Anfrage.")
        if laenge > MAX_UPLOAD + 1024:
            self.close_connection = True
            if laenge <= 3 * MAX_UPLOAD:  # Rest lesen und verwerfen, damit der Browser die Meldung bekommt
                rest = laenge
                while rest > 0:
                    stueck = self.rfile.read(min(rest, 1024 * 1024))
                    if not stueck:
                        break
                    rest -= len(stueck)
            raise ApiFehler(413, f"Datei zu groß (max. {MAX_UPLOAD // 1024 // 1024} MB).")
        return laenge

    def _roh(self):
        if not hasattr(self, "_body"):
            laenge = self._laenge()
            self._body = self.rfile.read(laenge) if laenge else b""
        return self._body

    def _json(self):
        roh = self._roh()
        if not roh:
            return {}
        try:
            daten = json.loads(roh.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiFehler(400, "Ungültige Anfrage (kein JSON).")
        if not isinstance(daten, dict):
            raise ApiFehler(400, "Ungültige Anfrage (JSON-Objekt erwartet).")
        return daten

    def _token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "")
        except Exception:
            return None
        return c["sid"].value if "sid" in c else None

    # --- Ablauf
    def _dispatch(self, methode):
        url = urlparse(self.path)
        pfad = url.path.rstrip("/") or "/"
        try:
            if not pfad.startswith("/api/") and pfad != "/api":
                if methode != "GET":
                    raise ApiFehler(405, "Methode nicht erlaubt.")
                return self._senden(self._statisch(url.path))
            if methode != "GET" and self.headers.get("X-PV") != "1":
                self.close_connection = True
                raise ApiFehler(403, "Anfrage abgelehnt.")
            self._laenge()  # zu große Anfragen sofort abweisen
            a = Anfrage(methode, pfad, parse_qs(url.query), self._json, self._roh, self.headers,
                        self.client_address[0], self._token())
            if pfad.startswith("/api/auth/"):
                return self._senden(_auth_route(a))
            if not auth.sitzung_gueltig(a.token):
                raise ApiFehler(401, "Bitte anmelden.")
            for m, muster, fn in ROUTEN:
                treffer = muster.match(pfad)
                if treffer and m == methode:
                    a.treffer = treffer
                    ergebnis = fn(a)
                    if not isinstance(ergebnis, Antwort):
                        ergebnis = _json_antwort(200, ergebnis)
                    return self._senden(ergebnis)
            raise ApiFehler(404, "Nicht gefunden.")
        except ApiFehler as e:
            self._senden(_json_antwort(e.status, {"fehler": e.text}))
        except Exception:
            traceback.print_exc()
            self._senden(_json_antwort(500, {"fehler": "Interner Fehler."}))

    def _statisch(self, roher_pfad):
        pfad = unquote(roher_pfad)
        teile = [t for t in pfad.split("/") if t]
        if any(t in ("..", ".") or "\\" in t or ":" in t for t in teile):
            raise ApiFehler(404, "Nicht gefunden.")
        datei = os.path.realpath(os.path.join(STATIC_DIR, *teile)) if teile else ""
        basis = os.path.realpath(STATIC_DIR)
        if not datei or not datei.startswith(basis + os.sep) or not os.path.isfile(datei):
            datei = os.path.join(basis, "index.html")
        ctype = mimetypes.guess_type(datei)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        if datei.endswith(".webmanifest"):
            ctype = "application/manifest+json; charset=utf-8"
        with open(datei, "rb") as f:
            return Antwort(200, f.read(), ctype)


def server_starten(host, port):
    ThreadingHTTPServer.daemon_threads = True
    return ThreadingHTTPServer((host, port), Handler)
