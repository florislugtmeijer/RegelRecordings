"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const state = {
  status: null,
  lijst: [],
  gekozen: null,
  detail: null,
  zoek: "",
  label: "",
  tab: "transcript",
  taken: [],
  gesloten: new Set(),
  promptConcept: {},  // per opname: aangepaste instructie voor de volgende samenvatting
};

// ---------- hulpfuncties ----------
async function api(pad, { method = "GET", json, body, headers = {} } = {}) {
  const opts = { method, headers: { "X-Opname": "1", ...headers } };
  if (json !== undefined) {
    opts.body = JSON.stringify(json);
    opts.headers["Content-Type"] = "application/json";
  } else if (body !== undefined) {
    opts.body = body;
  }
  const res = await fetch("/api/" + pad, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.fout || `Fout ${res.status}`);
  return data;
}

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null) e.append(kid);
  return e;
}

const fmtDatum = iso => new Date(iso).toLocaleString("nl-NL", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
const fmtDag = iso => new Date(iso).toLocaleDateString("nl-NL", { day: "numeric", month: "short" });
function fmtDuur(sec) {
  if (sec == null) return "";
  sec = Math.round(sec);
  const u = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return (u ? `${u}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
}

// Labelkleuren zoals de tags in de Finder; vast per naam.
const TAGKLEUREN = ["#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#007aff", "#af52de", "#8e8e93"];
function tagKleur(label) {
  let h = 0;
  for (const c of label.toLowerCase()) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return TAGKLEUREN[h % TAGKLEUREN.length];
}
const stip = label => el("span", { class: "stip", style: `background:${tagKleur(label)}` });

function melding(titel, tekst = "", fout = false) {
  const m = el("div", { class: "melding" + (fout ? " fout" : "") }, el("strong", {}, titel), tekst ? el("p", { class: "voetnoot" }, tekst) : null);
  $("#meldingen").prepend(m);
  setTimeout(() => m.remove(), fout ? 9000 : 3500);
}

const actief = t => t.status === "bezig" || t.status === "wacht";

// ---------- zijbalk ----------
async function laadStatus() {
  state.status = await api("status");
  tekenLabels();
}

async function laadLijst() {
  const q = new URLSearchParams({ zoek: state.zoek, label: state.label });
  state.lijst = await api("opnames?" + q);
  tekenLijst();
}

function tekenLabels() {
  $("#alle-opnames").classList.toggle("actief", !state.label);
  const labels = state.status.labels;
  $("#label-filter").replaceChildren(...(labels.length
    ? labels.map(({ label, aantal }) => el("button", {
        class: "rij" + (state.label === label ? " actief" : ""),
        onclick: () => kiesLabel(state.label === label ? "" : label),
      }, stip(label), el("span", { class: "rij-naam" }, label), el("span", { class: "aantal" }, String(aantal))))
    : [el("div", { class: "leeg-lijst voetnoot" }, "Nog geen labels.")]));
}

function kiesLabel(label) {
  state.label = label;
  tekenLabels();
  laadLijst();
}

function tekenLijst() {
  $("#aantal-alle").textContent = state.label || state.zoek ? "" : String(state.lijst.length);
  const ul = $("#lijst");
  if (!state.lijst.length) {
    ul.replaceChildren(el("li", { class: "leeg-lijst" }, state.zoek || state.label ? "Niets gevonden." : "Nog geen opnames."));
    return;
  }
  ul.replaceChildren(...state.lijst.map(m => el("li", {},
    el("button", { class: "rij opname-rij" + (m.id === state.gekozen ? " actief" : ""), onclick: () => kies(m.id) },
      el("div", { class: "naam" }, m.titel),
      el("div", { class: "sub" },
        [fmtDag(m.gemaakt), fmtDuur(m.duur)].filter(Boolean).join(" · "),
        m.labels.length ? el("span", { class: "stippen" }, m.labels.map(stip)) : null)))));
}

// ---------- detail ----------
async function kies(id) {
  state.gekozen = id;
  history.replaceState(null, "", `#${id}/${state.tab}`);
  tekenLijst();
  state.detail = await api("opnames/" + id);
  tekenDetail();
}

function vulModelKeuzes(selectW, selectS) {
  const s = state.status;
  if (selectW) {
    const geinstalleerd = s.whisper_modellen.filter(m => m.geinstalleerd);
    selectW.replaceChildren(...(geinstalleerd.length
      ? geinstalleerd.map(m => el("option", { value: m.bestand }, m.naam))
      : [el("option", { value: "" }, "Geen model: zie Instellingen")]));
    if (geinstalleerd.some(m => m.bestand === s.instellingen.whisper_model)) selectW.value = s.instellingen.whisper_model;
  }

  const claude = el("optgroup", { label: s.claude.ingelogd && s.claude.abonnement ? "Claude (abonnement)" : "Claude (koppel bij Instellingen)" },
    s.claude_modellen.map(m => el("option", { value: "claude:" + m.id }, m.naam)));
  const ollama = el("optgroup", { label: s.ollama_modellen === null ? "Lokaal (Ollama draait niet)" : "Lokaal (Ollama)" },
    (s.ollama_modellen || []).map(m => el("option", { value: "ollama:" + m }, m)));
  if (s.ollama_modellen && !s.ollama_modellen.length) ollama.append(el("option", { disabled: "" }, "Nog geen model"));
  const gpt = el("optgroup", { label: s.gpt.gekoppeld ? "GPT" : "GPT (koppel bij Instellingen)" },
    (s.gpt.modellen || []).map(m => el("option", { value: "gpt:" + m }, m)));
  if (!s.gpt.modellen?.length) gpt.append(el("option", { disabled: "" }, s.gpt.gekoppeld ? "Modellen niet bereikbaar" : "Niet gekoppeld"));
  selectS.replaceChildren(claude, gpt, ollama);
  selectS.value = `${s.instellingen.samenvat_aanbieder}:${s.instellingen.samenvat_model}`;
}

function tekenDetail() {
  const d = state.detail;
  const root = $("#detail");
  root.replaceChildren($("#detail-sjabloon").content.cloneNode(true));
  const veld = n => root.querySelector(`[data-veld="${n}"]`);
  const actie = n => root.querySelector(`[data-actie="${n}"]`);
  $("#werkbalk-titel").textContent = d.titel;
  document.title = `${d.titel} – RegelRecordings`;

  // titel en acties
  const titel = veld("titel");
  titel.value = d.titel;
  titel.addEventListener("change", () => bewaar({ titel: titel.value }));
  titel.addEventListener("keydown", e => e.key === "Enter" && titel.blur());
  veld("datum").textContent = [fmtDatum(d.gemaakt), fmtDuur(d.duur)].filter(Boolean).join(" · ");
  actie("map").onclick = () => api(`opnames/${d.id}/map`, { method: "POST" });
  actie("verwijder").onclick = verwijder;

  // labels
  veld("labels").replaceChildren(...d.labels.map(l => el("span", { class: "label" }, stip(l), l,
    el("button", { title: `Label ${l} weghalen`, onclick: () => bewaar({ labels: d.labels.filter(x => x !== l) }) }, "×"))));
  $("#label-suggesties").replaceChildren(...state.status.labels
    .filter(({ label }) => !d.labels.includes(label))
    .map(({ label }) => el("option", { value: label })));
  const nieuw = veld("nieuw-label");
  const voegToe = () => { const v = nieuw.value.trim(); if (v) bewaar({ labels: [...d.labels, v] }, true); };
  nieuw.addEventListener("keydown", e => e.key === "Enter" && voegToe());
  nieuw.addEventListener("change", () => state.status.labels.some(l => l.label === nieuw.value) && voegToe());

  // audio
  const audio = veld("audio");
  if (d.audio) audio.src = `/api/opnames/${d.id}/audio`;
  else audio.remove();

  tekenBestanden(veld("bestanden"), d);

  // tabs
  root.querySelectorAll("[data-tab]").forEach(knop => {
    knop.setAttribute("aria-selected", String(knop.dataset.tab === state.tab));
    knop.onclick = () => {
      state.tab = knop.dataset.tab;
      history.replaceState(null, "", `#${d.id}/${state.tab}`);
      tekenDetail();
    };
  });
  root.querySelectorAll("[data-paneel]").forEach(p => { p.hidden = p.dataset.paneel !== state.tab; });

  vulModelKeuzes(veld("whisper-model"), veld("samenvat-model"));
  tekenTranscript(d, veld, actie);
  tekenSamenvatting(d, veld, actie);
  tekenVoortgang();
}

// ---------- bestanden eruit slepen of bewaren ----------
const MIME = { ".txt": "text/plain", ".srt": "text/plain", ".m4a": "audio/mp4", ".webm": "audio/webm", ".wav": "audio/wav", ".mp3": "audio/mpeg" };
const fmtGrootte = b => b > 1e6 ? (b / 1e6).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(b / 1e3)) + " kB";

function tekenBestanden(box, d) {
  if (!d.bestanden.length) { box.hidden = true; return; }
  box.replaceChildren(
    ...d.bestanden.map(b => {
      const url = `/api/opnames/${d.id}/bestand/${encodeURIComponent(b.bestand)}`;
      const ext = b.naam.slice(b.naam.lastIndexOf(".")).toLowerCase();
      const a = el("a", { class: "bestand", href: url, download: b.naam, draggable: "true", title: "Sleep naar de Finder of het bureaublad, of klik om te downloaden" },
        el("span", {}, b.naam), el("small", {}, fmtGrootte(b.grootte)));
      a.insertAdjacentHTML("afterbegin", `<svg><use href="#${b.soort === "audio" ? "i-audio" : "i-doc"}"/></svg>`);
      // Chrome en Edge maken van een DownloadURL een echt bestand als je het naar de Finder sleept.
      a.addEventListener("dragstart", e => {
        e.dataTransfer.setData("DownloadURL", `${MIME[ext] || "application/octet-stream"}:${b.naam}:${location.origin}${url}`);
        e.dataTransfer.effectAllowed = "copy";
        sleepUit = true;
      });
      a.addEventListener("dragend", () => { sleepUit = false; });
      return a;
    }),
    el("button", { class: "knop", onclick: () => bewaarIn(d) }, "Bewaar in map…"));
}

async function bewaarIn(d) {
  try {
    const res = await api(`opnames/${d.id}/bewaar-in`, { method: "POST", json: { bestanden: d.bestanden.map(b => b.bestand) } });
    if (!res.geannuleerd) melding("Bewaard", `${res.bestanden.length} bestand(en) in ${res.map}`);
  } catch (e) {
    melding("Bewaren mislukt", e.message, true);
  }
}

// ---------- bestanden erin slepen ----------
let sleepUit = false;  // true als het slepen in de tool zelf begon
let sleepDiepte = 0;

function sleepDoel(target) {
  if (!state.detail) return null;
  const tekst = target.closest?.(".tekst");
  const paneel = tekst?.closest("[data-paneel]");
  return paneel ? { box: tekst, veld: paneel.dataset.paneel === "transcript" ? "transcript_tekst" : "samenvatting_tekst", wat: paneel.dataset.paneel } : null;
}

function heeftBestanden(e) {
  return !sleepUit && [...(e.dataTransfer?.types || [])].includes("Files");
}

window.addEventListener("dragenter", e => {
  if (!heeftBestanden(e)) return;
  e.preventDefault();
  sleepDiepte++;
  $("#sleep-laag").hidden = false;
});
window.addEventListener("dragover", e => {
  if (!heeftBestanden(e)) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "copy";
  const doel = sleepDoel(e.target);
  document.querySelectorAll(".tekst.doel").forEach(n => n !== doel?.box && n.classList.remove("doel"));
  doel?.box.classList.add("doel");
  $("#sleep-tekst").textContent = doel ? `Zet neer als ${doel.wat} van deze opname` : "Zet neer om te importeren als nieuwe opname";
});
window.addEventListener("dragleave", e => {
  if (!heeftBestanden(e)) return;
  if (--sleepDiepte <= 0) stopSlepen();
});
window.addEventListener("drop", async e => {
  if (!heeftBestanden(e)) return;
  e.preventDefault();
  const doel = sleepDoel(e.target);
  stopSlepen();
  const files = [...e.dataTransfer.files];
  if (doel) {
    const file = files.find(f => /\.(txt|md|srt)$/i.test(f.name));
    if (!file) return melding("Alleen tekst", "Sleep een .txt-bestand op het transcript of de samenvatting.", true);
    const huidig = state.detail[doel.veld];
    if (huidig && !confirm(`De huidige ${doel.wat} wordt vervangen door ${file.name}. Doorgaan?`)) return;
    await bewaar({ [doel.veld]: await file.text(), geimporteerd: true });
    melding(`${file.name} gekoppeld`);
  } else {
    for (const file of files) await importeer(file);
  }
});

function stopSlepen() {
  sleepDiepte = 0;
  $("#sleep-laag").hidden = true;
  document.querySelectorAll(".tekst.doel").forEach(n => n.classList.remove("doel"));
}

function tekenTranscript(d, veld, actie) {
  const knop = actie("transcriberen");
  knop.textContent = d.transcript ? "Opnieuw" : "Transcriberen";
  if (!d.audio) {
    knop.disabled = true;
    veld("whisper-model").disabled = true;
    knop.title = "Deze opname heeft geen audio";
  }
  knop.onclick = async () => {
    if (d.transcript_tekst && !confirm("Het huidige transcript wordt vervangen. Doorgaan?")) return;
    await start(`opnames/${d.id}/transcriberen`, { model: veld("whisper-model").value });
  };
  tekenTekst(veld("transcript"), d.transcript_tekst, d.audio ? "Nog geen transcript." : "Nog geen transcript. Importeer er een als .txt.");
  veld("transcript-bron").textContent = bronTekst(d.transcript);
  veld("transcript-bestand").hidden = !d.transcript_tekst;
  actie("open-transcript").onclick = () => api(`opnames/${d.id}/openen/transcript.txt`, { method: "POST" });
  bewerkKnop(actie("bewerk-transcript"), veld("transcript"), "transcript_tekst", d.transcript_tekst);
  importKnop(veld("import-transcript"), "transcript_tekst", d.transcript_tekst, "transcript");
}

function tekenSamenvatting(d, veld, actie) {
  const s = state.status;
  const knop = actie("samenvatten");
  knop.textContent = d.samenvatting ? "Opnieuw" : "Samenvatten";
  knop.disabled = !d.transcript_tekst;
  knop.title = d.transcript_tekst ? "" : "Eerst een transcript nodig";
  knop.onclick = async () => {
    const [aanbieder, ...rest] = veld("samenvat-model").value.split(":");
    if (d.samenvatting_tekst && !confirm("De huidige samenvatting wordt vervangen. Doorgaan?")) return;
    const instructie = state.promptConcept[d.id];
    await start(`opnames/${d.id}/samenvatten`, { aanbieder, model: rest.join(":"), ...(instructie ? { instructie } : {}) });
  };

  // prompt
  const ta = veld("prompt-instructie");
  ta.value = state.promptConcept[d.id] ?? s.instellingen.samenvat_instructie;
  ta.oninput = () => {
    if (ta.value === s.instellingen.samenvat_instructie) delete state.promptConcept[d.id];
    else state.promptConcept[d.id] = ta.value;
  };
  actie("prompt-herstel").onclick = () => {
    delete state.promptConcept[d.id];
    ta.value = s.instellingen.samenvat_instructie;
  };
  const woorden = s.instellingen.woordenlijst.trim();
  veld("prompt-woordenlijst").textContent = woorden
    ? `De woordenlijst uit Instellingen gaat mee: “${woorden}”`
    : "Er is geen woordenlijst ingesteld.";
  if (d.samenvatting?.prompt) {
    veld("prompt-gebruikt").hidden = false;
    veld("prompt-gebruikt-tekst").textContent = d.samenvatting.prompt;
  }
  if (state.promptConcept[d.id]) veld("prompt").open = true;

  tekenTekst(veld("samenvatting"), d.samenvatting_tekst, d.transcript_tekst ? "Nog geen samenvatting." : "Maak eerst een transcript.");
  veld("samenvatting-bron").textContent = bronTekst(d.samenvatting);
  veld("samenvatting-bestand").hidden = !d.samenvatting_tekst;
  actie("open-samenvatting").onclick = () => api(`opnames/${d.id}/openen/samenvatting.txt`, { method: "POST" });
  bewerkKnop(actie("bewerk-samenvatting"), veld("samenvatting"), "samenvatting_tekst", d.samenvatting_tekst);
  importKnop(veld("import-samenvatting"), "samenvatting_tekst", d.samenvatting_tekst, "samenvatting");
}

function bronTekst(info) {
  if (!info) return "";
  const delen = [];
  if (info.bron === "geïmporteerd") delen.push("Geïmporteerd");
  if (info.model) delen.push(info.model.replace(/^ggml-|\.bin$/g, ""));
  if (info.woordenlijst) delen.push("met woordenlijst");
  if (info.gemaakt) delen.push(fmtDatum(info.gemaakt));
  if (info.bewerkt) delen.push("bewerkt " + fmtDatum(info.bewerkt));
  return delen.join(" · ");
}

function tekenTekst(box, tekst, leeg) {
  box.classList.toggle("leeg", !tekst);
  box.textContent = tekst || leeg;
}

function bewerkKnop(knop, box, veldnaam, tekst) {
  knop.onclick = async () => {
    const ta = box.querySelector("textarea");
    if (ta) return bewaar({ [veldnaam]: ta.value });
    const invoer = el("textarea");
    invoer.value = tekst;
    box.classList.remove("leeg");
    box.replaceChildren(invoer);
    knop.textContent = "Bewaar";
    knop.classList.add("accent");
    invoer.focus();
  };
}

function importKnop(input, veldnaam, huidig, wat) {
  input.onchange = async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    if (huidig && !confirm(`De huidige ${wat} wordt vervangen door ${file.name}. Doorgaan?`)) return;
    await bewaar({ [veldnaam]: await file.text(), geimporteerd: true });
    melding(`${file.name} gekoppeld`);
  };
}

async function bewaar(wijziging, focusLabel = false) {
  try {
    state.detail = await api("opnames/" + state.detail.id, { method: "PATCH", json: wijziging });
    if ("labels" in wijziging || "titel" in wijziging) {
      await laadStatus();
      await laadLijst();
    }
    tekenDetail();
    if (focusLabel) $('[data-veld="nieuw-label"]').focus();
  } catch (e) {
    melding("Bewaren mislukt", e.message, true);
  }
}

async function verwijder() {
  if (!confirm(`“${state.detail.titel}” naar de prullenbak verplaatsen?`)) return;
  await api("opnames/" + state.detail.id, { method: "DELETE" });
  state.gekozen = null;
  state.detail = null;
  history.replaceState(null, "", "#");
  $("#werkbalk-titel").textContent = document.title = "RegelRecordings";
  $("#detail").replaceChildren(el("div", { class: "leeg-scherm" },
    el("p", {}, "Verplaatst naar de prullenbak"), el("span", {}, "Je vindt hem terug in de map .prullenbak in ~/Opnames.")));
  await laadStatus();
  await laadLijst();
}

async function start(pad, json) {
  try {
    await api(pad, { method: "POST", json });
    pollNu();
  } catch (e) {
    melding("Kon niet starten", e.message, true);
  }
}

// ---------- taken ----------
let pollTimer = null;
function pollNu() {
  clearTimeout(pollTimer);
  pollTaken();
}

async function pollTaken() {
  const vorige = new Map(state.taken.map(t => [t.id, t.status]));
  try { state.taken = await api("taken"); } catch { /* server even niet bereikbaar */ }
  let ververs = false;
  for (const t of state.taken) {
    const was = vorige.get(t.id);
    if (was && was !== t.status && !actief(t)) {
      ververs = true;
      if (t.status === "klaar") melding(t.omschrijving, "Klaar");
    }
  }
  tekenTaken();
  tekenVoortgang();
  if (state.taken.some(t => t.soort === "download" && actief(t))) {
    if ($("#assistent").open) tekenAssistent();
    if ($("#instellingen").open) tekenInstellingenDynamisch();
  }
  if (ververs) {
    await laadStatus();
    await laadLijst();
    if (state.gekozen) await kies(state.gekozen);
    if ($("#instellingen").open) tekenInstellingenDynamisch();
    if ($("#assistent").open) tekenAssistent();
  }
  pollTimer = setTimeout(pollTaken, state.taken.some(actief) ? 1000 : 5000);
}

function tekenTaken() {
  const box = $("#meldingen");
  box.querySelectorAll(".melding.taak").forEach(n => n.remove());
  for (const t of state.taken.filter(t => !state.gesloten.has(t.id) && (actief(t) || t.status === "mislukt"))) {
    const pct = t.voortgang;
    const mislukt = t.status === "mislukt";
    box.append(el("div", { class: "melding taak" + (mislukt ? " fout" : "") },
      el("button", { class: "sluit", title: "Sluiten", onclick: () => { state.gesloten.add(t.id); tekenTaken(); } }, "×"),
      el("strong", {}, mislukt ? `${t.omschrijving} mislukt` : t.omschrijving),
      el("p", { class: "voetnoot" }, mislukt ? t.fout : [t.melding, pct != null ? pct + "%" : ""].filter(Boolean).join(" · ")),
      t.status === "bezig" && pct != null ? el("div", { class: "balk" }, el("div", { style: `width:${pct}%` })) : null));
  }
}

function tekenVoortgang() {
  if (!state.detail) return;
  for (const [soort, veldnaam] of [["transcriberen", "transcript-voortgang"], ["samenvatten", "samenvatting-voortgang"]]) {
    const box = $(`[data-veld="${veldnaam}"]`);
    if (!box) continue;
    const taak = state.taken.find(t => t.opname === state.detail.id && t.soort === soort && actief(t));
    box.hidden = !taak;
    if (!taak) continue;
    box.classList.toggle("onbepaald", taak.voortgang == null);
    box.querySelector(".balk div").style.width = (taak.voortgang || 0) + "%";
    box.querySelector("span").textContent = [taak.melding, taak.voortgang != null ? taak.voortgang + "%" : ""].filter(Boolean).join(" · ");
    const knop = $(`[data-actie="${soort}"]`);
    if (knop) knop.disabled = true;
  }
}

// ---------- opnemen ----------
const rec = { recorder: null, stream: null, chunks: [], start: 0, gepauzeerd: 0, pauzeStart: 0, timer: null, ctx: null, ext: ".webm", niveaus: [] };

async function startOpname() {
  try {
    rec.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true } });
  } catch (e) {
    melding("Geen toegang tot de microfoon", "Sta de microfoon toe in je browser. " + e.message, true);
    return;
  }
  const mime = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm"].find(m => MediaRecorder.isTypeSupported(m)) || "";
  rec.ext = mime.startsWith("audio/mp4") ? ".m4a" : ".webm";
  rec.recorder = new MediaRecorder(rec.stream, mime ? { mimeType: mime, audioBitsPerSecond: 64000 } : {});
  rec.chunks = [];
  rec.niveaus = [];
  rec.recorder.ondataavailable = e => e.data.size && rec.chunks.push(e.data);
  rec.recorder.onstop = bewaarOpname;
  rec.recorder.start(1000);
  rec.start = Date.now();
  rec.gepauzeerd = 0;

  const paneel = $("#opname-paneel");
  paneel.hidden = false;
  paneel.classList.remove("gepauzeerd");
  $("#opname-titel").value = "";
  $("#knop-opnemen").disabled = true;
  $("#knop-pauze").textContent = "Pauze";
  rec.timer = setInterval(() => {
    const extra = rec.recorder.state === "paused" ? Date.now() - rec.pauzeStart : 0;
    $("#opname-tijd").textContent = fmtDuur((Date.now() - rec.start - rec.gepauzeerd - extra) / 1000);
  }, 250);
  tekenGolf();
  $("#opname-titel").focus();
}

function tekenGolf() {
  rec.ctx = new AudioContext();
  const analyser = rec.ctx.createAnalyser();
  analyser.fftSize = 1024;
  rec.ctx.createMediaStreamSource(rec.stream).connect(analyser);
  const buf = new Float32Array(analyser.fftSize);
  const canvas = $("#golf");
  const g = canvas.getContext("2d");
  const kleur = getComputedStyle(document.documentElement).getPropertyValue("--rood").trim();
  let frame = 0;
  const teken = () => {
    if (!rec.ctx) return;
    requestAnimationFrame(teken);
    if (frame++ % 3) return;
    const dpr = devicePixelRatio || 1;
    if (canvas.width !== canvas.clientWidth * dpr) {
      canvas.width = canvas.clientWidth * dpr;
      canvas.height = canvas.clientHeight * dpr;
    }
    analyser.getFloatTimeDomainData(buf);
    const rms = Math.sqrt(buf.reduce((s, x) => s + x * x, 0) / buf.length);
    if (rec.recorder.state === "recording") rec.niveaus.push(Math.min(1, rms * 6));
    const stap = 4 * dpr;
    const reeks = rec.niveaus.slice(-Math.floor(canvas.width / stap));
    g.clearRect(0, 0, canvas.width, canvas.height);
    g.fillStyle = kleur;
    reeks.forEach((n, i) => {
      const h = Math.max(2 * dpr, n * canvas.height);
      g.fillRect(canvas.width - (reeks.length - i) * stap, (canvas.height - h) / 2, 2 * dpr, h);
    });
  };
  teken();
}

function pauzeOpname() {
  const paneel = $("#opname-paneel");
  if (rec.recorder.state === "recording") {
    rec.recorder.pause();
    rec.pauzeStart = Date.now();
    $("#knop-pauze").textContent = "Hervat";
    paneel.classList.add("gepauzeerd");
  } else {
    rec.recorder.resume();
    rec.gepauzeerd += Date.now() - rec.pauzeStart;
    $("#knop-pauze").textContent = "Pauze";
    paneel.classList.remove("gepauzeerd");
  }
}

async function bewaarOpname() {
  clearInterval(rec.timer);
  rec.stream.getTracks().forEach(t => t.stop());
  rec.ctx.close();
  rec.ctx = null;
  const blob = new Blob(rec.chunks, { type: rec.recorder.mimeType });
  rec.chunks = [];
  const titel = $("#opname-titel").value;
  $("#opname-paneel").hidden = true;
  $("#knop-opnemen").disabled = false;
  await upload(blob, titel, rec.ext);
}

async function upload(blob, titel, ext) {
  try {
    const meta = await api(`opnames?${new URLSearchParams({ titel, ext })}`, {
      method: "POST", body: blob, headers: { "Content-Type": "application/octet-stream" },
    });
    state.tab = "transcript";
    await laadLijst();
    await kies(meta.id);
    pollNu();
  } catch (e) {
    melding("Bewaren mislukt", e.message, true);
  }
}

window.addEventListener("beforeunload", e => {
  if (rec.recorder && rec.recorder.state !== "inactive") {
    e.preventDefault();
    e.returnValue = "";
  }
});

// ---------- importeren ----------
async function importeer(file) {
  const ext = "." + file.name.split(".").pop().toLowerCase();
  const titel = file.name.replace(/\.[^.]+$/, "");
  if ([".txt", ".md", ".srt"].includes(ext)) {
    try {
      const meta = await api("opnames/tekst", { method: "POST", json: { titel, tekst: await file.text() } });
      await laadLijst();
      await kies(meta.id);
    } catch (e) {
      melding("Importeren mislukt", e.message, true);
    }
  } else {
    await upload(file, titel, ext);
  }
}

// ---------- instellingen ----------
function openInstellingen() {
  const i = state.status.instellingen;
  vulModelKeuzes($("#i-whisper"), $("#i-samenvat"));
  $("#i-taal").value = i.taal;
  $("#i-woordenlijst").value = i.woordenlijst;
  $("#i-auto").checked = i.auto_transcriberen;
  $("#i-herhalen").checked = i.tegen_herhalen;
  $("#i-instructie").value = i.samenvat_instructie;
  tekenInstellingenDynamisch();
  $("#instellingen").showModal();
}

function tekenInstellingenDynamisch() {
  const s = state.status;
  const c = s.claude;
  const bezig = state.taken.some(t => t.soort === "inloggen" && actief(t));
  const knop = $("#knop-claude");
  knop.disabled = bezig;
  knop.hidden = !c.cli || (c.ingelogd && c.abonnement);
  knop.textContent = c.ingelogd ? "Log in met abonnement" : "Inloggen met Claude";
  knop.onclick = () => start("claude/inloggen").then(() => setTimeout(tekenInstellingenDynamisch, 300));
  if (!c.cli) {
    $("#claude-status").textContent = "Claude Code ontbreekt";
    $("#claude-uitleg").textContent = `Installeer het in de terminal: ${c.installeren}`;
  } else if (c.ingelogd && c.abonnement) {
    $("#claude-status").textContent = "Gekoppeld via Claude Code";
    $("#claude-uitleg").textContent = "Samenvattingen tellen mee in je Claude-abonnement; je betaalt niet per token. Uitloggen doe je in Claude Code zelf.";
  } else if (c.ingelogd) {
    $("#claude-status").textContent = "Claude Code gebruikt een API-account";
    $("#claude-uitleg").textContent = "Dan betaal je per token. Log in met je Claude-abonnement om dat te voorkomen.";
  } else {
    $("#claude-status").textContent = bezig ? "Bezig met inloggen…" : "Niet ingelogd";
    $("#claude-uitleg").textContent = bezig ? "Rond het inloggen af in het browservenster dat net openging." : "Log in met je Claude-abonnement (Pro of Max).";
  }

  const g = s.gpt;
  $("#gpt-status").textContent = g.gekoppeld ? "GPT is gekoppeld" : "Niet gekoppeld";
  $("#gpt-uitleg").textContent = g.gekoppeld
    ? (g.via === "omgeving" ? "Via OPENAI_API_KEY in je terminal." : "De sleutel staat in je sleutelhanger.") + (g.modellen ? ` ${g.modellen.length} modellen beschikbaar.` : " Modellen nu niet bereikbaar.")
    : "Koppelen gaat met een API-sleutel van platform.openai.com.";
  $("#knop-gpt").textContent = g.gekoppeld ? "Beheer…" : "Koppel GPT…";
  $("#knop-gpt").onclick = () => { $("#instellingen").close(); openAssistent("gpt"); };

  $("#whisper-modellen").replaceChildren(...s.whisper_modellen.map(m => {
    const laadt = state.taken.some(t => t.soort === "download" && t.omschrijving.endsWith(m.bestand) && actief(t));
    return el("div", { class: "groep-rij" },
      el("div", {}, el("div", { class: "model-naam" }, m.naam), el("div", { class: "voetnoot" }, m.uitleg)),
      m.geinstalleerd
        ? el("span", { class: "voetnoot" }, "Geïnstalleerd")
        : el("button", {
            type: "button", class: "knop", disabled: laadt || null,
            onclick: () => start("modellen/whisper", { bestand: m.bestand }).then(tekenInstellingenDynamisch),
          }, laadt ? "Bezig…" : "Download"));
  }));

  $("#ollama-catalogus").replaceChildren(...ollamaLijst(s, tekenInstellingenDynamisch));
  $("#ollama-status").textContent = s.ollama_modellen === null
    ? "Ollama draait niet. Installeer of start de Ollama-app (ollama.com)."
    : s.ollama_modellen.length ? "Geïnstalleerd: " + s.ollama_modellen.join(", ") : "Ollama draait, maar heeft nog geen modellen.";
}

async function bewaarInstellingen() {
  const [aanbieder, ...rest] = $("#i-samenvat").value.split(":");
  await api("instellingen", { method: "POST", json: {
    whisper_model: $("#i-whisper").value,
    taal: $("#i-taal").value.trim() || "nl",
    woordenlijst: $("#i-woordenlijst").value,
    auto_transcriberen: $("#i-auto").checked,
    tegen_herhalen: $("#i-herhalen").checked,
    samenvat_aanbieder: aanbieder,
    samenvat_model: rest.join(":"),
    samenvat_instructie: $("#i-instructie").value,
  } });
  await laadStatus();
  if (state.detail) tekenDetail();
  melding("Instellingen bewaard");
}

// ---------- lokale modellen (Ollama) ----------
function ollamaLijst(s, opnieuw) {
  const draait = s.ollama_modellen !== null;
  const rij = m => {
    const taak = takenVan("download", t => t.omschrijving === `Ollama ophalen: ${m.model}`)[0];
    let rechts;
    if (m.geinstalleerd) rechts = el("span", { class: "voetnoot" }, "Geïnstalleerd");
    else if (taak) rechts = el("span", { class: "voetnoot" }, `${taak.melding || "Ophalen"}${taak.voortgang != null ? " · " + taak.voortgang + "%" : ""}`);
    else rechts = el("button", {
      class: "knop", type: "button", disabled: draait ? null : "",
      title: draait ? (m.past ? "" : "Waarschijnlijk te zwaar voor deze Mac") : "Start eerst Ollama",
      onclick: async () => {
        if (!m.past && !confirm(`${m.naam} heeft minstens ${m.geheugen} GB geheugen nodig; deze Mac heeft ${s.geheugen} GB. Toch installeren?`)) return;
        await start("modellen/ollama", { model: m.model });
        opnieuw();
      },
    }, `Installeer (${m.grootte})`);
    return el("div", { class: "groep-rij" },
      el("div", {}, el("div", { class: "model-naam" }, `${m.naam} `, el("span", { class: "voetnoot" }, `${m.maker} · ${m.model}`)),
        el("div", { class: "voetnoot" }, m.uitleg)),
      rechts);
  };
  const past = s.ollama_catalogus.filter(m => m.past);
  const zwaar = s.ollama_catalogus.filter(m => !m.past);
  return [
    el("h4", { class: "lijstkop" }, `Past op deze Mac (${s.geheugen} GB)`),
    el("div", { class: "groep" }, past.map(rij)),
    zwaar.length ? el("h4", { class: "lijstkop" }, "Voor een Mac met 32 GB of meer") : null,
    zwaar.length ? el("div", { class: "groep" }, zwaar.map(rij)) : null,
  ];
}

// ---------- assistent: stappen voor de eerste keer ----------
const STAPPEN = [
  { id: "welkom", titel: "Welkom" },
  { id: "whisper", titel: "Transcriberen", gedaan: s => s.whisper_cli && s.whisper_modellen.some(m => m.geinstalleerd) },
  { id: "ollama", titel: "Lokale modellen", gedaan: s => !!s.ollama_modellen?.length },
  { id: "claude", titel: "Claude", gedaan: s => s.claude.ingelogd && s.claude.abonnement },
  { id: "gpt", titel: "GPT", gedaan: s => s.gpt.gekoppeld },
  { id: "klaar", titel: "Klaar" },
];
let stap = 0;

function openAssistent(beginBij = "welkom") {
  stap = Math.max(0, STAPPEN.findIndex(x => x.id === beginBij));
  if (!$("#assistent").open) $("#assistent").showModal();
  tekenAssistent(true);
}

function commando(tekst) {
  return el("div", { class: "commando" }, el("code", {}, tekst),
    el("button", { class: "knop", type: "button", onclick: async ev => {
      await navigator.clipboard.writeText(tekst);
      ev.target.textContent = "Gekopieerd";
      setTimeout(() => { ev.target.textContent = "Kopieer"; }, 1500);
    } }, "Kopieer"));
}

function statusRegel(goed, tekst, letOp = false) {
  return el("p", { class: "status-regel" + (goed ? " goed" : letOp ? " let-op" : "") }, tekst);
}

function controleerKnop() {
  return el("button", { class: "knop", type: "button", onclick: async () => { await laadStatus(); tekenAssistent(); } }, "Controleer opnieuw");
}

function takenVan(soort, filter = () => true) {
  return state.taken.filter(t => t.soort === soort && actief(t) && filter(t));
}

const STAP_INHOUD = {
  welkom: () => [
    el("img", { class: "pictogram", src: "/icon.svg", alt: "" }),
    el("h2", {}, "Welkom bij RegelRecordings"),
    el("p", {}, "In een paar stappen zet je alles klaar: een model dat gesprekken uitschrijft, en een of meer modellen die samenvatten. Je kunt elke stap overslaan en later doen bij Instellingen."),
    el("ul", { class: "punten" },
      el("li", {}, "Opnemen en transcriberen gebeurt op deze Mac."),
      el("li", {}, "Samenvatten kan lokaal met Ollama, of via Claude of GPT. Bij Claude en GPT gaat het transcript naar die dienst."),
      el("li", {}, "Je opnames staan in ~/Opnames, alleen op deze Mac.")),
  ],

  whisper: s => {
    const delen = [el("h2", {}, "Transcriberen"),
      el("p", {}, "Whisper zet spraak om in tekst, helemaal op deze Mac. Je hebt minstens één model nodig. Begin met Large v3 turbo: snel en goed.")];
    if (!s.whisper_cli) {
      delen.push(statusRegel(false, "whisper.cpp of ffmpeg ontbreekt", true),
        el("p", {}, "Installeer ze in de terminal, en klik daarna op Controleer opnieuw:"),
        commando("brew install whisper-cpp ffmpeg"), controleerKnop());
      return delen;
    }
    const heeft = s.whisper_modellen.some(m => m.geinstalleerd);
    delen.push(statusRegel(heeft, heeft ? "Klaar om te transcriberen" : "Nog geen model geïnstalleerd", !heeft));
    delen.push(el("div", { class: "groep" }, s.whisper_modellen.map(m => {
      const taak = takenVan("download", t => t.omschrijving.endsWith(m.bestand))[0];
      return el("div", { class: "groep-rij" },
        el("div", {}, el("div", { class: "model-naam" }, m.naam), el("div", { class: "voetnoot" }, m.uitleg)),
        m.geinstalleerd ? el("span", { class: "voetnoot" }, "Geïnstalleerd")
          : taak ? el("span", { class: "voetnoot" }, `Downloaden… ${taak.voortgang ?? 0}%`)
          : el("button", { class: "knop", type: "button", onclick: () => start("modellen/whisper", { bestand: m.bestand }).then(tekenAssistent) }, "Download"));
    })));
    return delen;
  },

  ollama: s => {
    const delen = [el("h2", {}, "Lokale modellen"),
      el("p", {}, "Met Ollama vat je samen zonder dat er iets je Mac verlaat. Grotere modellen schrijven betere samenvattingen, maar zijn trager en hebben meer geheugen nodig. Reken op enkele minuten per gesprek: Gemma 4 12B deed op een Mac met 16 GB zo'n 6,5 minuut over een gesprek van een half uur.")];
    if (s.ollama_modellen === null) {
      delen.push(statusRegel(false, "Ollama draait niet", true),
        el("p", {}, "Download Ollama op ", el("a", { href: "https://ollama.com/download", target: "_blank", rel: "noopener" }, "ollama.com"),
          ", open de app, en klik daarna op Controleer opnieuw. Daarna kun je hieronder een model installeren."),
        controleerKnop());
    } else {
      const heeft = s.ollama_modellen.length > 0;
      delen.push(statusRegel(heeft, heeft ? "Geïnstalleerd: " + s.ollama_modellen.join(", ") : "Ollama draait; installeer een model", !heeft));
    }
    delen.push(...ollamaLijst(s, tekenAssistent));
    if (s.ollama_modellen !== null) {
      const invoer = el("input", { placeholder: "Andere modelnaam van ollama.com/library" });
      delen.push(el("div", { class: "rij-invoer" }, invoer,
        el("button", { class: "knop", type: "button", onclick: async () => {
          if (invoer.value.trim()) { await start("modellen/ollama", { model: invoer.value.trim() }); tekenAssistent(); }
        } }, "Ophalen")));
    }
    return delen;
  },

  claude: s => {
    const c = s.claude;
    const bezig = takenVan("inloggen").length > 0;
    const delen = [el("h2", {}, "Claude"),
      el("p", {}, "Claude loopt via Claude Code, met je Claude-abonnement (Pro of Max). Geen API-sleutel en geen betalen per token: samenvattingen tellen mee in de gebruikslimieten van je abonnement.")];
    const inlogKnop = tekst => el("button", { class: "knop accent", type: "button", disabled: bezig || null,
      onclick: async () => { await start("claude/inloggen"); tekenAssistent(); } }, tekst);
    if (!c.cli) {
      delen.push(statusRegel(false, "Claude Code ontbreekt", true),
        el("p", {}, "Installeer het in de terminal, en klik daarna op Controleer opnieuw:"),
        commando(c.installeren), controleerKnop());
    } else if (c.ingelogd && c.abonnement) {
      delen.push(statusRegel(true, "Gekoppeld via Claude Code, met je abonnement"));
    } else if (c.ingelogd) {
      delen.push(statusRegel(false, "Claude Code is ingelogd met een API-account; dan betaal je per token", true),
        inlogKnop("Log in met je abonnement"));
    } else {
      delen.push(statusRegel(false, bezig ? "Rond het inloggen af in je browser…" : "Niet ingelogd", bezig), inlogKnop("Inloggen met Claude"));
    }
    return delen;
  },

  gpt: s => {
    const g = s.gpt;
    const delen = [el("h2", {}, "GPT"),
      el("p", {}, "Koppel GPT om met de modellen van OpenAI samen te vatten. OpenAI kent geen inloggen voor eigen apps, dus koppelen gaat met een API-sleutel. Maak er een op ",
        el("a", { href: "https://platform.openai.com/api-keys", target: "_blank", rel: "noopener" }, "platform.openai.com"),
        ". De sleutel wordt bewaard in je sleutelhanger, niet in een bestand.")];
    if (g.gekoppeld) {
      delen.push(statusRegel(true, `Gekoppeld${g.modellen ? `: ${g.modellen.length} modellen beschikbaar` : ""}`));
      if (g.via === "sleutelhanger") {
        delen.push(el("button", { class: "knop", type: "button", onclick: async () => {
          await api("gpt/ontkoppelen", { method: "POST" }); await laadStatus(); tekenAssistent();
        } }, "Ontkoppel"));
      }
      return delen;
    }
    const invoer = el("input", { type: "password", placeholder: "sk-…", autocomplete: "off" });
    const knop = el("button", { class: "knop accent", type: "button", onclick: async () => {
      knop.disabled = true;
      knop.textContent = "Controleren…";
      try {
        await api("gpt/koppelen", { method: "POST", json: { sleutel: invoer.value } });
        await laadStatus();
      } catch (e) {
        melding("Koppelen mislukt", e.message, true);
      }
      tekenAssistent();
    } }, "Koppel");
    delen.push(statusRegel(false, "Niet gekoppeld"), el("div", { class: "rij-invoer" }, invoer, knop));
    return delen;
  },

  klaar: s => {
    const regels = [
      ["Transcriberen", STAPPEN[1].gedaan(s)],
      ["Lokale modellen (Ollama)", STAPPEN[2].gedaan(s)],
      ["Claude", STAPPEN[3].gedaan(s)],
      ["GPT", STAPPEN[4].gedaan(s)],
    ];
    const keuze = el("select", { class: "popup", id: "assistent-model" });
    vulModelKeuzes(null, keuze);
    // Staat de standaard op iets dat niet gekoppeld is, kies dan het eerste dat wel werkt.
    const werkt = { claude: s.claude.ingelogd && s.claude.abonnement, gpt: s.gpt.gekoppeld, ollama: !!s.ollama_modellen?.length };
    if (!werkt[keuze.value.split(":")[0]]) {
      const eerste = [...keuze.options].find(o => !o.disabled && werkt[o.value.split(":")[0]]);
      if (eerste) keuze.value = eerste.value;
    }
    return [
      el("h2", {}, "Klaar"),
      el("p", {}, "Dit is gekoppeld. Wat je hebt overgeslagen, regel je later bij Instellingen."),
      el("ul", { class: "samenvatting-lijst" }, regels.map(([naam, ok]) =>
        el("li", {}, el("span", { class: "vink" + (ok ? "" : " niet") }, ok ? "✓" : "–"), naam))),
      el("label", { class: "groep-rij", style: "padding:0" }, el("span", {}, "Standaardmodel voor samenvatten"), keuze),
    ];
  },
};

function tekenAssistent(focus = false) {
  const s = state.status;
  const huidig = STAPPEN[stap];
  $("#assistent-lijst").replaceChildren(...STAPPEN.map((x, i) => el("li", {
    class: [i === stap ? "nu" : "", x.gedaan?.(s) ? "gedaan" : ""].join(" "),
  }, el("span", { class: "nr" }, x.gedaan?.(s) ? "✓" : String(i + 1)), x.titel)));
  $("#assistent-inhoud").replaceChildren(...STAP_INHOUD[huidig.id](s));
  $("#assistent-terug").hidden = stap === 0;
  $("#assistent-over").hidden = !huidig.gedaan || huidig.gedaan(s);
  $("#assistent-verder").textContent = huidig.id === "klaar" ? "Begin" : "Ga door";
  if (focus) ((huidig.id === "gpt" && $("#assistent-inhoud input")) || $("#assistent-verder")).focus();
}

async function sluitAssistent() {
  const keuze = $("#assistent-model");
  const wijziging = { welkom_gezien: true };
  if (keuze?.value) {
    const [aanbieder, ...rest] = keuze.value.split(":");
    Object.assign(wijziging, { samenvat_aanbieder: aanbieder, samenvat_model: rest.join(":") });
  }
  await api("instellingen", { method: "POST", json: wijziging });
  await laadStatus();
  if (state.detail) tekenDetail();
}

$("#assistent-verder").onclick = async () => {
  if (STAPPEN[stap].id === "klaar") {
    await sluitAssistent();
    $("#assistent").close();
    return;
  }
  stap++;
  tekenAssistent(true);
};
$("#assistent-over").onclick = () => { stap++; tekenAssistent(true); };
$("#assistent-terug").onclick = () => { stap--; tekenAssistent(true); };
// Esc of wegklikken telt ook als gezien, zodat de stappen niet bij elk bezoek terugkomen.
$("#assistent").addEventListener("cancel", () => { sluitAssistent(); });
$("#knop-stappen").onclick = () => { $("#instellingen").close(); openAssistent(); };

// ---------- start ----------
$("#knop-opnemen").onclick = startOpname;
$("#knop-pauze").onclick = pauzeOpname;
$("#knop-stop").onclick = () => rec.recorder.stop();
$("#import").onchange = e => {
  const f = e.target.files[0];
  e.target.value = "";
  if (f) importeer(f);
};
$("#knop-instellingen").onclick = openInstellingen;
$("#alle-opnames").onclick = () => kiesLabel("");
$("#instellingen").addEventListener("close", () => {
  if ($("#instellingen").returnValue === "opslaan") bewaarInstellingen().catch(e => melding("Bewaren mislukt", e.message, true));
});
$("#knop-ollama-pull").onclick = async () => {
  const model = $("#i-ollama-model").value.trim();
  if (!model) return;
  await start("modellen/ollama", { model });
  $("#i-ollama-model").value = "";
};
let zoekTimer;
$("#zoek").oninput = e => {
  clearTimeout(zoekTimer);
  zoekTimer = setTimeout(() => { state.zoek = e.target.value; laadLijst(); }, 250);
};

(async () => {
  await laadStatus();
  await laadLijst();
  if (location.hash.startsWith("#stap=")) return openAssistent(location.hash.slice(6)) || pollTaken();
  const [id, tab] = location.hash.slice(1).split("/");
  if (tab === "transcript" || tab === "samenvatting") state.tab = tab;
  if (id && state.lijst.some(m => m.id === id)) await kies(id);
  pollTaken();
  if (!state.status.instellingen.welkom_gezien) openAssistent();
})();
