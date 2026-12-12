"use strict";
/* Private Verwaltung – Oberfläche ohne Bibliotheken.
   Nutzertexte werden nur über textContent ausgegeben (Funktion el), nie über innerHTML. */

const inhalt = document.getElementById("inhalt");
const kopf = document.getElementById("kopf");

// Menü zum Auf- und Zuklappen (nur auf schmalen Bildschirmen sichtbar)
const menueKnopf = document.getElementById("menue-knopf");
function menueSetzen(offen) {
  kopf.classList.toggle("menue-offen", offen);
  menueKnopf.setAttribute("aria-expanded", offen ? "true" : "false");
}
menueKnopf.addEventListener("click", () => menueSetzen(!kopf.classList.contains("menue-offen")));
document.addEventListener("keydown", e => { if (e.key === "Escape") menueSetzen(false); });
document.addEventListener("click", e => { if (!kopf.contains(e.target)) menueSetzen(false); });
let kategorien = [];
let arten = [];

// ---------- Hilfen ----------
function el(tag, attrs, ...kinder) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "value") e.value = v;
    else if (k === "checked") e.checked = !!v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const kind of kinder.flat()) {
    if (kind === null || kind === undefined || kind === false) continue;
    e.append(kind instanceof Node ? kind : document.createTextNode(String(kind)));
  }
  return e;
}

function euro(cent) {
  if (cent === null || cent === undefined) return "–";
  return (cent / 100).toLocaleString("de-DE", { style: "currency", currency: "EUR" });
}

function datumDe(iso) {
  if (!iso) return "";
  return `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
}

function monatDe(ym) {
  const namen = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
  return `${namen[Number(ym.slice(5, 7)) - 1]} ${ym.slice(0, 4)}`;
}

function zeitDe(iso) {
  if (!iso) return "noch nie";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" });
}

function betragLesen(text, feldname) {
  const t = String(text || "").trim().replace(/\s|€/g, "");
  if (!t) return null;
  if (!/^-?\d{1,3}(\.\d{3})*(,\d{1,2})?$|^-?\d+(,\d{1,2})?$|^-?\d+\.\d{1,2}$/.test(t)) {
    throw new Error(`„${feldname}“: bitte einen Betrag wie 12,99 eingeben.`);
  }
  let normal = t;
  if (/,/.test(t)) normal = t.replace(/\./g, "").replace(",", ".");
  return Math.round(Number(normal) * 100);
}

function betragText(cent) {
  if (cent === null || cent === undefined) return "";
  return (cent / 100).toFixed(2).replace(".", ",");
}

function melden(text, fehler) {
  const m = document.getElementById("meldung");
  m.textContent = text;
  m.className = "meldung" + (fehler ? " fehler" : "");
  m.hidden = false;
  clearTimeout(melden.t);
  melden.t = setTimeout(() => { m.hidden = true; }, fehler ? 6000 : 2500);
}

class Abgemeldet extends Error {}

async function api(methode, pfad, daten, extraHeader) {
  const opt = { method: methode, credentials: "same-origin", headers: { "X-PV": "1", ...(extraHeader || {}) } };
  if (daten instanceof Blob || daten instanceof ArrayBuffer) {
    opt.body = daten;
  } else if (daten !== undefined) {
    opt.body = JSON.stringify(daten);
    opt.headers["Content-Type"] = "application/json";
  }
  let r;
  try { r = await fetch(pfad, opt); }
  catch (_) { throw new Error("Keine Verbindung zur App – ist das Heimnetz bzw. VPN aktiv?"); }
  let body = null;
  try { body = await r.json(); } catch (_) { /* keine JSON-Antwort */ }
  if (r.status === 401 && !pfad.startsWith("/api/auth/")) {
    zeigeLogin();
    throw new Abgemeldet();
  }
  if (!r.ok) throw new Error((body && body.fehler) || `Fehler ${r.status}`);
  return body;
}

async function sicher(fn, knopf) {
  if (knopf) knopf.disabled = true;
  try { return await fn(); }
  catch (e) { if (!(e instanceof Abgemeldet)) melden(e.message, true); }
  finally { if (knopf) knopf.disabled = false; }
}

function feld(beschriftung, eingabe, breit) {
  const id = "f" + Math.random().toString(36).slice(2, 9);
  eingabe.id = eingabe.id || id;
  return el("div", { class: "feld" + (breit ? " breit" : "") }, el("label", { for: eingabe.id }, beschriftung), eingabe);
}

function auswahlListe(optionen, wert, leer) {
  const s = el("select", {});
  if (leer !== undefined) s.append(el("option", { value: "" }, leer));
  for (const [v, t] of optionen) s.append(el("option", { value: v }, t));
  s.value = wert === null || wert === undefined ? "" : String(wert);
  return s;
}

function aboKategorie() {
  return kategorien.find(k => /^abo/i.test(k.name)) || null;
}

function istAbo(v) {
  const k = aboKategorie();
  return !!k && Number(v.kategorie_id) === k.id;
}

function kategorieAuswahl(wert, leer = "– keine –") {
  return auswahlListe(kategorien.map(k => [k.id, k.name]), wert, leer);
}

async function stammdatenLaden() {
  [kategorien, arten] = await Promise.all([api("GET", "/api/kategorien"), api("GET", "/api/arten")]);
}

function seite(titel, ...kinder) {
  inhalt.replaceChildren(el("h1", {}, titel), ...kinder);
}

function frageLoeschen(was) {
  return confirm(`${was} wirklich löschen? Das lässt sich nicht rückgängig machen.`);
}

// ---------- Anmeldung ----------
function zeigeLogin() {
  kopf.hidden = true;
  const pw = el("input", { type: "password", autocomplete: "current-password", required: true });
  const knopf = el("button", { type: "submit" }, "Anmelden");
  const form = el("form", { class: "karte login", onsubmit: e => {
    e.preventDefault();
    sicher(async () => {
      await api("POST", "/api/auth/anmelden", { passwort: pw.value });
      await start();
    }, knopf);
  } }, el("h1", { class: "login-banner" }, el("img", { src: "/logo-name.png", alt: "AJ Privat", width: 900, height: 300 })),
    feld("Passwort", pw), knopf);
  inhalt.replaceChildren(form);
  pw.focus();
}

// ---------- Fristen-Text ----------
const EINHEIT = { tage: ["Tag", "Tage"], wochen: ["Woche", "Wochen"], monate: ["Monat", "Monate"] };

function fristText(v) {
  const f = v.frist;
  if (f.art === "befristet") {
    return `Läuft bis ${datumDe(f.laufzeitende)} · kündigen bis ${datumDe(f.kuendigen_bis)} (noch ${f.tage_bis} Tage)`;
  }
  if (f.art === "unbefristet") {
    const e = EINHEIT[v.frist_einheit] || EINHEIT.monate;
    const frist = v.frist_wert ? `mit ${v.frist_wert} ${e[v.frist_wert === 1 ? 0 : 1]} Frist` : "ohne Frist";
    const zum = v.frist_zum === "monatsende" ? " zum Monatsende" : v.frist_zum === "quartalsende" ? " zum Quartalsende" : "";
    return `Kündbar ${frist}${zum}, frühestens zum ${datumDe(f.fruehestens_zum)}`;
  }
  if (f.art === "gekuendigt") return `Gekündigt zum ${datumDe(f.laufzeitende)}`;
  return "Beendet";
}

function fristKlasse(tage) {
  return tage <= 7 ? "rot" : tage <= 28 ? "gelb" : "";
}

// ---------- Start ----------
async function seiteStart() {
  const d = await api("GET", "/api/start");
  const warnungen = d.warnungen.map(w => el("div", { class: "warnung" }, w));
  const fristen = d.fristen.length
    ? d.fristen.map(v => el("a", { href: `#/vertraege/${v.id}`, class: `karte frist ${fristKlasse(v.frist.tage_bis)}`,
        style: "display:block;text-decoration:none;color:inherit" },
        el("div", { class: "zeile" }, el("strong", {}, v.bezeichnung), el("span", {}, `noch ${v.frist.tage_bis} Tage`)),
        el("div", {}, `kündigen bis ${datumDe(v.frist.kuendigen_bis)}`),
        el("div", { class: "leise" }, [v.anbieter, `Laufzeitende ${datumDe(v.frist.laufzeitende)}`].filter(Boolean).join(" · "))))
    : [el("p", { class: "leise" }, "Keine Kündigungsfristen in den nächsten 90 Tagen.")];
  const u = d.uebrig;
  const uebrig = u.letzter_monat
    ? [el("div", { class: `zahl ${u.letzter_monat_cent < 0 ? "negativ" : ""}` }, euro(u.letzter_monat_cent)),
       el("div", { class: "leise" }, `im ${monatDe(u.letzter_monat)}`),
       el("div", {}, `Ø ${u.monate_mit_daten} Monat(e): `, el("strong", {}, euro(u.schnitt12_cent)))]
    : [el("p", { class: "leise" }, "Noch keine Gehaltsabrechnung erfasst.")];
  const docs = d.neueste_dokumente.length
    ? el("ul", { class: "liste" }, d.neueste_dokumente.map(x => el("li", {},
        el("div", { class: "zeile" }, el("a", { href: `#/dokumente/${x.id}` }, x.titel), el("span", { class: "leise" }, datumDe(x.datum))))))
    : el("p", { class: "leise" }, "Noch keine Dokumente.");
  seite("Übersicht", ...warnungen,
    el("h2", {}, "Nächste Kündigungsfristen"), ...fristen,
    el("div", { class: "raster drei" },
      el("div", { class: "karte" }, el("h2", {}, "Fixkosten"), el("div", { class: "zahl" }, euro(d.fixkosten.monat_cent)),
        el("div", { class: "leise" }, `pro Monat · ${euro(d.fixkosten.jahr_cent)} pro Jahr`)),
      el("div", { class: "karte" }, el("h2", {}, "Übrig nach Fixkosten"), ...uebrig),
      el("div", { class: "karte" }, el("h2", {}, "Zuletzt hinzugefügt"), docs)),
    el("p", { class: "leise" }, `Fristen zuletzt geprüft: ${zeitDe(d.fristen_letzte_pruefung)}`));
}

// ---------- Verträge ----------
const RHYTHMUS = [["monatlich", "monatlich"], ["vierteljaehrlich", "vierteljährlich"], ["halbjaehrlich", "halbjährlich"], ["jaehrlich", "jährlich"]];
const STATUS = [["aktiv", "aktiv"], ["gekuendigt", "gekündigt"], ["beendet", "beendet"]];

async function seiteVertraege() {
  const filterKat = kategorieAuswahl(seiteVertraege.kat, "Alle Kategorien");
  const filterStatus = auswahlListe(STATUS, seiteVertraege.status, "Alle Status");
  const liste = el("div", {});
  const reiterLeiste = el("div", { class: "reiter", role: "tablist" });
  const bereich = el("div", {});
  const vertragWerkzeuge = el("div", { class: "werkzeuge" }, filterKat, filterStatus,
    el("a", { class: "knopf", href: "#/vertraege/neu" }, "Neuer Vertrag"),
    el("a", { class: "knopf zweit", href: "#/vertraege/neu?abo=1" }, "Neues Abo"));
  let doks = null;
  let alle = [];
  const REITER = [["alle", "Alle", () => true], ["vertraege", "Verträge", v => !istAbo(v)], ["abos", "Abos", istAbo]];
  function reiterKnopf(schluessel, aktiv, titel, unten, anzahl) {
    return el("button", { type: "button", role: "tab", class: "reiter-knopf" + (schluessel === aktiv ? " aktiv" : ""),
      "aria-selected": schluessel === aktiv ? "true" : "false",
      onclick: () => {
        seiteVertraege.reiter = schluessel;
        history.replaceState(null, "", schluessel === "dokumente" ? "#/dokumente" : "#/vertraege");
        sicher(zeichnen);
      } },
      el("span", { class: "reiter-titel" }, `${titel} `, anzahl === null ? null : el("span", { class: "reiter-anzahl" }, String(anzahl))),
      el("span", { class: "reiter-summe" }, unten));
  }
  async function zeichnen() {
    const aktiv = seiteVertraege.reiter || "alle";
    reiterLeiste.replaceChildren(...REITER.map(([schluessel, titel, passt]) => {
      const auswahl = alle.filter(passt);
      const summe = auswahl.filter(v => v.status === "aktiv").reduce((s, v) => s + (v.monat_cent || 0), 0);
      return reiterKnopf(schluessel, aktiv, titel, `${euro(summe)} /Monat`, auswahl.length);
    }), reiterKnopf("dokumente", aktiv, "Dokumente", "durchsuchen", null));
    if (aktiv === "dokumente") {
      if (!doks) {
        doks = dokumenteBereich();
        await doks.laden();
      }
      bereich.replaceChildren(doks.werkzeuge, doks.liste);
      return;
    }
    bereich.replaceChildren(vertragWerkzeuge, liste);
    const vs = alle.filter(REITER.find(r => r[0] === aktiv)[2]);
    liste.replaceChildren(vs.length ? el("div", { class: "karte" }, el("ul", { class: "liste vertragsliste" }, vs.map(v => el("li", {},
      el("a", { class: "vertrag", href: `#/vertraege/${v.id}` },
        el("div", { class: "zeile" },
          el("span", { class: "vertrag-name" }, v.bezeichnung),
          el("span", { class: "vertrag-betrag" }, euro(v.monat_cent), el("small", {}, " /Monat"))),
        [v.anbieter, v.kategorie, v.vertragsende].some(Boolean)
          ? el("div", { class: "vertrag-info" }, [v.anbieter, v.kategorie,
            v.vertragsende && `endet am ${datumDe(v.vertragsende)}`].filter(Boolean).join(" · ")) : null,
        el("div", { class: "vertrag-frist " + (v.frist.art === "befristet" ? fristKlasse(v.frist.tage_bis) : "") },
          fristText(v)))))))
      : el("p", { class: "leise" }, aktiv === "abos" && !aboKategorie()
        ? "Für Abos fehlt die Kategorie „Abos & Mitgliedschaften“ (unter Einstellungen anlegen)."
        : aktiv === "abos" ? "Noch keine Abos." : "Keine Verträge gefunden."));
  }
  async function laden() {
    seiteVertraege.kat = filterKat.value;
    seiteVertraege.status = filterStatus.value;
    const q = new URLSearchParams();
    if (filterKat.value) q.set("kategorie", filterKat.value);
    if (filterStatus.value) q.set("status", filterStatus.value);
    alle = await api("GET", "/api/vertraege?" + q);
    await zeichnen();
  }
  filterKat.addEventListener("change", () => sicher(laden));
  filterStatus.addEventListener("change", () => sicher(laden));
  seite("Verträge", reiterLeiste, bereich);
  await laden();
}

async function seiteVertrag(id) {
  if (id === "neu") return vertragFormular(null);
  const v = await api("GET", `/api/vertraege/${id}`);
  const rhythmus = Object.fromEntries(RHYTHMUS)[v.rhythmus];
  seite(v.bezeichnung,
    el("div", { class: "karte" + (v.frist.art === "befristet" ? ` frist ${fristKlasse(v.frist.tage_bis)}` : "") },
      el("strong", {}, fristText(v)),
      v.frist.art === "befristet" && !v.erinnerung ? el("div", { class: "leise" }, "Erinnerung per Mail ist ausgeschaltet.") : null),
    el("div", { class: "karte" }, el("table", {}, el("tbody", {},
      [["Anbieter", v.anbieter], ["Kategorie", v.kategorie], ["Vertragsnummer", v.vertragsnummer],
       ["Betrag", `${euro(v.betrag_cent)} ${rhythmus} (${euro(v.monat_cent)}/Monat)`],
       ["Beginn", datumDe(v.beginn)],
       ["Vertragsende", v.vertragsende ? datumDe(v.vertragsende) : ""],
       ["Mindestlaufzeit", v.mindestlaufzeit_monate ? `${v.mindestlaufzeit_monate} Monate` : "keine"],
       ["Verlängerung", v.verlaengerung_monate ? `um ${v.verlaengerung_monate} Monate` : "unbefristet"],
       ["Notizen", v.notizen]].filter(z => z[1]).map(([k, w]) => el("tr", {}, el("th", {}, k), el("td", {}, w)))))),
    el("div", { class: "werkzeuge" },
      el("a", { class: "knopf", href: `#/vertraege/${v.id}/bearbeiten` }, "Bearbeiten"),
      el("button", { class: "gefahr", onclick: e => {
        if (!frageLoeschen(`Vertrag „${v.bezeichnung}“`)) return;
        sicher(async () => { await api("DELETE", `/api/vertraege/${v.id}`); melden("Vertrag gelöscht. Die Dokumente bleiben erhalten."); location.hash = "#/vertraege"; }, e.target);
      } }, "Löschen")),
    el("h2", {}, "Dokumente"),
    dokumentListe(v.dokumente),
    el("div", { class: "werkzeuge" }, el("a", { class: "knopf zweit", href: `#/dokumente/neu?vertrag=${v.id}` }, "Dokument hinzufügen")));
}

async function vertragFormular(id, abo = false) {
  const v = id ? await api("GET", `/api/vertraege/${id}`) : {
    rhythmus: "monatlich", status: "aktiv", erinnerung: !abo, frist_einheit: "monate", frist_zum: "",
    mindestlaufzeit_monate: 0, verlaengerung_monate: abo ? 0 : 12, frist_wert: 0,
    kategorie_id: abo && aboKategorie() ? aboKategorie().id : null, beginn: new Date().toISOString().slice(0, 10) };
  const f = {
    bezeichnung: el("input", { value: v.bezeichnung || "", required: true, placeholder: abo ? "z. B. Netflix" : "z. B. Handyvertrag" }),
    anbieter: el("input", { value: v.anbieter || "" }),
    kategorie_id: kategorieAuswahl(v.kategorie_id),
    vertragsnummer: el("input", { value: v.vertragsnummer || "" }),
    betrag: el("input", { value: betragText(v.betrag_cent), inputmode: "decimal", placeholder: "12,99", required: true }),
    rhythmus: auswahlListe(RHYTHMUS, v.rhythmus),
    beginn: el("input", { type: "date", value: v.beginn || "", required: true }),
    vertragsende: el("input", { type: "date", value: v.vertragsende || "", min: v.beginn || "" }),
    mindestlaufzeit_monate: el("input", { type: "number", min: 0, value: v.mindestlaufzeit_monate }),
    verlaengerung_monate: el("input", { type: "number", min: 1, value: v.verlaengerung_monate || 12 }),
    frist_wert: el("input", { type: "number", min: 0, value: v.frist_wert }),
    frist_einheit: auswahlListe([["tage", "Tage"], ["wochen", "Wochen"], ["monate", "Monate"]], v.frist_einheit || "monate"),
    frist_zum: auswahlListe([["", "–"], ["monatsende", "zum Monatsende"], ["quartalsende", "zum Quartalsende"], ["vertragsende", "zum Vertragsende (genaues Datum)"]], v.frist_zum || ""),
    status: auswahlListe(STATUS, v.status),
    gekuendigt_zum: el("input", { type: "date", value: v.gekuendigt_zum || "" }),
    erinnerung: el("input", { type: "checkbox", checked: v.erinnerung }),
    notizen: el("textarea", {}, v.notizen || ""),
  };
  const name = "verl" + Math.random().toString(36).slice(2, 7);
  const verlUm = el("input", { type: "radio", name, checked: !!v.verlaengerung_monate || !id });
  const verlUnbefristet = el("input", { type: "radio", name, checked: id && !v.verlaengerung_monate });
  const gekFeld = feld("Gekündigt zum", f.gekuendigt_zum);
  const zumEndeHinweis = el("p", { class: "leise breit" },
    "Gekündigt wird genau zum eingetragenen Vertragsende – auch mitten im Monat. Die Mindestlaufzeit zählt dann nicht; "
    + "verpasst du die Frist, verlängert sich der Vertrag ab diesem Tag wie oben angegeben.");
  const sichtbarkeit = () => {
    gekFeld.classList.toggle("versteckt", f.status.value !== "gekuendigt");
    const zumEnde = f.frist_zum.value === "vertragsende";
    zumEndeHinweis.classList.toggle("versteckt", !zumEnde);
    f.vertragsende.required = zumEnde;
    f.verlaengerung_monate.disabled = verlUnbefristet.checked;
  };
  [f.status, verlUm, verlUnbefristet, f.frist_zum].forEach(x => x.addEventListener("change", sichtbarkeit));
  f.beginn.addEventListener("change", () => { f.vertragsende.min = f.beginn.value; });
  const knopf = el("button", { type: "submit" }, "Speichern");
  const form = el("form", { class: "karte", onsubmit: e => {
    e.preventDefault();
    sicher(async () => {
      const daten = {
        bezeichnung: f.bezeichnung.value, anbieter: f.anbieter.value, kategorie_id: f.kategorie_id.value || null,
        vertragsnummer: f.vertragsnummer.value, betrag_cent: betragLesen(f.betrag.value, "Betrag"),
        rhythmus: f.rhythmus.value, beginn: f.beginn.value, vertragsende: f.vertragsende.value || null,
        mindestlaufzeit_monate: f.mindestlaufzeit_monate.value || 0,
        verlaengerung_monate: verlUnbefristet.checked ? 0 : (f.verlaengerung_monate.value || 0),
        frist_wert: f.frist_wert.value || 0, frist_einheit: f.frist_einheit.value, frist_zum: f.frist_zum.value,
        status: f.status.value, gekuendigt_zum: f.status.value === "gekuendigt" ? f.gekuendigt_zum.value : null,
        erinnerung: f.erinnerung.checked, notizen: f.notizen.value };
      if (id) await api("PUT", `/api/vertraege/${id}`, daten);
      if (abo) Object.assign(daten, { mindestlaufzeit_monate: 0, verlaengerung_monate: 0, frist_wert: 0,
        frist_einheit: "monate", frist_zum: "", status: "aktiv", gekuendigt_zum: null, erinnerung: false });
      const neu = id ? { id } : await api("POST", "/api/vertraege", daten);
      melden("Gespeichert.");
      location.hash = `#/vertraege/${neu.id}`;
    }, knopf);
  } },
    abo ? el("div", { class: "felder" },
      feld("Name des Abos", f.bezeichnung), feld("Anbieter", f.anbieter),
      feld("Betrag in €", f.betrag), feld("Zahlungsrhythmus", f.rhythmus),
      feld("Seit", f.beginn), feld("Endet am (freiwillig)", f.vertragsende), aboKategorie() ? null : feld("Kategorie", f.kategorie_id),
      feld("Notizen", f.notizen, true),
      el("p", { class: "leise breit" }, "Abos gelten als jederzeit kündbar. Hat es eine Mindestlaufzeit oder Kündigungsfrist, "
        + "lege es besser als „Neuer Vertrag“ an – dann erinnert dich die App an die Frist."))
    : el("div", { class: "felder" },
      feld("Bezeichnung", f.bezeichnung), feld("Anbieter", f.anbieter),
      feld("Kategorie", f.kategorie_id), feld("Vertrags- / Kundennummer", f.vertragsnummer),
      feld("Betrag in €", f.betrag), feld("Zahlungsrhythmus", f.rhythmus),
      feld("Beginn", f.beginn), feld("Vertragsende (freiwillig)", f.vertragsende),
      feld("Mindestlaufzeit in Monaten (0 = keine)", f.mindestlaufzeit_monate),
      el("div", { class: "feld breit" }, el("label", {}, "Nach Ablauf der Mindestlaufzeit"),
        el("label", { class: "auswahl" }, verlUm, "verlängert sich um", f.verlaengerung_monate, "Monate"),
        el("label", { class: "auswahl" }, verlUnbefristet, "unbefristet, jederzeit mit Frist kündbar")),
      el("div", { class: "feld" }, el("label", {}, "Kündigungsfrist"), el("div", { class: "inline" }, f.frist_wert, f.frist_einheit)),
      feld("Frist endet", f.frist_zum), zumEndeHinweis,
      feld("Status", f.status), gekFeld,
      el("div", { class: "feld breit" }, el("label", { class: "auswahl" }, f.erinnerung, "Per Mail an die Kündigungsfrist erinnern (4 Wochen und 1 Woche vorher)")),
      feld("Notizen", f.notizen, true)),
    el("div", { class: "werkzeuge" }, knopf, el("a", { class: "knopf zweit", href: id ? `#/vertraege/${id}` : "#/vertraege" }, "Abbrechen")));
  sichtbarkeit();
  seite(id ? "Vertrag bearbeiten" : abo ? "Neues Abo" : "Neuer Vertrag", form);
  f.bezeichnung.focus();
}

// ---------- Dokumente ----------
function dokumentListe(docs) {
  if (!docs.length) return el("p", { class: "leise" }, "Keine Dokumente.");
  return el("div", { class: "karte" }, el("ul", { class: "liste" }, docs.map(d => el("li", {},
    el("div", { class: "zeile" }, el("a", { href: `#/dokumente/${d.id}` }, d.titel),
      el("span", { class: "leise" }, datumDe(d.datum))),
    el("div", { class: "leise" }, [d.kategorie, d.vertrag, d.abrechnung && `${d.abrechnung.art}: ${euro(d.abrechnung.betrag_cent)}`,
      d.stichworte, d.hat_datei ? "" : "ohne Datei"].filter(Boolean).join(" · "))))));
}

function dokumenteBereich() {
  const suche = el("input", { type: "search", placeholder: "Suchen (Titel, Stichwort, Notiz, Anbieter)", value: seiteDokumente.q || "" });
  const kat = kategorieAuswahl(seiteDokumente.kat, "Alle Kategorien");
  const jahrAktuell = new Date().getFullYear();
  const jahr = auswahlListe(Array.from({ length: 12 }, (_, i) => [jahrAktuell - i, jahrAktuell - i]), seiteDokumente.jahr, "Alle Jahre");
  const liste = el("div", {});
  async function laden() {
    Object.assign(seiteDokumente, { q: suche.value, kat: kat.value, jahr: jahr.value });
    const q = new URLSearchParams();
    if (suche.value.trim()) q.set("q", suche.value.trim());
    if (kat.value) q.set("kategorie", kat.value);
    if (jahr.value) q.set("jahr", jahr.value);
    liste.replaceChildren(dokumentListe(await api("GET", "/api/dokumente?" + q)));
  }
  let t;
  suche.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => sicher(laden), 250); });
  kat.addEventListener("change", () => sicher(laden));
  jahr.addEventListener("change", () => sicher(laden));
  return { werkzeuge: el("div", { class: "werkzeuge" }, suche, kat, jahr,
    el("a", { class: "knopf", href: "#/dokumente/neu" }, "Hochladen")), liste, laden, suche };
}

// Dokumente sind ein Reiter in „Verträge“
function seiteDokumente() {
  seiteVertraege.reiter = "dokumente";
  return seiteVertraege();
}

function artFelder(ab, artAuswahl) {
  // Zusatzfelder je nach gewählter Abrechnungsart
  const box = el("div", { class: "felder breit" });
  const w = {
    monat: el("input", { type: "month", value: ab && ab.monat || "" }),
    jahr: el("input", { type: "number", min: 1900, max: 2200, value: ab && ab.jahr || new Date().getFullYear() }),
    betrag: el("input", { inputmode: "decimal", placeholder: "0,00", value: ab ? betragText(Math.abs(ab.betrag_cent)) : "" }),
    richtung: auswahlListe([["minus", "Nachzahlung (du zahlst)"], ["plus", "Guthaben / Erstattung (du bekommst)"]],
      ab && ab.betrag_cent > 0 ? "plus" : "minus"),
    brutto: el("input", { inputmode: "decimal", placeholder: "0,00", value: ab ? betragText(ab.brutto_cent) : "" }),
    arbeitgeber: el("input", { value: ab && ab.arbeitgeber || "" }),
  };
  function zeichnen() {
    const art = arten.find(a => String(a.id) === artAuswahl.value);
    box.replaceChildren();
    if (!art) return;
    box.append(art.zeitraum === "monat" ? feld("Monat", w.monat) : feld("Jahr", w.jahr));
    box.append(feld(`${art.betrag_bezeichnung} in €`, w.betrag));
    if (!art.ist_einkommen) box.append(feld("Art des Betrags", w.richtung));
    if (art.hat_brutto) box.append(feld("Brutto in €", w.brutto), feld("Arbeitgeber", w.arbeitgeber));
  }
  artAuswahl.addEventListener("change", zeichnen);
  zeichnen();
  return {
    box,
    lesen() {
      const art = arten.find(a => String(a.id) === artAuswahl.value);
      if (!art) return null;
      let betrag = betragLesen(w.betrag.value, art.betrag_bezeichnung);
      if (betrag === null) throw new Error(`Bitte „${art.betrag_bezeichnung}“ angeben.`);
      if (!art.ist_einkommen) betrag = Math.abs(betrag) * (w.richtung.value === "plus" ? 1 : -1);
      return { art_id: art.id, monat: art.zeitraum === "monat" ? w.monat.value : null,
        jahr: art.zeitraum === "jahr" ? w.jahr.value : null, betrag_cent: betrag,
        brutto_cent: art.hat_brutto ? betragLesen(w.brutto.value, "Brutto") : null,
        arbeitgeber: art.hat_brutto ? w.arbeitgeber.value : null };
    },
  };
}

async function vertragOptionen() {
  const vs = await api("GET", "/api/vertraege");
  return vs.map(v => [v.id, v.anbieter ? `${v.bezeichnung} (${v.anbieter})` : v.bezeichnung]);
}

async function seiteUpload(params) {
  const nurAbrechnung = params.get("abrechnung") === "1";
  const vertragOpt = await vertragOptionen();
  const datei = el("input", { type: "file", accept: "application/pdf,image/jpeg,image/png", class: "versteckt" });
  const kamera = el("input", { type: "file", accept: "image/jpeg,image/png", capture: "environment", class: "versteckt" });
  const status = el("p", { class: "leise" }, nurAbrechnung
    ? "Datei ist freiwillig (PDF, JPG oder PNG, höchstens 25 MB) – ohne Datei werden nur die Angaben gespeichert."
    : "Noch keine Datei gewählt (PDF, JPG oder PNG, höchstens 25 MB). Bei Abrechnungen ist sie freiwillig.");
  let upload = null;
  const titel = el("input", { required: true });
  const datum = el("input", { type: "date", value: new Date().toISOString().slice(0, 10) });
  const kat = kategorieAuswahl(null);
  const vertrag = auswahlListe(vertragOpt, params.get("vertrag"), "– kein Vertrag –");
  const stichworte = el("input", { placeholder: "z. B. steuer, garantie" });
  const notiz = el("textarea", {});
  const artAuswahl = auswahlListe(arten.map(a => [a.id, a.name]), nurAbrechnung && arten[0] ? arten[0].id : "",
    nurAbrechnung ? undefined : "– keine Abrechnung –");
  const af = artFelder(null, artAuswahl);
  async function hochladen(input) {
    const f = input.files[0];
    if (!f) return;
    upload = null;
    input.value = "";
    if (f.size > 25 * 1024 * 1024) {
      melden(`„${f.name}“ ist zu groß (max. 25 MB).`, true);
      status.textContent = "Datei zu groß – bitte eine kleinere Datei wählen.";
      return;
    }
    status.textContent = `Lade „${f.name}“ hoch …`;
    await sicher(async () => {
      upload = await api("POST", "/api/uploads", f, { "X-Dateiname": encodeURIComponent(f.name) });
      status.textContent = `✓ ${upload.datei_name} (${Math.round(upload.groesse / 1024)} KB)`;
      if (!titel.value) titel.value = upload.datei_name.replace(/\.[^.]+$/, "");
    });
    if (!upload) status.textContent = "Hochladen fehlgeschlagen – bitte eine andere Datei wählen.";
    input.value = "";
  }
  datei.addEventListener("change", () => hochladen(datei));
  kamera.addEventListener("change", () => hochladen(kamera));
  const knopf = el("button", { type: "submit" }, "Speichern");
  const form = el("form", { class: "karte", onsubmit: e => {
    e.preventDefault();
    sicher(async () => {
      const abrechnung = af.lesen();
      if (!upload && !abrechnung) throw new Error("Bitte eine Datei wählen – ohne Datei geht das nur bei einer Abrechnung.");
      const r = await api("POST", "/api/dokumente", { upload_id: upload ? upload.upload_id : null, titel: titel.value,
        datum: datum.value || null, kategorie_id: kat.value || null, vertrag_id: vertrag.value || null,
        stichworte: stichworte.value, notiz: notiz.value, abrechnung });
      melden("Gespeichert.");
      location.hash = vertrag.value ? `#/vertraege/${vertrag.value}` : `#/dokumente/${r.id}`;
    }, knopf);
  } },
    el("div", { class: "ablage" },
      el("button", { type: "button", class: "zweit", onclick: () => datei.click() }, "Datei wählen"),
      el("button", { type: "button", class: "zweit", onclick: () => kamera.click() }, "Foto aufnehmen"), datei, kamera),
    status,
    el("div", { class: "felder" },
      feld("Titel", titel), feld("Datum", datum), feld("Kategorie", kat), feld("Gehört zu Vertrag", vertrag),
      feld("Abrechnung", artAuswahl), af.box,
      feld("Stichworte", stichworte, true), feld("Notiz", notiz, true)),
    el("div", { class: "werkzeuge" }, knopf, el("a", { class: "knopf zweit", href: "javascript:history.back()" }, "Abbrechen")));
  seite(nurAbrechnung ? "Neue Abrechnung" : "Dokument hochladen", form);
}

async function seiteDokument(id) {
  const d = await api("GET", `/api/dokumente/${id}`);
  const vertragOpt = await vertragOptionen();
  const titel = el("input", { value: d.titel, required: true });
  const datum = el("input", { type: "date", value: d.datum || "" });
  const kat = kategorieAuswahl(d.kategorie_id);
  const vertrag = auswahlListe(vertragOpt, d.vertrag_id, "– kein Vertrag –");
  const stichworte = el("input", { value: d.stichworte || "" });
  const notiz = el("textarea", {}, d.notiz || "");
  const artAuswahl = auswahlListe(arten.map(a => [a.id, a.name]), d.abrechnung && d.abrechnung.art_id, "– keine Abrechnung –");
  const af = artFelder(d.abrechnung, artAuswahl);
  const knopf = el("button", { type: "submit" }, "Speichern");
  const url = `/api/dokumente/${d.id}/datei`;
  // Datei nachreichen (nur bei Einträgen ohne Datei)
  const nachDatei = el("input", { type: "file", accept: "application/pdf,image/jpeg,image/png", class: "versteckt" });
  const nachKamera = el("input", { type: "file", accept: "image/jpeg,image/png", capture: "environment", class: "versteckt" });
  async function nachreichen(input, knopfEl) {
    const f = input.files[0];
    input.value = "";
    if (!f) return;
    if (f.size > 25 * 1024 * 1024) return melden(`„${f.name}“ ist zu groß (max. 25 MB).`, true);
    await sicher(async () => {
      const up = await api("POST", "/api/uploads", f, { "X-Dateiname": encodeURIComponent(f.name) });
      await api("POST", `/api/dokumente/${d.id}/datei`, { upload_id: up.upload_id });
      melden("Datei angehängt.");
      await seiteDokument(d.id);
    }, knopfEl);
  }
  const anhaengen = el("button", { type: "button", onclick: () => nachDatei.click() }, "Datei anhängen");
  const fotoKnopf = el("button", { type: "button", class: "zweit", onclick: () => nachKamera.click() }, "Foto aufnehmen");
  nachDatei.addEventListener("change", () => nachreichen(nachDatei, anhaengen));
  nachKamera.addEventListener("change", () => nachreichen(nachKamera, fotoKnopf));
  seite(d.titel,
    el("div", { class: "werkzeuge" },
      d.hat_datei ? el("a", { class: "knopf", href: url, target: "_blank", rel: "noopener" }, "Ansehen") : null,
      d.hat_datei ? el("a", { class: "knopf zweit", href: url + "?download=1" }, "Herunterladen") : null,
      d.hat_datei ? null : anhaengen, d.hat_datei ? null : fotoKnopf, nachDatei, nachKamera,
      el("button", { class: "gefahr", onclick: e => {
        if (!frageLoeschen(`Dokument „${d.titel}“`)) return;
        sicher(async () => { await api("DELETE", `/api/dokumente/${d.id}`); melden("Gelöscht."); location.hash = "#/dokumente"; }, e.target);
      } }, "Löschen")),
    el("p", { class: "leise" }, d.hat_datei
      ? `${d.datei_name} · ${Math.round((d.groesse || 0) / 1024)} KB · hochgeladen ${zeitDe(d.erstellt_am)}`
      : `Ohne Datei gespeichert · angelegt ${zeitDe(d.erstellt_am)}`),
    el("form", { class: "karte", onsubmit: e => {
      e.preventDefault();
      sicher(async () => {
        await api("PUT", `/api/dokumente/${d.id}`, { titel: titel.value, datum: datum.value || null,
          kategorie_id: kat.value || null, vertrag_id: vertrag.value || null, stichworte: stichworte.value,
          notiz: notiz.value, abrechnung: af.lesen() });
        melden("Gespeichert.");
      }, knopf);
    } },
      el("div", { class: "felder" }, feld("Titel", titel), feld("Datum", datum), feld("Kategorie", kat),
        feld("Gehört zu Vertrag", vertrag), feld("Abrechnung", artAuswahl), af.box,
        feld("Stichworte", stichworte, true), feld("Notiz", notiz, true)),
      knopf));
}

// ---------- Abrechnungen ----------
async function seiteAbrechnungen() {
  const art = auswahlListe(arten.map(a => [a.id, a.name]), seiteAbrechnungen.art, "Alle Arten");
  const jahrAktuell = new Date().getFullYear();
  const jahr = auswahlListe(Array.from({ length: 12 }, (_, i) => [jahrAktuell - i, jahrAktuell - i]),
    seiteAbrechnungen.jahr === undefined ? jahrAktuell : seiteAbrechnungen.jahr, "Alle Jahre");
  const liste = el("div", {});
  async function laden() {
    Object.assign(seiteAbrechnungen, { art: art.value, jahr: jahr.value });
    const q = new URLSearchParams({ nur_abrechnungen: "1" });
    if (art.value) q.set("art", art.value);
    let docs = await api("GET", "/api/dokumente?" + q);
    if (jahr.value) docs = docs.filter(d => String(d.abrechnung.jahr) === jahr.value);
    docs.sort((a, b) => (b.abrechnung.monat || String(b.abrechnung.jahr)).localeCompare(a.abrechnung.monat || String(a.abrechnung.jahr)));
    liste.replaceChildren(docs.length ? el("div", { class: "karte tabelle-huelle" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", {}, "Zeitraum"), el("th", {}, "Art"), el("th", {}, "Titel"), el("th", { class: "betrag" }, "Betrag"))),
      el("tbody", {}, docs.map(d => el("tr", {},
        el("td", {}, d.abrechnung.monat ? monatDe(d.abrechnung.monat) : d.abrechnung.jahr),
        el("td", {}, d.abrechnung.art),
        el("td", {}, el("a", { href: `#/dokumente/${d.id}` }, d.titel)),
        el("td", { class: `betrag ${d.abrechnung.betrag_cent < 0 ? "negativ" : ""}` }, euro(d.abrechnung.betrag_cent)))))))
      : el("p", { class: "leise" }, "Keine Abrechnungen gefunden."));
  }
  art.addEventListener("change", () => sicher(laden));
  jahr.addEventListener("change", () => sicher(laden));
  seite("Abrechnungen", el("div", { class: "werkzeuge" }, art, jahr,
    el("a", { class: "knopf", href: "#/dokumente/neu?abrechnung=1" }, "Neue Abrechnung")), liste);
  await laden();
}

// ---------- Finanzen ----------
async function seiteFinanzen() {
  const jahrAktuell = new Date().getFullYear();
  const jahr = auswahlListe(Array.from({ length: 12 }, (_, i) => [jahrAktuell - i, jahrAktuell - i]), seiteFinanzen.jahr || jahrAktuell);
  const bereich = el("div", {});
  async function laden() {
    seiteFinanzen.jahr = jahr.value;
    const d = await api("GET", `/api/finanzen?jahr=${jahr.value}`);
    const u = d.uebrig;
    const tabelle = (kopfzeile, zeilen) => el("div", { class: "tabelle-huelle" }, el("table", {},
      el("thead", {}, el("tr", {}, kopfzeile.map((k, i) => el("th", { class: i ? "betrag" : "" }, k)))),
      el("tbody", {}, zeilen)));
    const jahre = [...new Set(d.jahresvergleich.flatMap(z => Object.keys(z.jahre)))].sort();
    bereich.replaceChildren(
      el("div", { class: "raster zwei" },
        el("div", { class: "karte" }, el("h2", {}, "Fixkosten aus Verträgen"),
          el("div", { class: "zahl" }, euro(d.fixkosten.monat_cent)), el("div", { class: "leise" }, `pro Monat · ${euro(d.fixkosten.jahr_cent)} pro Jahr`),
          d.fixkosten.kategorien.length ? tabelle(["Kategorie", "pro Monat", "pro Jahr"], d.fixkosten.kategorien.map(k =>
            el("tr", {}, el("td", {}, k.kategorie), el("td", { class: "betrag" }, euro(k.monat_cent)), el("td", { class: "betrag" }, euro(k.jahr_cent)))))
            : el("p", { class: "leise" }, "Keine laufenden Verträge.")),
        el("div", { class: "karte" }, el("h2", {}, "Übrig nach Fixkosten"),
          u.letzter_monat ? [
            el("div", { class: `zahl ${u.letzter_monat_cent < 0 ? "negativ" : ""}` }, euro(u.letzter_monat_cent)),
            el("div", { class: "leise" }, `im ${monatDe(u.letzter_monat)}`),
            el("p", {}, `Durchschnitt der letzten ${u.monate_mit_daten} erfassten Monat(e): `, el("strong", {}, euro(u.schnitt12_cent))),
            el("p", { class: "leise" }, "Monate ohne Gehaltsabrechnung zählen nicht mit.")]
            : el("p", { class: "leise" }, "Noch keine Einkommens-Abrechnung erfasst."))),
      el("div", { class: "karte" }, el("h2", {}, `Einkommen ${d.jahr}`),
        tabelle(["Monat", "Netto", "Brutto"], d.einkommen_monate.map(m => el("tr", {},
          el("td", {}, monatDe(m.monat)),
          el("td", { class: "betrag" }, m.fehlt && m.netto_cent === null ? el("span", { class: "fehlt" }, "fehlt") : euro(m.netto_cent),
            m.fehlt && m.netto_cent !== null ? el("div", { class: "fehlt" }, "Gehalt fehlt") : null),
          el("td", { class: "betrag" }, euro(m.brutto_cent)))))),
      el("div", { class: "karte" }, el("h2", {}, `Jahressummen ${d.jahr}`),
        d.jahressummen.length ? tabelle(["Art", "Summe", "Brutto", "Anzahl"], d.jahressummen.map(s => el("tr", {},
          el("td", {}, s.art), el("td", { class: `betrag ${s.summe_cent < 0 ? "negativ" : ""}` }, euro(s.summe_cent)),
          el("td", { class: "betrag" }, euro(s.brutto_summe_cent)), el("td", { class: "betrag" }, s.anzahl))))
          : el("p", { class: "leise" }, "Keine Abrechnungen in diesem Jahr.")),
      el("div", { class: "karte" }, el("h2", {}, "Nachzahlungen und Guthaben im Jahresvergleich"),
        el("p", { class: "leise" }, "Plus = Geld zurück, Minus = Nachzahlung."),
        d.jahresvergleich.length ? tabelle(["Art", ...jahre], d.jahresvergleich.map(z => el("tr", {},
          el("td", {}, z.art), jahre.map(j => el("td", { class: `betrag ${z.jahre[j] < 0 ? "negativ" : z.jahre[j] > 0 ? "positiv" : ""}` },
            z.jahre[j] === undefined ? "–" : euro(z.jahre[j]))))))
          : el("p", { class: "leise" }, "Noch keine Daten.")));
  }
  jahr.addEventListener("change", () => sicher(laden));
  seite("Finanzen", el("div", { class: "werkzeuge" }, jahr), bereich);
  await laden();
}

// ---------- Einstellungen ----------
async function seiteEinstellungen() {
  const m = await api("GET", "/api/einstellungen/mail");
  const mf = {
    server: el("input", { value: m.server, placeholder: "smtp.anbieter.de" }),
    port: auswahlListe([[587, "587 (STARTTLS)"], [465, "465 (SSL/TLS)"]], m.port),
    benutzer: el("input", { value: m.benutzer, autocomplete: "off" }),
    passwort: el("input", { type: "password", autocomplete: "new-password",
      placeholder: m.passwort_gesetzt ? "unverändert lassen" : "" }),
    absender: el("input", { type: "email", value: m.absender, placeholder: "erinnerung@deine-domain.de" }),
    empfaenger: el("input", { type: "email", value: m.empfaenger }),
  };
  const mailSpeichern = el("button", { type: "submit" }, "Speichern");
  const mailTest = el("button", { type: "button", class: "zweit", onclick: () => sicher(async () => {
    await api("POST", "/api/einstellungen/mail/test");
    melden("Test-Mail verschickt. Bitte Posteingang prüfen.");
  }, mailTest) }, "Test-Mail senden");

  const katListe = el("div", {});
  function katZeichnen() {
    katListe.replaceChildren(el("ul", { class: "liste" }, kategorien.map(k => {
      const name = el("input", { value: k.name });
      return el("li", {}, el("div", { class: "inline" }, name,
        el("button", { type: "button", class: "zweit", style: "flex:0 0 auto", onclick: e => sicher(async () => {
          await api("PUT", `/api/kategorien/${k.id}`, { name: name.value }); await stammdatenLaden(); melden("Gespeichert.");
        }, e.target) }, "Umbenennen"),
        el("button", { type: "button", class: "gefahr", style: "flex:0 0 auto", onclick: e => {
          if (!frageLoeschen(`Kategorie „${k.name}“`)) return;
          sicher(async () => { await api("DELETE", `/api/kategorien/${k.id}`); await stammdatenLaden(); katZeichnen(); }, e.target);
        } }, "Löschen")));
    })));
  }
  const neueKat = el("input", { placeholder: "Neue Kategorie" });

  const artListe = el("div", {});
  function artZeichnen() {
    artListe.replaceChildren(el("div", { class: "tabelle-huelle" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Name", "Einkommen", "mit Brutto", "Zeitraum", "Betrag heißt", ""].map(t => el("th", {}, t)))),
      el("tbody", {}, arten.map(a => el("tr", {}, el("td", {}, a.name), el("td", {}, a.ist_einkommen ? "ja" : "nein"),
        el("td", {}, a.hat_brutto ? "ja" : "nein"), el("td", {}, a.zeitraum === "monat" ? "Monat" : "Jahr"),
        el("td", {}, a.betrag_bezeichnung),
        el("td", {}, el("button", { type: "button", class: "gefahr", onclick: e => {
          if (!frageLoeschen(`Abrechnungsart „${a.name}“`)) return;
          sicher(async () => { await api("DELETE", `/api/arten/${a.id}`); await stammdatenLaden(); artZeichnen(); }, e.target);
        } }, "Löschen"))))))));
  }
  const na = { name: el("input", { placeholder: "z. B. Rente" }), einkommen: el("input", { type: "checkbox" }),
    brutto: el("input", { type: "checkbox" }), zeitraum: auswahlListe([["monat", "Monat"], ["jahr", "Jahr"]], "jahr"),
    bez: el("input", { value: "Betrag" }) };

  const pwAlt = el("input", { type: "password", autocomplete: "current-password" });
  const pwNeu = el("input", { type: "password", autocomplete: "new-password", minlength: 12 });
  const pwKnopf = el("button", { type: "submit" }, "Passwort ändern");

  seite("Einstellungen",
    el("form", { class: "karte", onsubmit: e => {
      e.preventDefault();
      sicher(async () => {
        await api("PUT", "/api/einstellungen/mail", { server: mf.server.value, port: Number(mf.port.value),
          benutzer: mf.benutzer.value, passwort: mf.passwort.value, absender: mf.absender.value, empfaenger: mf.empfaenger.value });
        mf.passwort.value = "";
        mf.passwort.placeholder = "unverändert lassen";
        melden("Mail-Einstellungen gespeichert.");
      }, mailSpeichern);
    } }, el("h2", {}, "Mailversand für Erinnerungen"),
      el("div", { class: "felder" }, feld("SMTP-Server", mf.server), feld("Port", mf.port),
        feld("Benutzer", mf.benutzer), feld("Passwort", mf.passwort),
        feld("Absender", mf.absender), feld("Empfänger (deine private Adresse)", mf.empfaenger)),
      el("div", { class: "werkzeuge" }, mailSpeichern, mailTest)),
    el("div", { class: "karte" }, el("h2", {}, "Kategorien"), katListe,
      el("div", { class: "inline", style: "margin-top:10px" }, neueKat,
        el("button", { type: "button", style: "flex:0 0 auto", onclick: e => sicher(async () => {
          await api("POST", "/api/kategorien", { name: neueKat.value }); neueKat.value = ""; await stammdatenLaden(); katZeichnen();
        }, e.target) }, "Hinzufügen"))),
    el("div", { class: "karte" }, el("h2", {}, "Abrechnungsarten"), artListe,
      el("h3", {}, "Neue Art"),
      el("div", { class: "felder" }, feld("Name", na.name), feld("Zeitraum", na.zeitraum), feld("Betrag heißt", na.bez),
        el("div", { class: "feld" }, el("label", { class: "auswahl" }, na.einkommen, "ist Einkommen"),
          el("label", { class: "auswahl" }, na.brutto, "mit Brutto und Arbeitgeber"))),
      el("button", { type: "button", onclick: e => sicher(async () => {
        await api("POST", "/api/arten", { name: na.name.value, ist_einkommen: na.einkommen.checked, hat_brutto: na.brutto.checked,
          zeitraum: na.zeitraum.value, betrag_bezeichnung: na.bez.value });
        na.name.value = ""; await stammdatenLaden(); artZeichnen();
      }, e.target) }, "Art hinzufügen")),
    el("form", { class: "karte", onsubmit: e => {
      e.preventDefault();
      sicher(async () => {
        await api("POST", "/api/auth/passwort", { alt: pwAlt.value, neu: pwNeu.value });
        pwAlt.value = pwNeu.value = "";
        melden("Passwort geändert. Andere Geräte müssen sich neu anmelden.");
      }, pwKnopf);
    } }, el("h2", {}, "Passwort"), el("div", { class: "felder" }, feld("Bisheriges Passwort", pwAlt), feld("Neues Passwort (mind. 12 Zeichen)", pwNeu)), pwKnopf),
    el("div", { class: "karte" }, el("button", { class: "zweit", onclick: () => sicher(async () => {
      await api("POST", "/api/auth/abmelden"); zeigeLogin();
    }) }, "Abmelden")));
  katZeichnen();
  artZeichnen();
}

// ---------- Routing ----------
async function anzeigen() {
  const [pfad, query] = (location.hash.slice(1) || "/start").split("?");
  const teile = pfad.split("/").filter(Boolean);
  const params = new URLSearchParams(query || "");
  const aktiv = params.get("abrechnung") === "1" ? "abrechnungen" : teile[0] === "dokumente" ? "vertraege" : teile[0] || "start";
  document.querySelectorAll("#navi a").forEach(a => a.classList.toggle("aktiv", a.dataset.seite === aktiv));
  menueSetzen(false);
  await sicher(async () => {
    if (teile[0] === "vertraege" && teile[1] && teile[2] === "bearbeiten") return vertragFormular(teile[1]);
    if (teile[0] === "vertraege" && teile[1] === "neu") return vertragFormular(null, params.get("abo") === "1");
    if (teile[0] === "vertraege" && teile[1]) return seiteVertrag(teile[1]);
    if (teile[0] === "vertraege") {
      if (seiteVertraege.reiter === "dokumente") seiteVertraege.reiter = "alle";
      return seiteVertraege();
    }
    if (teile[0] === "dokumente" && teile[1] === "neu") return seiteUpload(params);
    if (teile[0] === "dokumente" && teile[1]) return seiteDokument(teile[1]);
    if (teile[0] === "dokumente") return seiteDokumente();
    if (teile[0] === "abrechnungen") return seiteAbrechnungen();
    if (teile[0] === "finanzen") return seiteFinanzen();
    if (teile[0] === "einstellungen") return seiteEinstellungen();
    return seiteStart();
  });
  window.scrollTo(0, 0);
}

async function start() {
  const s = await api("GET", "/api/auth/status");
  if (!s.angemeldet) return zeigeLogin();
  kopf.hidden = false;
  await sicher(stammdatenLaden);
  await anzeigen();
}

window.addEventListener("hashchange", () => { if (!kopf.hidden) anzeigen(); });
start().catch(e => melden(e.message, true));
