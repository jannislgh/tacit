/* Tacit – Oberfläche (Onboarding + Hauptfenster) */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const api = () => window.pywebview.api;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const icon = (name) => `<svg><use href="#i-${name}"/></svg>`;

let S = null;               // Zustand aus Python
let view = null;            // "onboarding" | "main"
let page = "home";
let obStep = 0;
let capture = { state: "idle" };
let calibIndex = 0;
let practiceTarget = null;
let meterValues = [];
let EN = {};                // Englische Texte (Schluessel = deutscher Text)
let LANG = "de";

/* Übersetzen: t("Deutscher Text", {name: wert}) */
function t(s, v) {
  let out = LANG === "en" && EN[s] != null ? EN[s] : s;
  if (v) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
  return out;
}

function applyStatic() {
  document.documentElement.lang = LANG;
  $$("[data-t]").forEach((el) => {
    if (!el.dataset.de) el.dataset.de = el.textContent;
    el.textContent = t(el.dataset.de);
  });
}

async function setLanguage(l) {
  if (l === LANG) return;
  S.settings = await api().set_setting("language", l);
  LANG = l;
  applyStatic();
  if (view === "onboarding") goStep(obStep);
  else { renderPage(); updateStatus(); }
}

function langSwitch() {
  return `<div class="segmented lang-switch">${[["de", "Deutsch"], ["en", "English"]].map(([k, v]) =>
    `<button data-lang="${k}" class="${k === LANG ? "on" : ""}">${v}</button>`).join("")}</div>`;
}

document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-lang]");
  if (b) setLanguage(b.dataset.lang);
});

const PRACTICE = [
  "Hello, how are you today?",
  "See you tomorrow morning.",
  "Thank you very much.",
  "What time is it?",
  "I really like this idea.",
  "Let's meet at the office.",
];

/* ================================================================ Start */
window.addEventListener("pywebviewready", async () => {
  try { EN = await (await fetch("en.json")).json(); } catch (e) { EN = {}; }
  S = await api().init();
  LANG = S.settings.language === "en" ? "en" : "de";
  applyStatic();
  document.documentElement.classList.toggle("glass", !!S.glass);
  calibIndex = firstOpenSentence();
  if (S.settings.onboarding_done) showMain("home");
  else showOnboarding(0);
});

window.onAppEvent = (kind, data) => {
  if (!S) return;
  if (kind === "status") { S.status = data; updateStatus(); }
  else if (kind === "quality") updateQuality(data);
  else if (kind === "capture") onCapture(data);
  else if (kind === "history") { S.history = data; if (view === "main" && page === "home") renderHistory(); }
  else if (kind === "training") { S.status.training = data; updateTraining(); }
  else if (kind === "settings") { S.settings = data; if (view === "main" && ["ai", "settings"].includes(page)) renderPage(); }
  else if (kind === "window" && data.visible === false) leavePage();
};

/* ================================================================ Allgemeine Bausteine */
function hotkeyLabel() { return t(S.hotkey_labels[S.settings.hotkey] || "rechte ⌥ Wahltaste"); }
function hotkeyKey() { return { right_option: "⌥", right_command: "⌘", fn: "fn" }[S.settings.hotkey] || "⌥"; }

function stopStreams() {
  $$("img[data-stream]").forEach((img) => { img.src = "data:,"; img.remove(); });
  $$(".camera").forEach((cam) => cam.classList.remove("live"));
}

/* Die Kamera ist nie dauerhaft an:
   auto=true  → Vorschau nur während einer Aufnahme (Üben, Persönliches Modell)
   auto=false → Vorschau nur nach Klick auf „Kamera-Vorschau“ (Kamera-Check, Tipps) */
function cameraBlock(auto = false) {
  const off = auto
    ? `${icon("camera")}<div>${t("Die Kamera geht nur während der Aufnahme an")}</div>`
    : `${icon("camera")}<button class="btn" data-cam-on>${t("Kamera-Vorschau einschalten")}</button>`;
  return `<div class="camera" id="cam" data-auto="${auto ? 1 : 0}">
      <div class="placeholder"><div class="cam-off">${off}</div><div class="cam-starting"><span class="spinner"></span> ${t("Kamera startet …")}</div></div>
      <div class="guide" id="guide"></div>
      <div class="rec-badge">${t("Aufnahme")}</div>
      ${auto ? "" : `<button class="btn cam-stop" data-cam-off>${t("Vorschau aus")}</button>`}
    </div>`;
}

function attachStream() {
  const cam = $("#cam");
  if (!cam || $("img[data-stream]", cam)) return;
  const img = document.createElement("img");
  img.dataset.stream = "";
  img.alt = "";
  img.src = `${S.base}/camera.mjpg`;
  cam.insertBefore(img, $(".guide", cam));
  cam.classList.add("live");
}

document.addEventListener("click", (e) => {
  if (e.target.closest("[data-cam-on]")) attachStream();
  else if (e.target.closest("[data-cam-off]")) stopStreams();
});

function checklist() {
  const items = [
    ["face", "Gesicht erkannt"],
    ["light", "Gutes Licht"],
    ["dist", "Richtiger Abstand"],
    ["center", "Gesicht in der Mitte"],
    ["roll", "Kopf gerade"],
  ];
  return `<div class="checklist">${items.map(([k, label]) => `
      <div class="check" id="chk-${k}"><span class="mark">${icon("check")}</span><span>${t(label)}</span><span class="hint"></span></div>`).join("")}
    </div>`;
}

function meter(n = 24) {
  return `<div class="meter" id="meter">${"<i></i>".repeat(n)}</div>`;
}

function recorder(idleLabel, idleSub) {
  return `<div class="recorder">
      <button class="rec-btn" id="rec-btn" title="${t("Aufnahme starten/stoppen")}">${icon("tacit")}</button>
      <div><div class="label" id="rec-label">${idleLabel}</div>
      <div class="sub" id="rec-sub">${idleSub || t("Klicken oder <kbd>{k}</kbd> halten", { k: hotkeyKey() })}</div></div>
    </div>`;
}

function bindRecorder(mode, payloadFn) {
  const btn = $("#rec-btn");
  if (!btn) return;
  btn.onclick = async () => {
    const r = await api().capture_toggle(mode, payloadFn ? payloadFn() : null);
    if (r === "busy") flashSub(t("Gerade beschäftigt – einen Moment …"));
  };
}

function flashSub(text) {
  const sub = $("#rec-sub");
  if (sub) sub.textContent = text;
}

function setCaptureMode(mode, payload) { api().set_capture_mode(mode, payload || null); }

function leavePage() {
  stopStreams();
  api().coach(false);
  setCaptureMode(null);
  if (capture.state === "recording" || capture.state === "warming") api().capture_cancel();
}

/* ================================================================ Live-Feedback */
function updateQuality(q) {
  const set = (k, ok, hint) => {
    const el = $(`#chk-${k}`);
    if (!el) return;
    el.classList.toggle("ok", ok === true);
    el.classList.toggle("bad", ok === false);
    $(".mark", el).innerHTML = ok === false ? icon("excl") : icon("check");
    $(".hint", el).textContent = hint ? t(hint) : "";
  };
  const face = !!q.face;
  set("face", face, face ? "" : "Schau in die Kamera");
  set("light", q.brightness >= 55, q.brightness < 55 ? "Mehr Licht aufs Gesicht" : "");
  if (face) {
    set("dist", q.size >= 0.2 && q.size <= 0.65, q.size < 0.2 ? "Etwas näher ran" : q.size > 0.65 ? "Etwas weiter weg" : "");
    set("center", q.offset <= 0.22, q.offset > 0.22 ? "Mehr in die Mitte" : "");
    set("roll", q.roll <= 14, q.roll > 14 ? "Kopf gerade halten" : "");
  } else {
    ["dist", "center", "roll"].forEach((k) => set(k, null, ""));
  }
  const guide = $("#guide");
  if (guide) guide.classList.toggle("ok", !!q.ok);

  const m = $("#meter");
  if (m) {
    const bars = $$("i", m);
    meterValues.push(Math.max(0.08, q.level || 0));
    meterValues = meterValues.slice(-bars.length);
    m.classList.toggle("live", (q.level || 0) > 0.02);
    const offset = bars.length - meterValues.length;
    bars.forEach((b, i) => {
      const v = i >= offset ? meterValues[i - offset] : 0.08;
      b.style.height = `${Math.round(Math.max(8, v * 100))}%`;
    });
  }
  const art = $("#articulation");
  if (art) {
    const a = q.articulation;
    if (a == null) art.innerHTML = `<span class="pill">${t("Sprich ein paar Wörter stumm")}</span>`;
    else if (a < 0.35) art.innerHTML = `<span class="pill warn">${t("Mund weiter öffnen")}</span>`;
    else if (a < 0.6) art.innerHTML = `<span class="pill">${t("Gut – noch etwas deutlicher")}</span>`;
    else art.innerHTML = `<span class="pill ok">${t("Sehr deutlich – perfekt")}</span>`;
  }
  if (q.seconds != null && capture.state === "recording") {
    const sub = $("#rec-sub");
    if (sub) sub.textContent = t("{s} s – zum Beenden klicken oder Taste loslassen", { s: q.seconds.toFixed(1) });
  }
}

/* ================================================================ Aufnahme-Ereignisse */
function onCapture(c) {
  capture = c;
  const btn = $("#rec-btn"), label = $("#rec-label"), sub = $("#rec-sub");
  const cam = $("#cam");
  if (cam) {
    cam.classList.toggle("recording", c.state === "recording");
    // Auf Aufnahme-Seiten die Vorschau nur zeigen, solange aufgenommen wird
    if (cam.dataset.auto === "1" && c.mode !== "dictate") {
      if (c.state === "warming" || c.state === "recording") attachStream();
      else stopStreams();
    }
  }
  if (btn) {
    btn.classList.toggle("recording", c.state === "recording" || c.state === "warming");
    btn.classList.toggle("busy", c.state === "processing");
  }
  if (c.mode === "dictate") return; // Diktat zeigt das Overlay

  if (label) {
    if (c.state === "warming") { label.textContent = t("Kamera startet …"); sub.textContent = t("Einen Moment"); }
    else if (c.state === "recording") { label.textContent = t("Ich lese mit …"); sub.textContent = t("Sprich jetzt stumm – zum Beenden klicken"); }
    else if (c.state === "processing") { label.innerHTML = `<span class="spinner"></span> ${t("Erkenne …")}`; sub.textContent = t("Das dauert ein, zwei Sekunden"); }
    else if (c.state === "error" || c.state === "cancelled") { label.textContent = c.message || t("Abgebrochen"); sub.innerHTML = t("Nochmal: klicken oder <kbd>{k}</kbd> halten", { k: hotkeyKey() }); }
    else if (c.state === "done") { label.textContent = t("Nochmal aufnehmen"); sub.innerHTML = t("Klicken oder <kbd>{k}</kbd> halten", { k: hotkeyKey() }); }
  }
  if (c.state !== "done") return;

  if (c.mode === "practice") {
    const res = $("#result");
    if (!res) return;
    let verdict = "";
    if (c.score != null) {
      const pct = Math.round(c.score * 100);
      verdict = pct >= 80 ? `<span class="pill ok">${t("{p} % getroffen – super!", { p: pct })}</span>`
        : pct >= 50 ? `<span class="pill">${t("{p} % getroffen – schon gut", { p: pct })}</span>`
        : `<span class="pill warn">${t("{p} % getroffen – sprich langsamer und deutlicher", { p: pct })}</span>`;
    }
    res.innerHTML = `<div style="display:flex;justify-content:space-between;gap:10px;align-items:start">
        <div class="t selectable">${esc(c.text)}</div>${verdict}</div>
        <div class="r">${t("Roh erkannt:")} ${esc(c.raw)}</div>`;
    res.classList.add("show");
  } else if (c.mode === "calib") {
    S.calibration = c.calibration;
    calibIndex = nextOpenSentence(c.index);
    renderCalibration(t("Erkannt: „{x}“", { x: c.raw.toLowerCase() }));
  }
}

/* ================================================================ Status */
function updateStatus() {
  const st = S.status;
  const chip = $("#side-status");
  if (chip) {
    let cls = "ok", text = "Bereit";
    if (st.engine === "loading") { cls = "busy"; text = "Modell lädt …"; }
    else if (st.engine === "error") { cls = "err"; text = "Fehler beim Laden"; }
    else if (!st.hotkey_active) { cls = "warn"; text = "Tastenkürzel inaktiv"; }
    chip.innerHTML = `<span class="dot ${cls}"></span><span>${t(text)}</span>`;
  }
  if (view === "onboarding" && obStep === 1) renderPermissionRows();
  if (view === "onboarding" && obStep === 6) renderAiState();
  if (view === "main" && page === "home") renderHomeStatus();
  if (view === "main" && page === "ai") renderAiState();
  if (view === "main" && page === "settings") renderPermissionRows();
  updateTraining();
}

/* ================================================================ Onboarding */
const OB_STEPS = ["welcome", "permissions", "camera", "technique", "practice", "personalize", "ai", "done"];

function showOnboarding(step) {
  view = "onboarding";
  $("#main").classList.add("hidden");
  $("#onboarding").classList.remove("hidden");
  goStep(step);
}

function goStep(step) {
  leavePage();
  obStep = Math.max(0, Math.min(OB_STEPS.length - 1, step));
  const name = OB_STEPS[obStep];
  $("#ob-dots").innerHTML = OB_STEPS.map((_, i) => `<i class="${i === obStep ? "on" : ""}"></i>`).join("");
  $("#ob-back").style.visibility = obStep === 0 ? "hidden" : "visible";
  $("#ob-skip").classList.toggle("hidden", !["permissions", "personalize", "ai", "practice"].includes(name));
  $("#ob-next").textContent = t(name === "welcome" ? "Los geht’s" : name === "done" ? "Fertig" : "Weiter");
  $("#ob-next").disabled = false;
  const body = $("#ob-body");
  body.innerHTML = `<div class="ob-step">${OB[name]()}</div>`;
  body.scrollTop = 0;
  (OB_BIND[name] || (() => {}))();
}

$("#ob-back").onclick = () => goStep(obStep - 1);
$("#ob-skip").onclick = () => goStep(obStep + 1);
$("#ob-next").onclick = async () => {
  if (OB_STEPS[obStep] === "done") {
    await api().finish_onboarding();
    S.settings.onboarding_done = true;
    showMain("home");
  } else goStep(obStep + 1);
};

const OB = {
  welcome: () => `
    <div class="welcome">
      <div class="lang-corner">${langSwitch()}</div>
      <img class="app-icon" src="icon.png" alt="">
      <h1>${t("Tippen, ohne zu sprechen.")}</h1>
      <p class="lead">${t("Tacit schaut dir über die Kamera auf die Lippen und schreibt, was du stumm sagst – direkt in jede App. Alles läuft lokal auf deinem Mac.")}</p>
      <div class="features">
        <div class="feature">${icon("keyboard")}<b>${t("Taste halten, stumm sprechen")}</b><span>${t("{k} halten, Lippen bewegen, loslassen – der Text steht da.", { k: esc(hotkeyLabel()) })}</span></div>
        <div class="feature">${icon("person")}<b>${t("Lernt dich kennen")}</b><span>${t("Lies ein paar Sätze vor, und das Modell passt sich an deine Lippen an.")}</span></div>
        <div class="feature">${icon("lock")}<b>${t("Privat")}</b><span>${t("Kein Bild und kein Text verlässt deinen Mac.")}</span></div>
      </div>
    </div>`,

  permissions: () => `
    <h1>${t("Ein paar Berechtigungen")}</h1>
    <p class="lead">${t("macOS fragt einmal nach. Du kannst sie später jederzeit in den Systemeinstellungen ändern.")}</p>
    <div class="group" id="perm-rows"></div>
    <div class="notice hidden" id="perm-restart">${icon("excl")}<div>${t("Tastenkürzel brauchen nach dem Erlauben manchmal einen Neustart der App.")}
      <button class="btn link" onclick="api().relaunch()">${t("Jetzt neu starten")}</button></div></div>`,

  camera: () => `
    <h1>${t("Kamera einrichten")}</h1>
    <p class="lead">${t("Setz dich so hin, dass alle Punkte grün werden. Gutes Licht von vorne macht den größten Unterschied.")}</p>
    <div class="two-col">${cameraBlock()}<div>${checklist()}
      <div class="notice">${icon("bulb")}<div>${t("Am besten: Gesicht frontal, Licht von vorne (z. B. Fenster hinter dem Bildschirm), etwa eine Armlänge Abstand.")}</div></div></div></div>`,

  technique: () => `
    <h1>${t("So sprichst du richtig")}</h1>
    <p class="lead">${t("Probier es aus: Zähl stumm von eins bis zehn und beobachte die Anzeige.")}</p>
    <div class="two-col">
      <div>${cameraBlock()}
        <div style="margin-top:14px">${meter()}</div>
        <div style="margin-top:10px;text-align:center" id="articulation"></div></div>
      <div class="tips" style="grid-template-columns:1fr">${tipsHtml(true)}</div>
    </div>`,

  practice: () => {
    practiceTarget = practiceTarget || PRACTICE[0];
    return `
    <h1>${t("Probier’s aus")}</h1>
    <p class="lead">${t("Sprich den Satz stumm. Du kannst klicken oder {k} halten.", { k: esc(hotkeyLabel()) })}</p>
    <div class="sentence-card"><div class="n">${t("Sprich stumm")}</div><div class="s" id="practice-target">${esc(practiceTarget)}</div>
      <button class="btn link" id="practice-next">${t("Anderer Satz")}</button></div>
    <div class="two-col">${cameraBlock(true)}<div>${recorder(t("Aufnahme starten"))}<div class="result" id="result"></div>
      <div class="notice">${icon("globe")}<div>${t("Das Modell versteht im Moment nur <b>Englisch</b>.")}</div></div></div></div>`;
  },

  personalize: () => `
    <h1>${t("Bring ihm deine Lippen bei")}</h1>
    <p class="lead">${t("Lies 12 kurze Sätze stumm vor. Danach lernt das Modell etwa zwei Minuten lang, wie <i>du</i> sprichst. Optional – du kannst das auch später machen.")}</p>
    <div id="calib"></div>`,

  ai: () => `
    <h1>${t("KI-Korrektur")}</h1>
    <p class="lead">${t("Ein sehr kleines Sprachmodell (LFM 2.5 von Liquid AI, 1,2 Mrd. Parameter) räumt den erkannten Text auf. Es läuft lokal und braucht kaum Rechenleistung.")}</p>
    ${aiExplainer()}
    <div class="group" style="margin-top:18px"><div class="row" id="ai-row"></div></div>`,

  done: () => `
    <div class="welcome">
      <img class="app-icon" src="icon.png" alt="">
      <h1>${t("Alles bereit.")}</h1>
      <p class="lead">${t("Tacit läuft jetzt in der Menüleiste oben rechts. Klick in ein Textfeld in irgendeiner App und probier es aus.")}</p>
      <div class="group" style="text-align:left;max-width:460px;margin:0 auto">
        <div class="row"><kbd>${hotkeyKey()}</kbd><div class="grow">${t("Rechte Taste <b>halten</b>, sprechen, loslassen")}</div></div>
        <div class="row"><kbd>${hotkeyKey()}</kbd><div class="grow">${t("Kurz <b>tippen</b>: freihändig, nochmal tippen zum Beenden")}</div></div>
        <div class="row"><kbd>esc</kbd><div class="grow">${t("Aufnahme abbrechen")}</div></div>
      </div>
    </div>`,
};

const OB_BIND = {
  permissions: () => renderPermissionRows(),
  camera: () => api().coach(true),
  technique: () => api().coach(true),
  practice: () => bindPractice(),
  personalize: () => bindCalibration(),
  ai: () => renderAiState(),
};

/* ================================================================ Berechtigungen */
function renderPermissionRows() {
  const box = $("#perm-rows");
  if (!box) return;
  const p = S.status.permissions;
  const rows = [
    ["camera", "camera", "#34c759", "Kamera", "Damit Tacit deine Lippen sehen kann. Nur während du sprichst."],
    ["accessibility", "keyboard", "#0a84ff", "Bedienungshilfen", "Um den Text an der Cursorposition einzufügen."],
    ["input", "hand", "#af52de", "Eingabeüberwachung", "Damit {k} überall als Tastenkürzel funktioniert."],
  ];
  box.innerHTML = rows.map(([k, ic, color, title, sub]) => {
    const ok = p[k] === "granted";
    return `<div class="row"><div class="icon" style="background:${color}">${icon(ic)}</div>
      <div class="grow"><div>${t(title)}</div><div class="sub">${t(sub, { k: hotkeyLabel() })}</div></div>
      ${ok ? `<span class="pill ok">${t("Erlaubt")}</span>` : `<button class="btn primary" data-perm="${k}">${t("Erlauben …")}</button>`}</div>`;
  }).join("");
  $$("[data-perm]", box).forEach((b) => (b.onclick = async () => {
    S.status = await api().request_permission(b.dataset.perm);
    renderPermissionRows();
  }));
  const restart = $("#perm-restart");
  if (restart) restart.classList.toggle("hidden", !(p.input === "granted" && !S.status.hotkey_active));
}

// Berechtigungen regelmaessig neu pruefen, solange die Liste sichtbar ist
setInterval(async () => {
  if (!S || !$("#perm-rows")) return;
  S.status = await api().refresh_status();
  renderPermissionRows();
}, 2500);

/* ================================================================ Üben */
function bindPractice() {
  api().coach(true);
  const payload = () => ({ target: practiceTarget });
  setCaptureMode("practice", payload());
  bindRecorder("practice", payload);
  const next = $("#practice-next");
  if (next) next.onclick = () => {
    practiceTarget = PRACTICE[(PRACTICE.indexOf(practiceTarget) + 1) % PRACTICE.length];
    $("#practice-target").textContent = practiceTarget;
    $("#result").classList.remove("show");
    setCaptureMode("practice", payload());
  };
}

/* ================================================================ Personalisierung */
function firstOpenSentence() {
  const rec = S.calibration.recorded;
  const i = S.calibration.sentences.findIndex((_, k) => !(String(k) in rec));
  return i < 0 ? 0 : i;
}
function nextOpenSentence(from) {
  const n = S.calibration.sentences.length, rec = S.calibration.recorded;
  for (let k = 1; k <= n; k++) {
    const i = (from + k) % n;
    if (!(String(i) in rec)) return i;
  }
  return Math.min(from + 1, n - 1);
}

function bindCalibration() {
  api().coach(true);
  renderCalibration();
}

function calibCardHtml(heardMsg) {
  const cal = S.calibration, n = cal.sentences.length;
  const done = String(calibIndex) in cal.recorded;
  const heard = heardMsg || (done ? t("Schon aufgenommen – erkannt: „{x}“", { x: cal.recorded[calibIndex].toLowerCase() }) : "");
  return `<div class="n">${t("Satz {i} von {n} · {c} aufgenommen", { i: calibIndex + 1, n, c: cal.count })}</div>
      <div class="s">${esc(cal.sentences[calibIndex])}</div>
      <div class="heard">${esc(heard)}</div>
      <div class="sentence-grid">${cal.sentences.map((_, i) => `<button title="${t("Satz {i}", { i: i + 1 })}" data-i="${i}" class="${String(i) in cal.recorded ? "done" : ""} ${i === calibIndex ? "cur" : ""}"></button>`).join("")}</div>`;
}

function renderCalibration(heardMsg) {
  const box = $("#calib");
  if (!box) return;
  if (!$("#calib-card", box)) {
    // Gerüst nur einmal bauen, damit die Kameravorschau nicht neu startet
    box.innerHTML = `
      <div class="sentence-card" id="calib-card"></div>
      <div class="two-col">${cameraBlock(true)}
        <div>${recorder(t("Satz aufnehmen"), t("Sprich ruhig und deutlich, wie du es später auch tust"))}
          <div class="group" style="margin-top:18px"><div class="row" style="flex-direction:column;align-items:stretch;gap:10px" id="train-box"></div></div>
        </div>
      </div>`;
    bindRecorder("calib", () => ({ index: calibIndex }));
  }
  const card = $("#calib-card", box);
  card.innerHTML = calibCardHtml(heardMsg);
  $$(".sentence-grid button", card).forEach((b) => (b.onclick = () => { calibIndex = +b.dataset.i; renderCalibration(); }));
  const label = $("#rec-label");
  if (label && capture.state !== "processing") label.textContent = t(String(calibIndex) in S.calibration.recorded ? "Neu aufnehmen" : "Satz aufnehmen");
  setCaptureMode("calib", { index: calibIndex });
  updateTraining();
}

function updateTraining() {
  const box = $("#train-box");
  if (!box || !S) return;
  const cal = S.calibration, tr = S.status.training, p = S.status.personal;
  if (tr && tr.running) {
    box.innerHTML = `<div style="display:flex;justify-content:space-between"><b>${t("Training läuft")}</b><span class="sub">${Math.round(tr.progress * 100)} %</span></div>
      <div class="progress"><div style="width:${tr.progress * 100}%"></div></div><div class="sub">${esc(tr.message)}</div>`;
    return;
  }
  let res = "";
  if (tr && tr.result) {
    const b = Math.round(tr.result.before * 100), a = Math.round(tr.result.after * 100);
    res = tr.result.kept
      ? `<span class="pill ok">${t("Aktiv")}</span><div class="sub">${t("Fehlerquote bei Testsätzen: {b} % → {a} %", { b, a })}</div>`
      : `<span class="pill warn">${t("Nicht übernommen")}</span><div class="sub">${t("Es wurde nicht besser ({b} % → {a} %). Nimm mehr Sätze auf oder sprich deutlicher und versuch es nochmal.", { b, a })}</div>`;
  } else if (tr && tr.error) {
    res = `<span class="pill err">${t("Fehler")}</span><div class="sub">${esc(tr.error)}</div>`;
  } else if (p.exists) {
    res = `<span class="pill ok">${t(p.active ? "Persönliches Modell aktiv" : "Persönliches Modell vorhanden")}</span>`;
  }
  const can = cal.count >= 6 && S.status.engine === "ready";
  box.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
      <div><b>${t("Training")}</b><div class="sub">${cal.count < 6 ? t("Noch {r} Sätze bis zum Training (besser alle {n})", { r: 6 - cal.count, n: cal.sentences.length }) : t("Dauert etwa zwei Minuten")}</div></div>
      <button class="btn primary" id="train-btn" ${can ? "" : "disabled"}>${t(p.exists ? "Neu trainieren" : "Training starten")}</button></div>${res}`;
  $("#train-btn").onclick = () => api().train();
}

/* ================================================================ KI-Korrektur */
function aiExplainer() {
  return `<div class="tips">
    <div class="tip">${icon("mouth")}<div><b>${t("Lippen-Doppelgänger")}</b><span>${t("p, b und m sehen gleich aus. Die KI wählt das passende Wort: „send be“ → „send me“.")}</span></div></div>
    <div class="tip">${icon("text")}<div><b>${t("Satzzeichen")}</b><span>${t("Großschreibung, Kommas, Fragezeichen.")}</span></div></div>
    <div class="tip">${icon("person")}<div><b>${t("Lernt von dir")}</b><span>${t("Nutzt deine typischen Verwechslungen aus dem Training.")}</span></div></div>
    <div class="tip">${icon("lock")}<div><b>${t("Erfindet nichts")}</b><span>${t("Sie tauscht nur Wörter, die auf den Lippen gleich aussehen.")}</span></div></div>
  </div>`;
}

function renderAiState() {
  const row = $("#ai-row");
  if (!row) return;
  const l = S.status.llm, on = S.settings.llm_enabled;
  let pill = "";
  if (on) {
    pill = { ready: `<span class="pill ok">${t("Bereit")}</span>`, downloading: `<span class="pill"><span class="spinner"></span> ${t("Lädt herunter")}</span>`,
      loading: `<span class="pill"><span class="spinner"></span> ${t("Startet")}</span>`, error: `<span class="pill err">${t("Fehler")}</span>`, off: "" }[l.state] || "";
  }
  row.innerHTML = `<div class="icon" style="background:linear-gradient(160deg,#5e5ce6,#bf5af2)">${icon("sparkles")}</div>
    <div class="grow"><div>${t("KI-Korrektur verwenden")}</div><div class="sub">${on && l.message && l.state !== "ready" ? esc(l.message) : t("Einmalig ca. 660 MB Download")}</div></div>
    ${pill}<label class="switch"><input type="checkbox" id="llm-toggle" ${on ? "checked" : ""}><span></span></label>`;
  $("#llm-toggle").onchange = async (e) => { S.settings = await api().set_setting("llm_enabled", e.target.checked); renderAiState(); };
}

/* ================================================================ Tipps */
function tipsHtml(short) {
  const tips = [
    ["globe", "Englisch sprechen", "Das Modell wurde mit englischen Videos trainiert."],
    ["mouth", "Deutlich artikulieren", "Mund ruhig etwas weiter öffnen als sonst – wie bei jemandem, der von den Lippen liest."],
    ["turtle", "Etwas langsamer", "Normales Tempo geht, minimal langsamer hilft spürbar."],
    ["text", "Ganze Sätze", "2–10 Sekunden am Stück funktionieren am besten. Einzelne Wörter sind schwerer."],
    ["sun", "Licht von vorne", "Das Gesicht sollte hell und gleichmäßig beleuchtet sein, kein Gegenlicht."],
    ["camera", "Frontal zur Kamera", "Kopf gerade, Mund nicht verdecken – auch nicht mit der Hand."],
  ];
  return tips.slice(0, short ? 4 : tips.length).map(([ic, title, s]) => `<div class="tip">${icon(ic)}<div><b>${t(title)}</b><span>${t(s)}</span></div></div>`).join("");
}

/* ================================================================ Hauptfenster */
function showMain(p) {
  view = "main";
  $("#onboarding").classList.add("hidden");
  $("#main").classList.remove("hidden");
  $$(".nav").forEach((b) => (b.onclick = () => go(b.dataset.page)));
  go(p);
  updateStatus();
}

function go(p) {
  leavePage();
  page = p;
  $$(".nav").forEach((b) => b.classList.toggle("active", b.dataset.page === p));
  renderPage();
}

function renderPage() {
  stopStreams();
  const el = $("#page");
  el.innerHTML = PAGES[page]();
  $("#content").scrollTop = 0;
  (PAGE_BIND[page] || (() => {}))();
}

const PAGES = {
  home: () => `
    <h1>${t("Übersicht")}</h1><p class="lead">${t("Tacit läuft in der Menüleiste. Du kannst dieses Fenster einfach schließen.")}</p>
    <div class="hero"><div class="hero-icon">${icon("tacit")}</div>
      <div><div class="big">${t("{k} halten und stumm sprechen", { k: esc(hotkeyLabel()) })}</div>
        <div class="keys">${t("Loslassen fügt den Text ein · kurz tippen = freihändig · <kbd>esc</kbd> bricht ab")}</div></div></div>
    <div class="group-title">${t("Status")}</div><div class="group" id="home-status"></div>
    <div class="group-title" style="display:flex;justify-content:space-between;align-items:center">${t("Verlauf")}
      <button class="btn link" id="clear-history" style="font-size:12px">${t("Löschen")}</button></div>
    <div class="group" id="history"></div>`,

  practice: () => {
    practiceTarget = practiceTarget || PRACTICE[0];
    return `<h1>${t("Üben")}</h1><p class="lead">${t("Sprich den Satz stumm – hier wird nichts eingefügt, nur geprüft.")}</p>
    <div class="sentence-card"><div class="n">${t("Sprich stumm")}</div><div class="s" id="practice-target">${esc(practiceTarget)}</div>
      <button class="btn link" id="practice-next">${t("Anderer Satz")}</button></div>
    <div class="two-col">${cameraBlock(true)}<div>${recorder(t("Aufnahme starten"))}<div class="result" id="result"></div>
      <div style="margin-top:16px">${checklist()}</div></div></div>`;
  },

  training: () => `<h1>${t("Persönliches Modell")}</h1>
    <p class="lead">${t("Lies Sätze stumm vor. Das Modell lernt daraus deine Lippenbewegungen und wird nur übernommen, wenn es bei Testsätzen wirklich besser erkennt.")}</p>
    <div id="calib"></div>
    <div class="group-title">${t("Verwalten")}</div>
    <div class="group">
      <div class="row"><div class="grow">${t("Persönliches Modell verwenden")}<div class="sub">${t("Aus: wieder das Standardmodell nutzen")}</div></div>
        <label class="switch"><input type="checkbox" id="pm-toggle" ${S.settings.personal_model_enabled ? "checked" : ""}><span></span></label></div>
      <div class="row"><div class="grow">${t("Zurücksetzen")}<div class="sub">${t("Löscht Aufnahmen und persönliches Modell")}</div></div>
        <button class="btn danger" id="pm-reset">${t("Alles löschen …")}</button></div>
    </div>`,

  ai: () => `<h1>${t("KI-Korrektur")}</h1><p class="lead">${t("LFM 2.5 von Liquid AI (1,2 Mrd. Parameter, 4-Bit) korrigiert typische Lippenlese-Fehler. Läuft lokal mit MLX.")}</p>
    <div class="group"><div class="row" id="ai-row"></div>
      <div class="row"><div class="grow">${t("Aktive App berücksichtigen")}<div class="sub">${t("Der Name der App, in die du schreibst, fließt als Kontext ein")}</div></div>
        <label class="switch"><input type="checkbox" id="ctx-toggle" ${S.settings.use_app_context ? "checked" : ""}><span></span></label></div>
    </div>
    <div class="group-title">${t("Eigene Wörter")}</div>
    <div class="group"><div class="row" style="flex-direction:column;align-items:stretch">
      <div class="sub">${t("Namen und Begriffe, die du oft benutzt, durch Kommas getrennt. Die KI bevorzugt sie, wenn sie ähnlich aussehen.")}</div>
      <textarea id="vocab" placeholder="${t("z. B. Berlin, Anna, Figma")}">${esc(S.settings.vocabulary)}</textarea></div></div>
    <div class="group-title">${t("So funktioniert’s")}</div>${aiExplainer()}`,

  settings: () => {
    const acc = S.settings.accuracy;
    return `<h1>${t("Einstellungen")}</h1><p class="lead">&nbsp;</p>
    <div class="group">
      <div class="row"><div class="grow">${t("Sprache")}<div class="sub">${t("Sprache der App. Diktiert wird weiterhin auf Englisch.")}</div></div>
        ${langSwitch()}</div>
      <div class="row"><div class="grow">${t("Tastenkürzel")}<div class="sub">${t("Halten zum Sprechen, kurz tippen für freihändig")}</div></div>
        <select id="hotkey">${Object.entries(S.hotkey_labels).map(([k, v]) => `<option value="${k}" ${k === S.settings.hotkey ? "selected" : ""}>${t(v)}</option>`).join("")}</select></div>
      <div class="row"><div class="grow">${t("Genauigkeit")}<div class="sub">${t("Genauer heißt etwas langsamer")}</div></div>
        <div class="segmented" id="accuracy">${[["fast", "Schnell"], ["balanced", "Ausgewogen"], ["best", "Genau"]].map(([k, v]) => `<button data-v="${k}" class="${k === acc ? "on" : ""}">${t(v)}</button>`).join("")}</div></div>
      <div class="row"><div class="grow">${t("Kamera nach dem Sprechen anlassen")}<div class="sub">${t("Aus: Die Kamera ist nur an, solange du aufnimmst. Anlassen macht das nächste Diktat etwas schneller.")}</div></div>
        <select id="warm">${[[0, "Aus (empfohlen)"], [30, "30 Sekunden"], [60, "1 Minute"], [300, "5 Minuten"]].map(([k, v]) => `<option value="${k}" ${k === S.settings.camera_linger_seconds ? "selected" : ""}>${t(v)}</option>`).join("")}</select></div>
      <div class="row"><div class="grow">${t("Töne")}<div class="sub">${t("Kurzer Ton bei Start und Ende der Aufnahme")}</div></div>
        <label class="switch"><input type="checkbox" id="sounds" ${S.settings.sounds ? "checked" : ""}><span></span></label></div>
    </div>
    <div class="group-title">${t("Berechtigungen")}</div><div class="group" id="perm-rows"></div>
    <div class="notice hidden" id="perm-restart">${icon("excl")}<div>${t("Das Tastenkürzel wird nach dem Erlauben manchmal erst nach einem Neustart aktiv.")}
      <button class="btn link" onclick="api().relaunch()">${t("Jetzt neu starten")}</button></div></div>
    <div class="group-title">${t("Sonstiges")}</div>
    <div class="group">
      <div class="row"><div class="grow">${t("Einführung erneut zeigen")}</div><button class="btn" id="rerun">${t("Starten")}</button></div>
      <div class="row"><div class="grow">${t("Tacit beenden")}</div><button class="btn" id="quit">${t("Beenden")}</button></div>
    </div>`;
  },

  tips: () => `<h1>${t("So sprichst du richtig")}</h1><p class="lead">${t("Mit diesen Tipps erkennt Tacit deutlich mehr.")}</p>
    <div class="two-col"><div>${cameraBlock()}<div style="margin-top:14px">${meter()}</div>
      <div style="margin-top:10px;text-align:center" id="articulation"></div></div>
      <div>${checklist()}</div></div>
    <div class="tips" style="margin-top:20px">${tipsHtml(false)}</div>`,
};

const PAGE_BIND = {
  home: () => {
    renderHomeStatus();
    renderHistory();
    $("#clear-history").onclick = async () => { S.history = await api().clear_history(); renderHistory(); };
  },
  practice: () => bindPractice(),
  training: () => {
    bindCalibration();
    $("#pm-toggle").onchange = async (e) => { S.settings = await api().set_setting("personal_model_enabled", e.target.checked); };
    $("#pm-reset").onclick = async () => {
      if (!confirm(t("Alle Aufnahmen und das persönliche Modell löschen?"))) return;
      S.calibration = await api().reset_personal(true);
      calibIndex = 0;
      renderCalibration();
    };
  },
  ai: () => {
    renderAiState();
    $("#ctx-toggle").onchange = async (e) => { S.settings = await api().set_setting("use_app_context", e.target.checked); };
    let timer;
    $("#vocab").oninput = (e) => { clearTimeout(timer); timer = setTimeout(() => api().set_setting("vocabulary", e.target.value), 500); };
  },
  settings: () => {
    renderPermissionRows();
    $("#hotkey").onchange = async (e) => { S.settings = await api().set_setting("hotkey", e.target.value); };
    $$("#accuracy button").forEach((b) => (b.onclick = async () => {
      S.settings = await api().set_setting("accuracy", b.dataset.v);
      $$("#accuracy button").forEach((x) => x.classList.toggle("on", x === b));
    }));
    $("#warm").onchange = async (e) => { S.settings = await api().set_setting("camera_linger_seconds", +e.target.value); };
    $("#sounds").onchange = async (e) => { S.settings = await api().set_setting("sounds", e.target.checked); };
    $("#rerun").onclick = () => showOnboarding(0);
    $("#quit").onclick = () => api().quit();
  },
  tips: () => api().coach(true),
};

function renderHomeStatus() {
  const box = $("#home-status");
  if (!box) return;
  const st = S.status;
  const engine = st.engine === "ready" ? `<span class="pill ok">${t("Bereit")}</span>`
    : st.engine === "loading" ? `<span class="pill"><span class="spinner"></span> ${t("Lädt")}</span>` : `<span class="pill err">${t("Fehler")}</span>`;
  const hk = st.hotkey_active ? `<span class="pill ok">${t("Aktiv")}</span>` : `<button class="btn" onclick="go('settings')">${t("Einrichten …")}</button>`;
  const llm = !S.settings.llm_enabled ? `<span class="pill">${t("Aus")}</span>` : st.llm.state === "ready" ? `<span class="pill ok">${t("An")}</span>` : `<span class="pill"><span class="spinner"></span> ${esc(st.llm.message || t("Startet"))}</span>`;
  const pm = st.personal.active ? `<span class="pill ok">${t("Aktiv")}</span>` : `<button class="btn" onclick="go('training')">${t("Trainieren …")}</button>`;
  box.innerHTML = `
    <div class="row"><div class="icon" style="background:#ff6b6b">${icon("mouth")}</div><div class="grow">${t("Lippenlese-Modell")}<div class="sub">${esc(st.engine_message)}</div></div>${engine}</div>
    <div class="row"><div class="icon" style="background:#8e8e93">${icon("keyboard")}</div><div class="grow">${t("Tastenkürzel")}<div class="sub">${esc(hotkeyLabel())}</div></div>${hk}</div>
    <div class="row"><div class="icon" style="background:linear-gradient(160deg,#5e5ce6,#bf5af2)">${icon("sparkles")}</div><div class="grow">${t("KI-Korrektur")}<div class="sub">${t("LFM 2.5 · 1,2 Mrd. Parameter")}</div></div>${llm}</div>
    <div class="row"><div class="icon" style="background:#0a84ff">${icon("person")}</div><div class="grow">${t("Persönliches Modell")}<div class="sub">${t("{c} von {n} Sätzen aufgenommen", { c: S.calibration.count, n: S.calibration.sentences.length })}</div></div>${pm}</div>`;
}

function renderHistory() {
  const box = $("#history");
  if (!box) return;
  if (!S.history.length) {
    box.innerHTML = `<div class="empty">${t("Noch nichts diktiert. Klick in ein Textfeld, halte {k} und sprich stumm.", { k: esc(hotkeyLabel()) })}</div>`;
    return;
  }
  box.innerHTML = S.history.slice(0, 30).map((h, i) => {
    const d = new Date(h.time * 1000);
    const when = d.toLocaleString(LANG === "en" ? "en-GB" : "de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    return `<div class="history-item"><div class="txt"><div class="selectable">${esc(h.text)}</div>
      <div class="meta">${when}${h.app ? ` · ${esc(h.app)}` : ""}${h.raw && h.raw.toLowerCase() !== h.text.toLowerCase().replace(/[.,?!]/g, "") ? ` · ${t("roh:")} ${esc(h.raw.toLowerCase())}` : ""}</div></div>
      <button class="btn" data-copy="${i}">${t("Kopieren")}</button></div>`;
  }).join("");
  $$("[data-copy]", box).forEach((b) => (b.onclick = () => {
    api().copy(S.history[+b.dataset.copy].text);
    b.textContent = t("Kopiert");
    setTimeout(() => (b.textContent = t("Kopieren")), 1200);
  }));
}
