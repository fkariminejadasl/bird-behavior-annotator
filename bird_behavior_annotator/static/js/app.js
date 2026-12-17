// The page: one bird at a time, its navigator, overview and IMU window, all at
// the same moment. Read only for now; labeling comes in session 4.

import { get, upperBound } from "./api.js";
import * as T from "./timefmt.js";
import { ImuPlot } from "./imu.js";
import { Overview } from "./overview.js";
import { Navigator } from "./navigator.js";
import { MapView } from "./map.js";

const LENGTHS = [3, 5, 10, 20, 30, 60]; // s, the window length buttons
const WHEEL_LENGTHS = [1, 2, 3, 5, 10, 20, 30, 60, 120, 300, 600];
const DAY = 86400e3;
const $ = (id) => document.getElementById(id);
const fmt = (n) => Number(n).toLocaleString("en-US");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// Settings each person keeps, in this browser
const saved = JSON.parse(localStorage.getItem("bba-settings") || "{}");
const S = {
  info: null,
  bird: null,
  len: saved.len || 10,
  squeeze: saved.squeeze ?? true,
  yFixed: saved.yFixed ?? true,
  tz: saved.tz || "utc",
  ovLen: saved.ovLen || DAY,
  basemap: saved.basemap || "light",
  colorBy: saved.colorBy || "best",
  win: null, // the IMU window from the server
  cursor: null, // ms
  ovStart: 0,
  ovEnd: 1,
  playing: false,
};
let imu, overview, nav;
let map = null; // none when the data has no positions

function saveSettings() {
  const { len, squeeze, yFixed, tz, ovLen, basemap, colorBy } = S;
  localStorage.setItem("bba-settings", JSON.stringify({ len, squeeze, yFixed, tz, ovLen, basemap, colorBy }));
}

function placeKey() { return `bba-place:${S.info.source}`; }

function savePlace() {
  if (!S.bird || !S.win || !S.win.t.length) return;
  localStorage.setItem(placeKey(), JSON.stringify({ device: S.bird.device, start: S.win.start, cursor: S.cursor }));
}

function showError(e) {
  console.error(e);
  $("imu-note").innerHTML = `<span style="color:#c00">${esc(e.message || e)}</span>`;
}

// ---- The IMU window: one request at a time; the newest waiting one goes next

let busy = false;
let waiting = null;

// follow: move the overview along when the window leaves it
function goTo(start, cursor = null, follow = true) {
  waiting = { start, cursor, follow };
  if (!busy) nextRequest();
}

async function nextRequest() {
  if (!waiting) return;
  const { start, cursor, follow } = waiting;
  waiting = null;
  busy = true;
  try {
    await loadWindow(start, cursor, follow);
  } catch (e) {
    showError(e);
  }
  busy = false;
  nextRequest();
}

async function loadWindow(start, cursor, follow) {
  const w = await get("/api/window", {
    device: S.bird.device, start: Math.round(start), seconds: S.len, squeeze: S.squeeze,
  });
  if (!w.t.length && S.win && S.win.t.length && S.win.device === S.bird.device) {
    $("imu-note").textContent = "No more records that way.";
    if (S.playing) togglePlay();
    return;
  }
  S.win = w;
  S.cursor = w.t.length ? (cursor != null && cursor >= w.start && cursor < w.end ? cursor : w.start) : null;
  imu.setData(w, S.len, S.cursor);
  if (map) {
    map.setWindow(w);
    map.setCursor(positionAt(S.cursor));
  }
  $("imu-note").textContent = windowNote(w);
  if (w.t.length) {
    overview.setWindow(w.start, w.end);
    nav.setWindow(w.start, w.end);
    if (follow && (w.start < S.ovStart || w.start > S.ovEnd)) { // keep the window in view
      const len = S.ovEnd - S.ovStart;
      setOverview(w.start - 0.1 * len, w.start + 0.9 * len);
    }
  }
  showInfo();
  savePlace();
}

function windowNote(w) {
  if (!w.t.length) return "No records here.";
  const bursts = new Set(w.f).size;
  const mode = w.squeeze ? "of data, gaps squeezed" : "of clock time";
  let note = `${S.len} s ${mode}: ${T.dateTime(w.start)} to ${T.clock(w.end)} ${T.zoneName()}`;
  note += ` (${T.duration(w.end - w.start)} of clock time), ${bursts} burst${bursts > 1 ? "s" : ""}`;
  if (w.downsampled) note += "; long window: the lowest and highest value per pixel are drawn";
  return note;
}

// ---- The overview and the navigator box

let ovToken = 0;

async function setOverview(a, b) {
  const first = S.bird.first, end = S.bird.last + 50;
  const len = Math.min(b - a, end - first);
  a = Math.max(first, Math.min(a, end - len));
  S.ovStart = a;
  S.ovEnd = a + len;
  nav.setRange(S.ovStart, S.ovEnd);
  const token = ++ovToken;
  const range = { device: S.bird.device, start: Math.round(S.ovStart), end: Math.round(S.ovEnd) };
  const [ov, track] = await Promise.all([
    get("/api/overview", { ...range, points: 2000 }),
    map ? get("/api/track", range) : null,
  ]);
  if (token !== ovToken) return; // a newer one is on its way
  overview.setData(ov, S.ovStart, S.ovEnd);
  if (S.win && S.win.t.length) overview.setWindow(S.win.start, S.win.end);
  if (map) map.setTrack(track);
}

function onRange(a, b) {
  S.ovLen = b - a;
  saveSettings();
  setOverview(a, b).catch(showError);
  if (!S.win || !S.win.t.length || S.win.start < a || S.win.start > b) goTo(a, null, false);
}

async function selectBird(device, place) {
  S.bird = S.info.birds.find((b) => b.device === device);
  $("bird").value = String(device);
  const start = place ? place.start : S.bird.first;
  nav.setData(await get("/api/navigator", { device, buckets: nav.buckets() }));
  if (map) map.fitted = false; // fit the map to the new bird's track
  const len = Math.min(S.ovLen, S.bird.last + 50 - S.bird.first);
  await setOverview(start - 0.1 * len, start + 0.9 * len);
  goTo(start, place ? place.cursor : null);
}

// ---- The info panel: the moment at the cursor

function chip(label) {
  if (label == null) return "&ndash;";
  const c = S.info.classes;
  return `<span class="chip" style="background:${c.colors[label] || "#ccc"}">${esc(c.names[label] ?? label)}</span>`;
}

// Where the bird was at time t: at the record at or before t, [lon, lat]
function positionAt(t) {
  const w = S.win;
  if (!w || !w.lat || t == null) return null;
  const i = Math.max(0, upperBound(w.t, t) - 1);
  return w.lat[i] == null ? null : [w.lon[i], w.lat[i]];
}

function labelAt(list, t) {
  return (list || []).find((iv) => iv.t_start <= t && t < iv.t_end);
}

let infoShown = 0;

function showInfo() {
  infoShown = performance.now();
  const b = S.bird, w = S.win;
  const rows = [["Bird", `<b>${b.device}</b>: ${fmt(b.records)} records, ${fmt(b.fixes)} fixes`]];
  if (w && w.t.length && S.cursor != null) {
    const t = S.cursor;
    const i = Math.max(0, upperBound(w.t, t) - 1);
    const fix = (w.fixes || []).find((f) => f.t === w.f[i]);
    rows.push(["Cursor", `${T.dateTime(t, 2)} ${T.zoneName()}`]);
    if (fix) {
      const parts = [`at ${T.clock(fix.t)}`];
      parts.push(fix.speed != null ? `speed ${fix.speed.toFixed(2)} m/s` : "no speed");
      parts.push(fix.alt != null ? `altitude ${Math.round(fix.alt)} m` : "no altitude");
      const pos = fix.lat != null && !(fix.lat === 0 && fix.lon === 0);
      parts.push(pos ? `${fix.lat.toFixed(5)}, ${fix.lon.toFixed(5)}` : "no position");
      rows.push(["Fix", parts.join(" &middot; ")]);
    }
    const where = positionAt(t);
    if (where) rows.push(["Position", `${where[1].toFixed(6)}, ${where[0].toFixed(6)} <span class="muted">(between fixes)</span>`]);
    rows.push(["annotation", "&ndash; <span class='muted'>(labeling comes in session 4)</span>"]);
    rows.push(["GT", chip(labelAt(w.gt, t)?.label)]);
    const p = labelAt(w.pred, t);
    rows.push(["pred", p ? `${chip(p.label)} confidence ${p.confidence?.toFixed(2) ?? "?"}` : chip(null)]);
  } else {
    rows.push(["", "No records here."]);
  }
  $("info").innerHTML = `<table>${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>`;
}

// ---- Keys, buttons, play

async function half(forward) {
  const w = S.win;
  if (!w || !w.t.length) return;
  if (forward) {
    const i = w.x.findIndex((v) => v >= S.len / 2);
    goTo(i > 0 ? w.t[i] : w.end);
  } else {
    const r = await get("/api/seek_back", {
      device: S.bird.device, t: w.start, seconds: S.len / 2, squeeze: S.squeeze,
    });
    if (r.t < w.start) goTo(r.t);
  }
}

async function burst(forward) {
  const w = S.win;
  if (!w || !w.t.length) return;
  const r = await get("/api/burst", { device: S.bird.device, t: w.start, forward });
  if (r.t != null) goTo(r.t);
}

function setLength(len) {
  S.len = len;
  saveSettings();
  markButtons();
  if (S.win && S.win.t.length) goTo(S.win.start, S.cursor);
}

let lastWheel = 0;

function onWheel(direction) {
  const now = performance.now();
  if (now - lastWheel < 150 || !direction) return;
  lastWheel = now;
  const i = WHEEL_LENGTHS.findIndex((v) => v >= S.len);
  const k = i < 0 ? WHEEL_LENGTHS.length - 1 : i;
  const j = direction > 0 ? (WHEEL_LENGTHS[k] > S.len ? k : k + 1) : k - 1;
  if (j >= 0 && j < WHEEL_LENGTHS.length) setLength(WHEEL_LENGTHS[j]);
}

let lastFrame = 0;

function togglePlay() {
  S.playing = !S.playing;
  $("play").innerHTML = S.playing ? "&#10074;&#10074; Pause" : "&#9654; Play";
  $("play").classList.toggle("on", S.playing);
  if (S.playing) {
    lastFrame = performance.now();
    setTimeout(frame, 30);
  }
}

// Play: the cursor moves at clock speed; at the end of the window, the next
function frame() {
  if (!S.playing) return;
  const now = performance.now();
  const dt = (now - lastFrame) / 1000;
  lastFrame = now;
  const w = S.win;
  if (w && w.t.length && !busy && !waiting) {
    const xd = (imu.cursorX ?? 0) + dt;
    if (xd >= imu.lastX()) {
      goTo(w.end);
    } else {
      imu.setCursorX(xd);
      S.cursor = imu.timeAt(xd);
      if (map) map.setCursor(positionAt(S.cursor));
      if (now - infoShown > 200) showInfo();
    }
  }
  setTimeout(frame, 30);
}

function group(id, onPick) {
  for (const b of $(id).querySelectorAll("button")) b.addEventListener("click", () => onPick(b.dataset.v));
}

function markButtons() {
  for (const b of $("len").querySelectorAll("button")) b.classList.toggle("on", Number(b.dataset.v) === S.len);
  $("len-input").value = S.len;
  const on = { gaps: S.squeeze ? "squeeze" : "real", yaxis: S.yFixed ? "fixed" : "auto", tz: S.tz };
  for (const [id, v] of Object.entries(on)) {
    for (const b of $(id).querySelectorAll("button")) b.classList.toggle("on", b.dataset.v === v);
  }
}

function setupControls() {
  for (const len of LENGTHS) {
    const b = document.createElement("button");
    b.textContent = `${len} s`;
    b.dataset.v = len;
    b.addEventListener("click", () => setLength(len));
    $("len").appendChild(b);
  }
  $("len-input").addEventListener("change", (e) => {
    const v = parseFloat(e.target.value);
    if (v > 0) setLength(Math.min(v, 3600));
  });
  group("gaps", (v) => {
    S.squeeze = v === "squeeze";
    saveSettings();
    markButtons();
    if (S.win && S.win.t.length) goTo(S.win.start, S.cursor);
  });
  group("yaxis", (v) => {
    S.yFixed = v === "fixed";
    saveSettings();
    markButtons();
    imu.setY(S.yFixed);
  });
  group("tz", (v) => {
    S.tz = v;
    T.setZone(v);
    saveSettings();
    markButtons();
    imu.redraw();
    overview.make();
    if (S.win && S.win.t.length) overview.setWindow(S.win.start, S.win.end);
    nav.draw();
    showInfo();
    if (S.win) $("imu-note").textContent = windowNote(S.win);
  });
  $("play").addEventListener("click", (e) => { togglePlay(); e.target.blur(); });
  $("bird").addEventListener("change", (e) => { selectBird(Number(e.target.value)).catch(showError); e.target.blur(); });
  document.addEventListener("keydown", (e) => {
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const forward = e.key === "ArrowRight";
      (e.shiftKey ? burst(forward) : half(forward)).catch(showError);
    } else if (e.key === " ") {
      e.preventDefault();
      togglePlay();
    }
  });
  let resizing = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizing);
    resizing = setTimeout(async () => {
      imu.resize();
      overview.resize();
      if (map) map.resize();
      nav.setData(await get("/api/navigator", { device: S.bird.device, buckets: nav.buckets() }));
    }, 200);
  });
}

function makeMap() {
  if (!S.info.positions) {
    $("map").textContent = "No positions in this data, so no map.";
    return null;
  }
  try {
    return new MapView($("map"), S.info.classes, {
      onJump: (t) => goTo(t, t),
      onHover: (t) => get("/api/burst_labels", { device: S.bird.device, t }),
      onSettings: (key, value) => { S[key] = value; saveSettings(); },
      basemap: S.basemap,
      colorBy: S.colorBy,
    });
  } catch (e) {
    console.error(e);
    $("map").textContent = `The map cannot start here (${e.message}). It needs WebGL in the browser.`;
    return null;
  }
}

async function init() {
  T.setZone(S.tz);
  S.info = await get("/api/info");
  document.title = `${S.info.name} - Bird behavior annotator`;
  $("dataset").textContent = S.info.name;
  $("bird").innerHTML = S.info.birds
    .map((b) => `<option value="${b.device}">${b.device} (${fmt(b.records)} records)</option>`)
    .join("");
  imu = new ImuPlot($("imu"), S.info.classes, {
    onCursor: (t) => {
      S.cursor = t;
      if (map) map.setCursor(positionAt(t));
      showInfo();
      savePlace();
    },
    onWheel,
  });
  imu.setY(S.yFixed, S.info.y_range);
  overview = new Overview({ onSeek: (t) => goTo(t), altitude: S.info.altitude });
  nav = new Navigator($("navigator"), S.info.classes.colors, { onRange });
  map = makeMap();
  setupControls();
  markButtons();
  const place = JSON.parse(localStorage.getItem(placeKey()) || "null");
  const known = place && S.info.birds.some((b) => b.device === place.device);
  await selectBird(known ? place.device : S.info.birds[0].device, known ? place : null);
  imu.resize(); // the layout is settled now
  // For the tests: http://127.0.0.1:8050/?selftest presses keys and checks
  window.bba = { state: () => S, busy: () => busy || waiting != null, goTo, selectBird, imu, overview, nav, map };
  if (location.search.includes("selftest")) import("./selftest.js").then((m) => m.selftest(window.bba));
}

init().catch(showError);
