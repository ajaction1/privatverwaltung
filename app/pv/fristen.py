"""Reine Datumslogik für Verträge: Laufzeitende, Kündigungstermin, Beträge.

Regeln nach BGB § 188: Eine Frist von n Monaten ab Beginn endet mit dem Tag vor dem
entsprechenden Tag n Monate später; fehlt dieser Tag im Zielmonat, mit dem Monatsletzten.
"""
import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

RHYTHMUS_PRO_JAHR = {"monatlich": 12, "vierteljaehrlich": 4, "halbjaehrlich": 2, "jaehrlich": 1}


@dataclass
class Vertragsdaten:
    beginn: date
    mindestlaufzeit_monate: int
    verlaengerung_monate: int
    frist_wert: int
    frist_einheit: str
    frist_zum: str
    status: str
    gekuendigt_zum: Optional[date]
    vertragsende: Optional[date] = None  # nur für frist_zum == "vertragsende"


@dataclass
class Fristinfo:
    art: str  # befristet | unbefristet | gekuendigt | beendet
    laufzeitende: Optional[date]
    kuendigen_bis: Optional[date]
    fruehestens_zum: Optional[date]


def _monatsletzter(jahr, monat):
    return calendar.monthrange(jahr, monat)[1]


def _monate_addieren(d, n):
    """d plus n Monate (n darf negativ sein); Tag wird am Monatsende gekappt."""
    gesamt = d.year * 12 + (d.month - 1) + n
    jahr, monat = divmod(gesamt, 12)
    monat += 1
    return date(jahr, monat, min(d.day, _monatsletzter(jahr, monat)))


def periodenende(beginn, monate):
    ziel = _monate_addieren(beginn, monate)
    if ziel.day < beginn.day:  # entsprechender Tag fehlt im Zielmonat
        return ziel
    return ziel - timedelta(days=1)


def minus_frist(stichtag, wert, einheit):
    if einheit == "tage":
        return stichtag - timedelta(days=wert)
    if einheit == "wochen":
        return stichtag - timedelta(weeks=wert)
    return _monate_addieren(stichtag + timedelta(days=1), -wert) - timedelta(days=1)


def plus_frist(d, wert, einheit):
    if einheit == "tage":
        return d + timedelta(days=wert)
    if einheit == "wochen":
        return d + timedelta(weeks=wert)
    return _monate_addieren(d, wert)


def aufrunden(d, zum):
    if zum == "monatsende":
        return date(d.year, d.month, _monatsletzter(d.year, d.month))
    if zum == "quartalsende":
        monat = ((d.month - 1) // 3 + 1) * 3
        return date(d.year, monat, _monatsletzter(d.year, monat))
    return d


def jahresbetrag_cent(betrag_cent, rhythmus):
    return betrag_cent * RHYTHMUS_PRO_JAHR[rhythmus]


def _unbefristet(v, heute):
    zum = aufrunden(plus_frist(heute, v.frist_wert, v.frist_einheit), v.frist_zum)
    return Fristinfo("unbefristet", None, None, zum)


def _ab_vertragsende(v, heute):
    """Kündigung zum eingetragenen Vertragsende; danach ggf. Verlängerung ab diesem Tag."""
    k = 0
    while True:
        if k == 0:
            ende = v.vertragsende
        else:
            ende = periodenende(v.vertragsende + timedelta(days=1), k * v.verlaengerung_monate)
        bis = minus_frist(ende, v.frist_wert, v.frist_einheit)
        if bis >= heute:
            return Fristinfo("befristet", ende, bis, None)
        if v.verlaengerung_monate <= 0:
            return _unbefristet(v, heute)
        rest_monate = (heute.year - bis.year) * 12 + (heute.month - bis.month)
        k += max(1, (rest_monate - 1) // v.verlaengerung_monate)


def fristinfo(v, heute):
    if v.status == "beendet":
        return Fristinfo("beendet", None, None, None)
    if v.status == "gekuendigt":
        return Fristinfo("gekuendigt", v.gekuendigt_zum, None, None)
    if v.frist_zum == "vertragsende" and v.vertragsende:
        return _ab_vertragsende(v, heute)
    if v.mindestlaufzeit_monate <= 0:
        return _unbefristet(v, heute)
    k = 0
    while True:
        monate = v.mindestlaufzeit_monate + k * v.verlaengerung_monate
        ende = aufrunden(periodenende(v.beginn, monate), v.frist_zum)
        bis = minus_frist(ende, v.frist_wert, v.frist_einheit)
        if bis >= heute:
            return Fristinfo("befristet", ende, bis, None)
        if v.verlaengerung_monate <= 0:
            return _unbefristet(v, heute)
        # direkt zur passenden Periode springen statt jahrzehntelang zu zählen
        rest_monate = (heute.year - bis.year) * 12 + (heute.month - bis.month)
        # vorsichtig springen (einen Monat weniger), damit keine Periode übersprungen wird
        k += max(1, (rest_monate - 1) // v.verlaengerung_monate)


def heute():
    """Heutiges Datum (zentral, damit Tests es festlegen können)."""
    return date.today()
