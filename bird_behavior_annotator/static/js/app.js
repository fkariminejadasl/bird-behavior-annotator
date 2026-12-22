// The page: one bird at a time, its navigator, overview and IMU window, all at
// the same moment, and the labeling: select records, then a label key.

import { get, lowerBound, post, upperBound } from "./api.js";
import * as T from "./timefmt.js";
import { ImuPlot } from "./imu.js";
import { Overview } from "./overview.js";
import { Navigator } from "./navigator.js";
import { MapView } from "./map.js";
import { setupHelp } from "./help.js";
import { VideoPanel } from "./video.js";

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
  snap: saved.snap || "record",
  birds: saved.birds || "one", // the map: one bird or all birds
  trailOne: saved.trailOne,
  trailAll: saved.trailAll,
  speed: saved.speed || 1, // play: 1, the IMU data at clock speed; more: clock time
  annotator: localStorage.getItem("bba-annotator"),
  sel: null, // the selection, {t0, t1} in ms
  win: null, // the IMU window from the server
  cursor: null, // ms
  ovStart: 0,
  ovEnd: 1,
  playing: false,
};
let imu, overview, nav;
let map = null; // none when the data has no positions
let video = null; // none when the dataset has no videos.csv

function saveSettings() {
  const { len, squeeze, yFixed, tz, ovLen, basemap, colorBy, snap, birds, trailOne, trailAll, speed } = S;
  localStorage.setItem("bba-settings", JSON.stringify({
    len, squeeze, yFixed, tz, ovLen, basemap, colorBy, snap, birds, trailOne, trailAll, speed,
  }));
}

function placeKey() { return `bba-place:${S.info.source}`; }

function savePlace() {
  if (!S.bird || !S.win || !S.win.t.length) return;
  localStorage.setItem(placeKey(), JSON.stringify({ device: S.bird.device, start: S.win.start, cursor: S.cursor }));
}

function showLabelError(e) {
  console.error(e);
  status(`Not saved: ${e.message || e}`, "err");
}

function showError(e) {
  console.error(e);
  $("imu-note").innerHTML = `<span style="color:#c00">${esc(e.message || e)}</span>`;
}

// ---- The IMU window: one request at a time; the newest waiting one goes next

let busy = false;
let waiting = null;

// follow: move the overview along when the window leaves it; center: start is
// the moment to put in the middle of the window, not at its left edge
function goTo(start, cursor = null, follow = true, center = false) {
  waiting = { start, cursor, follow, center };
  if (!busy) nextRequest();
}

// The IMU window with moment t in its middle, and the cursor there
function centerOn(t, follow = true) {
  goTo(t, t, follow, true);
}

async function nextRequest() {
  if (!waiting) return;
  const { start, cursor, follow, center } = waiting;
  waiting = null;
  busy = true;
  try {
    await loadWindow(start, cursor, follow, center);
  } catch (e) {
    showError(e);
  }
  busy = false;
  nextRequest();
}

async function loadWindow(start, cursor, follow, center = false) {
  const w = await get("/api/window", {
    device: S.bird.device, start: Math.round(start), seconds: S.len, squeeze: S.squeeze,
    annotator: S.annotator, center,
  });
  if (!w.t.length && S.win && S.win.t.length && S.win.device === S.bird.device) {
    $("imu-note").textContent = "No more records that way.";
    if (S.playing) togglePlay();
    return;
  }
  S.win = w;
  if (!driven()) { // fast play and video keep their own time, often between bursts
    S.cursor = w.t.length ? (cursor != null && cursor >= w.start && cursor < w.end ? cursor : w.start) : null;
  }
  imu.setData(w, S.len, inWindow(S.cursor) ? S.cursor : null);
  imu.setSelection(S.sel);
  if (map) map.setWindow(w);
  cursorMoved();
  $("imu-note").textContent = windowNote(w);
  if (w.t.length) {
    overview.setWindow(w.start, w.end);
    nav.setWindow(w.start, w.end);
    // Keep the cursor (else the window) in the overview
    const at = inWindow(S.cursor) ? S.cursor : w.start;
    if (follow && (at < S.ovStart || at > S.ovEnd)) {
      const len = S.ovEnd - S.ovStart;
      setOverview(at - 0.5 * len, at + 0.5 * len);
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
let trackToken = 0; // the newest request for the map's track

async function setOverview(a, b) {
  const first = S.bird.first, end = S.bird.last + 50;
  const len = Math.min(b - a, end - first);
  a = Math.max(first, Math.min(a, end - len));
  S.ovStart = a;
  S.ovEnd = a + len;
  nav.setRange(S.ovStart, S.ovEnd);
  const token = ++ovToken;
  const tracked = ++trackToken;
  const range = { device: S.bird.device, start: Math.round(S.ovStart), end: Math.round(S.ovEnd) };
  const [ov, track] = await Promise.all([
    get("/api/overview", { ...range, points: 2000 }),
    map ? getTrack() : null,
  ]);
  if (token !== ovToken) return; // a newer one is on its way
  overview.setData(ov, S.ovStart, S.ovEnd);
  if (S.win && S.win.t.length) overview.setWindow(S.win.start, S.win.end);
  if (map && tracked === trackToken) showTrack(track);
}

// The focus bird's fixes for the map: those of the overview, and with a trail
// of 1 h to 1 day also that much before it, so the cursor anywhere in the
// overview has its whole trail
function getTrack() {
  const ms = map.trailMs("one") || 0;
  return get("/api/track", {
    device: S.bird.device, start: Math.round(S.ovStart - ms), end: Math.round(S.ovEnd), annotator: S.annotator,
  });
}

function showTrack(track) {
  map.setTrack(track, S.bird.device, S.ovStart);
  map.setTime(S.cursor);
}

// The trail changed: the fixes before the overview may be needed
async function reloadTrack() {
  if (!map || !S.bird) return;
  const token = ++trackToken;
  const track = await getTrack();
  if (token === trackToken) showTrack(track);
}

// The navigator box moved (a..b); click: the time clicked, if it was a click
function onRange(a, b, click = null) {
  S.ovLen = b - a;
  saveSettings();
  setOverview(a, b).catch(showError);
  if (click != null) centerOn(click, false);
  else if (!S.win || !S.win.t.length || S.win.start < a || S.win.start > b) centerOn((a + b) / 2, false);
}

async function selectBird(device, place) {
  S.bird = S.info.birds.find((b) => b.device === device);
  $("bird").value = String(device);
  const start = place ? place.start : S.bird.first;
  clearSelection();
  await loadNavigator();
  if (map) map.fitted = map.mode === "all"; // one bird: fit the map to its track
  const len = Math.min(S.ovLen, S.bird.last + 50 - S.bird.first);
  await setOverview(start - 0.1 * len, start + 0.9 * len);
  goTo(start, place ? place.cursor : null);
}

// ---- The info panel: the moment at the cursor

function chip(label) {
  if (label == null) return "&ndash;";
  const c = S.info.classes;
  return `<span class="chip" style="background:${c.colors[label] || "#ccc"}">${label} ${esc(c.names[label] ?? "")}</span>`;
}

function inWindow(t) {
  const w = S.win;
  return t != null && w && w.t.length && t >= w.start && t < w.end;
}

// t is within a burst of the window: at most 0.5 s after a record, as the
// gaps are cut there
function inBurst(t) {
  const w = S.win;
  if (!inWindow(t)) return false;
  const i = upperBound(w.t, t) - 1;
  return i >= 0 && t - w.t[i] <= 500;
}

function fastPlay() {
  return S.playing && S.speed > 1;
}

// Fast play or a playing video moves the cursor in clock time
function driven() {
  return fastPlay() || (video != null && video.playing);
}

// The cursor goes to t, in clock time (fast play, video): the IMU window follows
function followTime(t, playing) {
  S.cursor = t;
  imu.setCursorX(inWindow(t) ? imu.xOf(t) : null);
  cursorMoved();
  if (performance.now() - infoShown > 200) showInfo();
  const w = S.win;
  if (w && w.t.length && !inWindow(t) && !busy && !waiting) {
    if (playing && t >= w.end) goTo(t, t); // the next data, ahead of the cursor
    else if (!playing) centerOn(t);
  }
}

// Where the bird was at time t, [lon, lat]: at the record at or before t in
// the IMU window; else between the fixes of its track
function positionAt(t) {
  const w = S.win;
  if (inWindow(t) && w.lat) {
    const i = Math.max(0, upperBound(w.t, t) - 1);
    if (w.lat[i] != null) return [w.lon[i], w.lat[i]];
  }
  return map ? map.trackPosition(t) : null;
}

// The cursor moved: the map and the video follow, with all birds at that time
function cursorMoved() {
  if (video && S.bird) video.show(S.bird.device, S.cursor);
  if (!map || S.cursor == null) return;
  map.setTime(S.cursor);
  map.setCursor(positionAt(S.cursor));
  refreshPopulation();
}

// All birds at the cursor time: one request at a time, then the newest
let popBusy = false;
let popAgain = false;

async function refreshPopulation() {
  if (!map || map.mode !== "all" || S.cursor == null) return;
  if (popBusy) {
    popAgain = true;
    return;
  }
  popBusy = true;
  try {
    const t = Math.round(S.cursor);
    const ms = map.trailMs("all");
    const start = ms == null ? Math.round(S.ovStart) : t - ms;
    map.setPopulation(await get("/api/population", { t, start, annotator: S.annotator }), S.bird.device);
  } catch (e) {
    showError(e);
  }
  popBusy = false;
  if (popAgain) {
    popAgain = false;
    refreshPopulation();
  }
}

function labelAt(list, t) {
  return (list || []).find((iv) => iv.t_start <= t && t < iv.t_end);
}

let infoShown = 0;

function showInfo() {
  infoShown = performance.now();
  const b = S.bird, w = S.win;
  const rows = [["Bird", `<b>${b.device}</b>: ${fmt(b.records)} records, ${fmt(b.fixes)} fixes`]];
  if (w && w.t.length && S.cursor != null && !inBurst(S.cursor)) {
    rows.push(["Cursor", `${T.dateTime(S.cursor, 2)} ${T.zoneName()}`]);
    const where = positionAt(S.cursor);
    if (where) rows.push(["Position", `${where[1].toFixed(6)}, ${where[0].toFixed(6)} <span class="muted">(between fixes)</span>`]);
    rows.push(["", "No records at this time: between bursts."]);
  } else if (w && w.t.length && S.cursor != null) {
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
    rows.push(["annotation", chip(labelAt(w.ann, t)?.label)]);
    rows.push(["GT", chip(labelAt(w.gt, t)?.label)]);
    const p = labelAt(w.pred, t);
    rows.push(["pred", p ? `${chip(p.label)} confidence ${p.confidence?.toFixed(2) ?? "?"}` : chip(null)]);
  } else {
    rows.push(["", "No records here."]);
  }
  $("info").innerHTML = `<table>${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>`;
}

// ---- Labeling: select records, then a label key or button

function loadNavigator() {
  return get("/api/navigator", { device: S.bird.device, buckets: nav.buckets(), annotator: S.annotator })
    .then((n) => nav.setData(n));
}

function status(text, kind = "") {
  const el = $("status");
  el.textContent = text;
  el.className = kind;
}

function setSelection(t0, t1) {
  if (S.snap === "second") {
    t0 = Math.floor(t0 / 1000) * 1000;
    t1 = Math.ceil(t1 / 1000) * 1000;
  }
  S.sel = { t0, t1 };
  imu.setSelection(S.sel);
  overview.setSelection(S.sel);
  const w = S.win;
  let n = 0;
  if (w) for (const t of w.t) if (t >= t0 && t < t1) n++;
  const inWindow = w && w.t.length && t0 >= w.start && t1 <= w.end;
  const records = inWindow && !w.downsampled ? `, ${fmt(n)} records` : "";
  status(`Selected ${T.clock(t0, 2)} to ${T.clock(t1, 2)} (${T.duration(t1 - t0)} of clock time${records}).`
    + " Press a label key, or Delete to erase.");
}

function clearSelection() {
  S.sel = null;
  if (imu) imu.setSelection(null);
  if (overview) overview.setSelection(null);
}

// A drag on the IMU plot, from display x a to b: the records it covers
function selectDisplay(a, b) {
  const w = S.win;
  if (!w || !w.t.length) return;
  const i0 = w.x.findIndex((x) => x + 0.05 > a); // the first record that ends after a
  const i1 = lowerBound(w.x, b) - 1; // the last record that starts before b
  if (i0 < 0 || i1 < i0) return;
  setSelection(w.t[i0], w.t[i1] + 50);
}

async function selectBurst(fix) {
  const b = await get("/api/burst_labels", { device: S.bird.device, t: fix });
  if (b) setSelection(b.t_start, b.t_end);
}

const VERBS = { set: "labeled", erase: "erased", copy_gt: "copied from GT", copy_pred: "copied from pred" };

async function edit(action, label = null) {
  if (!S.sel) {
    status("Select records first: drag over them in the IMU plot, or Shift+drag in the overview.", "err");
    return;
  }
  const r = await post("/api/edit", {
    annotator: S.annotator, action, device: S.bird.device,
    start: Math.round(S.sel.t0), end: Math.round(S.sel.t1), label,
  });
  clearSelection();
  const c = S.info.classes;
  const what = action === "set" ? ` ${c.names[label]}` : "";
  const n = action === "erase" ? r.n_before : r.n_records;
  status(`${fmt(n)} records ${VERBS[action]}${what}. Saved.`, "ok");
  await refreshLabels();
}

async function undo() {
  const r = await post("/api/undo", { annotator: S.annotator });
  if (!r) {
    status("Nothing to undo.", "err");
    return;
  }
  const where = `${T.dateTime(r.t_start)} to ${T.clock(r.t_end)}`;
  status(`Undone: ${r.action.replace("_", " ")}, bird ${r.device}, ${where}. Saved.`, "ok");
  if (r.device !== S.bird.device) await selectBird(r.device, { start: r.t_start });
  else await refreshLabels();
}

// After a change: the IMU window, the navigator and the map show it
async function refreshLabels() {
  if (S.win && S.win.t.length) goTo(S.win.start, S.cursor, false);
  await Promise.all([loadNavigator(), map ? setOverview(S.ovStart, S.ovEnd) : null]);
}

// ---- The annotator's name, and export

function askName(current) {
  return new Promise((resolve) => {
    const dialog = $("name-dialog"), input = $("name-input");
    dialog.hidden = false;
    input.value = current || "";
    input.focus();
    const ok = () => {
      const name = input.value.trim();
      if (!/^[A-Za-z0-9_-]{1,40}$/.test(name)) {
        $("name-error").textContent = "Letters, digits, - and _ only, at most 40.";
        return;
      }
      dialog.hidden = true;
      $("name-ok").onclick = null;
      input.onkeydown = null;
      resolve(name);
    };
    $("name-ok").onclick = ok;
    input.onkeydown = (e) => { if (e.key === "Enter") ok(); };
  });
}

function showAnnotator() {
  $("annotator").innerHTML = `Annotator: <b>${esc(S.annotator)}</b> <button id="rename">change</button>`;
  $("rename").onclick = async () => {
    S.annotator = await askName(S.annotator);
    localStorage.setItem("bba-annotator", S.annotator);
    showAnnotator();
    status(`Now labeling as ${S.annotator}, in labels_${S.annotator}.sqlite.`, "ok");
    await refreshLabels();
  };
}

function openExport() {
  $("export-dialog").hidden = false;
  $("exp-result").textContent = "";
}

async function runExport() {
  $("exp-result").textContent = "Writing ...";
  try {
    const r = await post("/api/export", {
      annotator: S.annotator,
      format: document.querySelector('input[name="exp-format"]:checked').value,
      fill_gt: $("exp-fill").checked,
      only_labeled: $("exp-only").checked,
    });
    const gt = r.gt_rows ? `, ${fmt(r.gt_rows)} from GT` : "";
    $("exp-result").innerHTML = `Written: <code>${esc(r.path)}</code><br>${fmt(r.rows)} rows`
      + ` (${r.columns} columns): ${fmt(r.annotation_rows)} with your label${gt},`
      + ` ${fmt(r.unlabeled_rows)} without (-1).`;
  } catch (e) {
    $("exp-result").textContent = `Not written: ${e.message}`;
  }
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

function showPlaying(on) {
  $("play").innerHTML = on ? "&#10074;&#10074; Pause" : "&#9654; Play";
  $("play").classList.toggle("on", on);
}

function togglePlay() {
  // A video at the cursor: it plays, and the cursor follows it
  if (!S.playing && video && video.toggle()) return;
  S.playing = !S.playing;
  showPlaying(S.playing);
  if (S.playing) {
    lastFrame = performance.now();
    setTimeout(frame, 30);
  }
}

// Play: at 1x the cursor moves through the IMU data at clock speed; at the end
// of the window, the next. Faster: the cursor moves in clock time, 60 to 3600
// times faster, for all birds on the map; the IMU window follows.
function frame() {
  if (!S.playing) return;
  const now = performance.now();
  const dt = (now - lastFrame) / 1000;
  lastFrame = now;
  const w = S.win;
  if (fastPlay() && S.cursor != null) {
    const t = S.cursor + dt * 1000 * S.speed;
    if (t > S.bird.last) {
      togglePlay();
      return;
    }
    followTime(t, true);
  } else if (w && w.t.length && !busy && !waiting) {
    const xd = (imu.cursorX ?? 0) + dt;
    if (xd >= imu.lastX()) {
      goTo(w.end);
    } else {
      imu.setCursorX(xd);
      S.cursor = imu.timeAt(xd);
      cursorMoved();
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
  const on = { gaps: S.squeeze ? "squeeze" : "real", yaxis: S.yFixed ? "fixed" : "auto", tz: S.tz, snap: S.snap };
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
  const c = S.info.classes;
  c.names.forEach((name, k) => {
    if (!name) return; // no class with this code (spoonbills start at 1)
    const b = document.createElement("button");
    b.innerHTML = `<span class="swatch" style="background:${c.colors[k]}"></span>${c.keys[k]} ${esc(name)}`;
    b.title = `Key ${c.keys[k]}: label the selection ${name}`;
    b.addEventListener("click", (e) => { edit("set", k).catch(showLabelError); e.currentTarget.blur(); });
    $("label-buttons").appendChild(b);
  });
  const action = (id, run) => $(id).addEventListener("click", (e) => { run().catch(showLabelError); e.currentTarget.blur(); });
  action("erase", () => edit("erase"));
  action("copy-gt", () => edit("copy_gt"));
  action("copy-pred", () => edit("copy_pred"));
  action("undo", undo);
  group("snap", (v) => {
    S.snap = v;
    saveSettings();
    markButtons();
    if (S.sel) setSelection(S.sel.t0, S.sel.t1);
  });
  $("export").addEventListener("click", openExport);
  $("exp-go").addEventListener("click", runExport);
  $("exp-close").addEventListener("click", () => { $("export-dialog").hidden = true; });
  $("play").addEventListener("click", (e) => { togglePlay(); e.target.blur(); });
  $("speed").value = String(S.speed);
  $("speed").addEventListener("change", (e) => {
    S.speed = Number(e.target.value);
    saveSettings();
    e.target.blur();
  });
  $("bird").addEventListener("change", (e) => { selectBird(Number(e.target.value)).catch(showError); e.target.blur(); });
  document.addEventListener("keydown", (e) => {
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)) return;
    if (!$("name-dialog").hidden) return;
    const label = c.keys.indexOf(e.key);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      undo().catch(showLabelError);
    } else if (e.ctrlKey || e.metaKey || e.altKey) {
      return; // leave the browser's own keys alone
    } else if (label >= 0 && label < c.names.length) {
      edit("set", label).catch(showLabelError);
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      edit("erase").catch(showLabelError);
    } else if (e.key === "g" || e.key === "G") {
      edit("copy_gt").catch(showLabelError);
    } else if (e.key === "p" || e.key === "P") {
      edit("copy_pred").catch(showLabelError);
    } else if (e.key === "Escape") {
      clearSelection();
      $("export-dialog").hidden = true;
      status("");
    } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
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
      await loadNavigator();
    }, 200);
  });
}

async function makeVideo() {
  const list = await get("/api/videos");
  if (!list.some((v) => v.exists)) return null;
  const panel = new VideoPanel($("video-panel"), {
    onTime: followTime,
    onState: (playing) => { if (!S.playing) showPlaying(playing); },
    onGo: (t) => centerOn(t + 1000),
  });
  panel.setVideos(list);
  return panel;
}

function makeMap() {
  if (!S.info.positions) {
    $("map").textContent = "No positions in this data, so no map.";
    return null;
  }
  try {
    return new MapView($("map"), S.info.classes, {
      onJump: (t) => goTo(t, t),
      onHover: (t, device) => get("/api/burst_labels", { device: device ?? S.bird.device, t, annotator: S.annotator }),
      onSettings: (key, value) => { S[key] = value; saveSettings(); },
      onPickBird: (device, t) => selectBird(device, { start: t, cursor: t }).catch(showError),
      onChange: () => {
        refreshPopulation();
        if (map.mode === "one") reloadTrack().catch(showError);
      },
      basemap: S.basemap,
      colorBy: S.colorBy,
      birds: S.birds,
      trailOne: S.trailOne,
      trailAll: S.trailAll,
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
      if (video && video.playing) video.video.pause(); // the click wins: the video goes there
      S.cursor = t;
      cursorMoved();
      showInfo();
      savePlace();
    },
    onWheel,
    onSelect: selectDisplay,
    onBurst: (fix) => selectBurst(fix).catch(showError),
  });
  imu.setY(S.yFixed, S.info.y_range);
  overview = new Overview({ onSeek: (t) => centerOn(t), onSelect: setSelection, altitude: S.info.altitude });
  nav = new Navigator($("navigator"), S.info.classes.colors, { onRange });
  map = makeMap();
  video = await makeVideo();
  setupControls();
  setupHelp();
  markButtons();
  if (!S.annotator && location.search.includes("selftest")) S.annotator = "selftest";
  if (!S.annotator) {
    S.annotator = await askName("");
    localStorage.setItem("bba-annotator", S.annotator);
  }
  showAnnotator();
  const place = JSON.parse(localStorage.getItem(placeKey()) || "null");
  const known = place && S.info.birds.some((b) => b.device === place.device);
  await selectBird(known ? place.device : S.info.birds[0].device, known ? place : null);
  imu.resize(); // the layout is settled now
  // For the tests: http://127.0.0.1:8050/?selftest presses keys and checks
  window.bba = {
    state: () => S, busy: () => busy || waiting != null || popBusy, goTo, centerOn, selectBird, imu, overview, nav, map, video,
    setSelection,
  };
  if (location.search.includes("selftest")) import("./selftest.js").then((m) => m.selftest(window.bba));
}

init().catch(showError);
