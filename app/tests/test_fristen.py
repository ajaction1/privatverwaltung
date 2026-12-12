import unittest
from datetime import date

from pv.fristen import (Vertragsdaten, aufrunden, fristinfo, jahresbetrag_cent, minus_frist,
                        periodenende, plus_frist)

HEUTE = date(2026, 12, 9)


def V(beginn=date(2025, 1, 1), mind=0, verl=0, wert=0, einheit="monate", zum="",
      status="aktiv", gekuendigt_zum=None, ende=None):
    return Vertragsdaten(beginn=beginn, mindestlaufzeit_monate=mind, verlaengerung_monate=verl,
                         frist_wert=wert, frist_einheit=einheit, frist_zum=zum, status=status,
                         gekuendigt_zum=gekuendigt_zum, vertragsende=ende)


class ZumVertragsende(unittest.TestCase):
    """„Frist endet: zum Vertragsende“ – gekündigt wird genau zum eingetragenen Enddatum."""

    def test_vor_dem_ende(self):
        f = fristinfo(V(zum="vertragsende", wert=1, ende=date(2027, 3, 15), mind=24), HEUTE)
        self.assertEqual((f.art, f.laufzeitende, f.kuendigen_bis), ("befristet", date(2027, 3, 15), date(2027, 2, 15)))

    def test_ende_verpasst_verlaengert_sich(self):
        f = fristinfo(V(zum="vertragsende", wert=3, verl=12, ende=date(2026, 6, 15)), HEUTE)
        self.assertEqual((f.art, f.laufzeitende, f.kuendigen_bis), ("befristet", date(2027, 6, 15), date(2027, 3, 15)))

    def test_ende_verpasst_ohne_verlaengerung_unbefristet(self):
        f = fristinfo(V(zum="vertragsende", wert=14, einheit="tage", ende=date(2026, 6, 15)), HEUTE)
        self.assertEqual((f.art, f.fruehestens_zum), ("unbefristet", date(2026, 12, 23)))

    def test_altes_ende_springt_richtig(self):
        f = fristinfo(V(zum="vertragsende", wert=1, verl=12, ende=date(2000, 1, 31)), HEUTE)
        self.assertEqual((f.laufzeitende, f.kuendigen_bis), (date(2027, 1, 31), date(2026, 12, 31)))

    def test_frist_genau_heute(self):
        f = fristinfo(V(zum="vertragsende", wert=0, ende=HEUTE), HEUTE)
        self.assertEqual((f.art, f.kuendigen_bis), ("befristet", HEUTE))


class Hilfsfunktionen(unittest.TestCase):
    def test_periodenende_normal(self):
        self.assertEqual(periodenende(date(2024, 3, 15), 1), date(2024, 4, 14))

    def test_periodenende_kappung(self):
        self.assertEqual(periodenende(date(2024, 1, 31), 1), date(2024, 2, 29))

    def test_minus_frist_monate(self):
        self.assertEqual(minus_frist(date(2027, 3, 31), 3, "monate"), date(2026, 12, 31))

    def test_minus_frist_monate_mitte(self):
        self.assertEqual(minus_frist(date(2027, 4, 14), 1, "monate"), date(2027, 3, 14))

    def test_minus_frist_tage(self):
        self.assertEqual(minus_frist(date(2027, 3, 31), 30, "tage"), date(2027, 3, 1))

    def test_minus_frist_wochen(self):
        self.assertEqual(minus_frist(date(2027, 3, 31), 2, "wochen"), date(2027, 3, 17))

    def test_plus_frist_monate_kappung(self):
        self.assertEqual(plus_frist(date(2027, 1, 31), 1, "monate"), date(2027, 2, 28))

    def test_aufrunden(self):
        self.assertEqual(aufrunden(date(2027, 1, 20), ""), date(2027, 1, 20))
        self.assertEqual(aufrunden(date(2027, 2, 3), "monatsende"), date(2027, 2, 28))
        self.assertEqual(aufrunden(date(2027, 5, 3), "quartalsende"), date(2027, 6, 30))

    def test_jahresbetrag(self):
        self.assertEqual([jahresbetrag_cent(1000, r) for r in
                          ("monatlich", "vierteljaehrlich", "halbjaehrlich", "jaehrlich")],
                         [12000, 4000, 2000, 1000])


class Fristinfo(unittest.TestCase):
    def test_befristet_erste_periode(self):
        f = fristinfo(V(beginn=date(2025, 4, 1), mind=24, verl=12, wert=3), HEUTE)
        self.assertEqual((f.art, f.laufzeitende, f.kuendigen_bis),
                         ("befristet", date(2027, 3, 31), date(2026, 12, 31)))

    def test_befristet_verlaengert(self):
        f = fristinfo(V(beginn=date(2025, 4, 1), mind=24, verl=12, wert=3), date(2027, 1, 5))
        self.assertEqual((f.laufzeitende, f.kuendigen_bis), (date(2028, 3, 31), date(2027, 12, 31)))

    def test_kuendigen_bis_heute_zaehlt_noch(self):
        f = fristinfo(V(beginn=date(2025, 4, 1), mind=24, verl=12, wert=3), date(2026, 12, 31))
        self.assertEqual(f.kuendigen_bis, date(2026, 12, 31))

    def test_nach_mindestlaufzeit_unbefristet(self):
        f = fristinfo(V(beginn=date(2025, 1, 1), mind=12, verl=0, wert=1), HEUTE)
        self.assertEqual((f.art, f.fruehestens_zum, f.kuendigen_bis),
                         ("unbefristet", date(2027, 1, 9), None))

    def test_unbefristet_monatsende(self):
        f = fristinfo(V(beginn=date(2024, 1, 15), wert=1, zum="monatsende"), HEUTE)
        self.assertEqual(f.fruehestens_zum, date(2027, 1, 31))

    def test_unbefristet_quartalsende(self):
        f = fristinfo(V(beginn=date(2024, 1, 15), wert=6, einheit="wochen", zum="quartalsende"), HEUTE)
        self.assertEqual(f.fruehestens_zum, date(2027, 3, 31))

    def test_gekuendigt(self):
        f = fristinfo(V(mind=24, verl=12, wert=3, status="gekuendigt",
                        gekuendigt_zum=date(2027, 2, 28)), HEUTE)
        self.assertEqual((f.art, f.laufzeitende, f.kuendigen_bis),
                         ("gekuendigt", date(2027, 2, 28), None))

    def test_alter_vertrag_springt_richtig(self):
        f = fristinfo(V(beginn=date(2000, 1, 1), mind=12, verl=12, wert=3), HEUTE)
        self.assertEqual((f.laufzeitende, f.kuendigen_bis), (date(2027, 12, 31), date(2027, 9, 30)))

    def test_beendet(self):
        self.assertEqual(fristinfo(V(status="beendet"), HEUTE).art, "beendet")


if __name__ == "__main__":
    unittest.main()


class SprungRegression(unittest.TestCase):
    def test_alter_monatsvertrag_letzte_tage_vor_frist(self):
        v = V(beginn=date(2016, 11, 17), mind=3, verl=1, wert=4, einheit="wochen", zum="monatsende")
        f = fristinfo(v, date(2026, 12, 1))
        self.assertEqual((f.laufzeitende, f.kuendigen_bis), (date(2026, 12, 31), date(2026, 12, 3)))

    def test_sprung_gleich_schrittweiser_suche(self):
        import random
        from pv.fristen import aufrunden, minus_frist, periodenende
        rnd = random.Random(4711)
        for _ in range(20000):
            v = V(beginn=date(rnd.randint(2005, 2026), rnd.randint(1, 12), rnd.randint(1, 28)),
                  mind=rnd.choice([1, 3, 12, 24]), verl=rnd.choice([1, 3, 12]),
                  wert=rnd.choice([1, 2, 4, 14, 30, 3]), einheit=rnd.choice(["tage", "wochen", "monate"]),
                  zum=rnd.choice(["", "monatsende", "quartalsende"]))
            heute = date(2026, rnd.randint(1, 12), rnd.randint(1, 28))
            k = 0
            while True:
                ende = aufrunden(periodenende(v.beginn, v.mindestlaufzeit_monate + k * v.verlaengerung_monate),
                                 v.frist_zum)
                bis = minus_frist(ende, v.frist_wert, v.frist_einheit)
                if bis >= heute:
                    break
                k += 1
            f = fristinfo(v, heute)
            self.assertEqual((f.laufzeitende, f.kuendigen_bis), (ende, bis), (v, heute))
