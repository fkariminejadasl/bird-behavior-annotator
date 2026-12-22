// The map: the bird's track, each fix coloured by the most common label of
// its burst (a dark ring: more than one label), the path of the IMU window
// record by record, and the cursor. The trail before the cursor in full
// colour, the overview's track after it faded. Hover a fix to see the labels
// of its burst; click it to go there.
//
// All birds: each bird where it was at the cursor time, coloured by the label
// of its last fix, with its trail; a bird with no fix within 30 min, but one
// in its trail: a white dot with a grey ring at its last fix (last seen).
// Click a bird to make it the focus bird.

import * as maplibregl from "../vendor/maplibre/maplibre-gl.mjs";
import * as T from "./timefmt.js";
import { lowerBound, upperBound } from "./api.js";

const OSM = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const BASEMAPS = [
  {
    // Esri World Light Gray: free, no key; data up to zoom 16, enlarged beyond.
    // (CARTO Positron, planned first, now asks for an API key.)
    id: "light", name: "Light", maxzoom: 16,
    tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"],
    attribution: "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, OpenStreetMap contributors",
  },
  {
    id: "osm", name: "OSM", maxzoom: 19,
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    attribution: OSM,
  },
  {
    id: "satellite", name: "Satellite", maxzoom: 19,
    tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
    attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics, and the GIS User Community",
  },
  {
    id: "nl", name: "NL aerial", maxzoom: 21,
    tiles: ["https://service.pdok.nl/hwh/luchtfotorgb/wmts/v1_0/Actueel_orthoHR/EPSG:3857/{z}/{x}/{y}.jpeg"],
    attribution: 'Luchtfoto &copy; <a href="https://www.beeldmateriaal.nl">Beeldmateriaal Nederland</a>, PDOK',
  },
];
const COLOR_BY = [["best", "best"], ["ann", "annotation"], ["gt", "GT"], ["pred", "pred"]];
const BIRDS = [["one", "one bird"], ["all", "all birds"]];
// The trail behind the cursor: [value, name, ms]; overview: all its time
const TRAILS = [
  ["none", "none", 0], ["1h", "1 h", 3600e3], ["6h", "6 h", 6 * 3600e3],
  ["1d", "1 day", 86400e3], ["overview", "overview", null],
];
const TRAIL_DEFAULT = { one: "overview", all: "1h" };
const NEAR_MS = 30 * 60e3; // a bird's label now: its last fix, if at most this before
const UNLABELED = "#9e9e9e";
const FADED = 0.3; // opacity of the track after the cursor
const TRACK_GAP_MS = 30 * 60e3; // the track line breaks between fixes further apart
const GAP_MS = 500; // the window path breaks at gaps between bursts

const collection = (features) => ({ type: "FeatureCollection", features });
const point = (coordinates, properties) => ({ type: "Feature", properties, geometry: { type: "Point", coordinates } });
// The labels of fix i: {ann, gt, pred}, each [label, more than one]
const labelsOf = (f, i) => ({
  ann: f.ann ? [f.ann[i], f.ann_mixed[i]] : null,
  gt: [f.gt[i], f.gt_mixed[i]],
  pred: [f.pred[i], f.pred_mixed[i]],
});
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export class MapView {
  constructor(el, classes, settings) {
    const { onJump, onHover, onSettings, onPickBird, onChange, basemap, colorBy } = settings;
    this.el = el;
    this.classes = classes;
    this.onJump = onJump; // (t): go to this fix of the focus bird
    this.onHover = onHover; // (t, device): the labels of a burst
    this.onSettings = onSettings;
    this.onPickBird = onPickBird; // (device, t): make it the focus bird
    this.onChange = onChange; // birds or trail changed: all birds to fetch again
    this.mode = settings.birds === "all" ? "all" : "one";
    this.trails = { one: settings.trailOne || TRAIL_DEFAULT.one, all: settings.trailAll || TRAIL_DEFAULT.all };
    this.time = null; // the cursor time, for the trail
    this.pop = null; // all birds at the cursor time
    this.focus = null; // the focus bird's device
    this.basemap = BASEMAPS.some((b) => b.id === basemap) ? basemap : "light";
    this.colorBy = COLOR_BY.some(([v]) => v === colorBy) ? colorBy : "best";
    this.track = null;
    this.win = null;
    this.fitted = false;
    this.data = {};
    this.cursorPos = null;
    el.innerHTML = "";

    const style = { version: 8, sources: {}, layers: [] };
    for (const b of BASEMAPS) {
      style.sources[b.id] = { type: "raster", tiles: b.tiles, tileSize: 256, maxzoom: b.maxzoom, attribution: b.attribution };
      style.layers.push({
        id: b.id, type: "raster", source: b.id,
        layout: { visibility: b.id === this.basemap ? "visible" : "none" },
      });
    }
    for (const id of ["line", "fixes", "pop-line", "pop-fixes", "pop-now", "path", "cursor"]) {
      style.sources[id] = { type: "geojson", data: collection([]) };
    }
    const one = { visibility: this.mode === "one" ? "visible" : "none" };
    const all = { visibility: this.mode === "all" ? "visible" : "none" };
    style.layers.push(
      // after the cursor: faded (past false)
      {
        id: "line", type: "line", source: "line", layout: one,
        paint: { "line-color": "#555", "line-width": 1.2, "line-opacity": ["case", ["get", "past"], 0.6, 0.2] },
      },
      {
        id: "fixes", type: "circle", source: "fixes", layout: one,
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 2.5, 12, 4.5, 16, 6.5],
          "circle-color": ["get", "color"],
          "circle-stroke-color": ["case", ["get", "mixed"], "#111", "#fff"],
          "circle-stroke-width": ["case", ["get", "mixed"], 2, 0.7],
          "circle-opacity": ["case", ["get", "past"], 1, FADED],
          "circle-stroke-opacity": ["case", ["get", "past"], 1, FADED],
        },
      },
      { id: "pop-line", type: "line", source: "pop-line", layout: all, paint: { "line-color": "#555", "line-width": 1, "line-opacity": 0.5 } },
      {
        id: "pop-fixes", type: "circle", source: "pop-fixes", layout: all,
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 2, 12, 3.5, 16, 5],
          "circle-color": ["get", "color"],
          "circle-stroke-color": ["case", ["get", "mixed"], "#111", "#fff"],
          "circle-stroke-width": ["case", ["get", "mixed"], 1.5, 0.5],
        },
      },
      {
        id: "path-casing", type: "line", source: "path",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#111", "line-width": 9 },
      },
      {
        id: "path", type: "line", source: "path",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ["get", "color"], "line-width": 6 },
      },
      {
        id: "pop-now", type: "circle", source: "pop-now", layout: all,
        // last seen (seen >= 0): white, with a grey ring
        paint: {
          "circle-radius": ["case", ["get", "focus"], 9, 6.5],
          "circle-color": ["case", [">=", ["get", "seen"], 0], "#fff", ["get", "color"]],
          "circle-stroke-color": ["case", ["get", "focus"], "#000", [">=", ["get", "seen"], 0], "#777", "#fff"],
          "circle-stroke-width": ["case", ["get", "focus"], 3, [">=", ["get", "seen"], 0], 2.5, 1.5],
        },
      },
      {
        id: "cursor", type: "circle", source: "cursor",
        paint: { "circle-radius": 7, "circle-color": "#e67e00", "circle-stroke-color": "#000", "circle-stroke-width": 2 },
      },
    );

    this.map = new maplibregl.Map({
      container: el, style, center: [5.0, 52.6], zoom: 7,
      attributionControl: { compact: true }, dragRotate: false,
    });
    this.map.touchZoomRotate.disableRotation();
    this.map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    this.map.addControl(new maplibregl.ScaleControl(), "bottom-left");
    // The sources exist once the style is loaded; the tiles may come later
    this.ready = new Promise((resolve) => {
      const ready = () => {
        if (this.isReady || !this.map.getSource("fixes")) return;
        this.isReady = true;
        for (const [id, data] of Object.entries(this.data)) this.map.getSource(id).setData(data);
        resolve();
      };
      this.map.on("styledata", ready);
      this.map.on("load", ready);
    });
    this.popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10, maxWidth: "280px" });
    this.events();
    this.controls();
  }

  set(id, data) {
    this.data[id] = data;
    if (this.isReady) this.map.getSource(id).setData(data);
  }

  count(id) {
    return this.data[id] ? this.data[id].features.length : 0;
  }

  controls() {
    const div = document.createElement("div");
    div.className = "map-controls";
    const basemaps = BASEMAPS.map((b) => `<button data-v="${b.id}">${b.name}</button>`).join("");
    const options = COLOR_BY.map(([v, name]) => `<option value="${v}">${name}</option>`).join("");
    div.innerHTML = `<span class="group basemaps">${basemaps}</span>
      <label title="Colour of each fix: the most common label of its burst. Best: your label, else GT, else pred.">Colour <select>${options}</select></label>
      <button class="fit" title="Show the whole track">Fit</button>
      <span class="group birds">${BIRDS.map(([v, name]) => `<button data-v="${v}">${name}</button>`).join("")}</span>
      <label title="How much of each bird's track to show, up to the cursor time">Trail <select class="trail">
        ${TRAILS.map(([v, name]) => `<option value="${v}">${name}</option>`).join("")}</select></label>`;
    this.el.appendChild(div);
    const mark = () => div.querySelectorAll(".basemaps button").forEach((b) => b.classList.toggle("on", b.dataset.v === this.basemap));
    div.querySelectorAll(".basemaps button").forEach((b) => b.addEventListener("click", () => {
      this.setBasemap(b.dataset.v);
      mark();
    }));
    mark();
    const select = div.querySelector("select");
    select.value = this.colorBy;
    select.addEventListener("change", () => {
      this.colorBy = select.value;
      this.onSettings("colorBy", this.colorBy);
      this.paintFixes();
      if (this.win) this.setWindow(this.win);
      select.blur();
    });
    div.querySelector(".fit").addEventListener("click", () => this.fit());
    const trail = div.querySelector(".trail");
    const markBirds = () => {
      div.querySelectorAll(".birds button").forEach((b) => b.classList.toggle("on", b.dataset.v === this.mode));
      trail.value = this.trails[this.mode];
    };
    div.querySelectorAll(".birds button").forEach((b) => b.addEventListener("click", () => {
      this.setMode(b.dataset.v);
      markBirds();
      b.blur();
    }));
    trail.addEventListener("change", () => {
      this.trails[this.mode] = trail.value;
      this.onSettings(this.mode === "all" ? "trailAll" : "trailOne", trail.value);
      this.painted = null;
      this.paintTrack();
      this.onChange();
      trail.blur();
    });
    markBirds();
  }

  setMode(mode) {
    this.mode = mode;
    this.onSettings("birds", mode);
    if (this.isReady) {
      for (const id of ["line", "fixes"]) this.map.setLayoutProperty(id, "visibility", mode === "one" ? "visible" : "none");
      for (const id of ["pop-line", "pop-fixes", "pop-now"]) this.map.setLayoutProperty(id, "visibility", mode === "all" ? "visible" : "none");
    }
    this.painted = null;
    this.paintTrack();
    this.onChange();
  }

  // The trail in ms: 0 none, null the whole overview
  trailMs(mode = this.mode) {
    const trail = TRAILS.find(([v]) => v === this.trails[mode]) || TRAILS[TRAILS.length - 1];
    return trail[2];
  }

  setBasemap(id) {
    this.basemap = id;
    for (const b of BASEMAPS) this.map.setLayoutProperty(b.id, "visibility", b.id === id ? "visible" : "none");
    this.onSettings("basemap", id);
  }

  events() {
    const map = this.map;
    for (const layer of ["fixes", "pop-fixes", "pop-now"]) {
      map.on("mouseenter", layer, () => { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", layer, () => {
        map.getCanvas().style.cursor = "";
        this.popup.remove();
        this.hoverKey = null;
      });
    }
    // A fix: the labels of its burst
    for (const layer of ["fixes", "pop-fixes"]) {
      map.on("mousemove", layer, async (e) => {
        const f = e.features[0];
        const { t } = f.properties;
        const device = f.properties.device ?? this.focus;
        const key = `${device} ${t}`;
        if (key === this.hoverKey) return;
        this.hoverKey = key;
        const where = f.geometry.coordinates.slice();
        const burst = await this.onHover(t, device);
        if (this.hoverKey !== key || !burst) return;
        const bird = device === this.focus ? "" : `bird ${device}, `;
        this.popup.setLngLat(where).setHTML(this.burstHtml(t, burst, bird)).addTo(map);
      });
    }
    map.on("click", "fixes", (e) => this.onJump(e.features[0].properties.t));
    map.on("click", "pop-fixes", (e) => {
      const { t, device } = e.features[0].properties;
      if (device === this.focus) this.onJump(t);
      else this.onPickBird(device, t);
    });
    // A bird now: which one, its label; click: the focus bird
    map.on("mousemove", "pop-now", (e) => {
      const f = e.features[0];
      const { device, label, seen } = f.properties;
      const key = `now ${device}`;
      if (key === this.hoverKey) return;
      this.hoverKey = key;
      const c = this.classes;
      const name = label >= 0 ? `${label} ${esc(c.names[label] ?? "")}` : "no label";
      let what = device === this.focus ? "the focus bird" : "click: make it the focus bird";
      let head = `<b>bird ${device}</b>: ${name}`;
      if (seen >= 0) {
        head = `<b>bird ${device}</b>: last seen ${T.dateTime(seen)} ${T.zoneName()}`;
        what = `no fix within 30 min of the cursor; this was ${T.duration(this.pop.t - seen)} before.
          Click: ${device === this.focus ? "go to that fix" : "make it the focus bird, at that fix"}`;
      }
      this.popup.setLngLat(f.geometry.coordinates.slice())
        .setHTML(`<div class="pop">${head}<div class="muted">${what}</div></div>`).addTo(map);
    });
    map.on("click", "pop-now", (e) => {
      const { device, seen } = e.features[0].properties;
      if (!this.pop) return;
      if (seen >= 0) { // last seen: go to that fix
        if (device === this.focus) this.onJump(seen);
        else this.onPickBird(device, seen);
      } else if (device !== this.focus) {
        this.onPickBird(device, this.pop.t);
      }
    });
  }

  // The labels of a burst as coloured blocks, one per run, as wide as its records
  burstHtml(t, b, bird = "") {
    const c = this.classes;
    const blocks = (runs) => (runs.length ? runs.map((r) => {
      const alpha = r.confidence == null ? 1 : 0.15 + 0.85 * Math.min(1, Math.max(0, (r.confidence - 0.3) / 0.7));
      const name = esc(c.names[r.label] ?? r.label);
      return `<span class="blk" style="flex:${r.n_records};background:${c.colors[r.label] || "#000"};opacity:${alpha}" title="${name}"></span>`;
    }).join("") : "<span class='muted'>&ndash;</span>");
    const speed = b.speed != null ? `, ${b.speed.toFixed(1)} m/s` : "";
    const alt = b.alt != null ? `, ${Math.round(b.alt)} m` : "";
    return `<div class="pop"><div>${bird}${T.dateTime(t)} ${T.zoneName()}</div>
      <div class="muted">${b.n_records} records${speed}${alt}</div>
      ${b.ann ? `<div class="lane"><span>annotation</span><div class="blks">${blocks(b.ann)}</div></div>` : ""}
      <div class="lane"><span>GT</span><div class="blks">${blocks(b.gt)}</div></div>
      <div class="lane"><span>pred</span><div class="blks">${blocks(b.pred)}</div></div></div>`;
  }

  // The label to colour by, and whether there are more: from {ann, gt, pred},
  // each [label, mixed]. Best: the annotation, else GT, else pred.
  pick(labels) {
    if (this.colorBy !== "best") return labels[this.colorBy] || [null, false];
    for (const k of ["ann", "gt", "pred"]) {
      if (labels[k] && labels[k][0] != null) return labels[k];
    }
    return [null, false];
  }

  // The focus bird's fixes; from: the overview's start (the fixes before it
  // are only for the trail)
  setTrack(tr, focus, from = -Infinity) {
    this.track = tr;
    this.trackFrom = from;
    this.focus = focus;
    this.painted = null;
    this.paintTrack();
    if (!this.fitted && tr.t.length) {
      this.fit();
      this.fitted = true;
    }
  }

  // The colour of fix i of f, whether it has more labels, and the label
  color(f, i) {
    const [label, mixed] = this.pick(labelsOf(f, i));
    return [label == null ? UNLABELED : this.classes.colors[label] || "#000", !!mixed, label];
  }

  // The focus bird's track: the trail before the cursor (fixes lo..hi), and
  // the overview's track after the cursor, faded (hi..end; none without trail)
  paintTrack() {
    const tr = this.track;
    if (!tr) return;
    const ms = this.trailMs("one");
    const n = tr.t.length;
    let lo = lowerBound(tr.t, this.trackFrom), hi = n;
    if (this.time != null) {
      if (ms != null) lo = lowerBound(tr.t, this.time - ms);
      hi = upperBound(tr.t, this.time);
    }
    const end = ms === 0 ? hi : n;
    const key = `${lo} ${hi} ${end}`;
    if (key === this.painted) return; // the same fixes as on the map
    this.painted = key;
    // Lines broken at long gaps; the step from the last past fix to the next
    // one belongs to the faded part
    const lines = (a, b) => {
      const out = [];
      let line = [];
      for (let i = a; i < b; i++) {
        if (i > a && tr.t[i] - tr.t[i - 1] > TRACK_GAP_MS) {
          if (line.length > 1) out.push(line);
          line = [];
        }
        line.push([tr.lon[i], tr.lat[i]]);
      }
      if (line.length > 1) out.push(line);
      return out;
    };
    const fixes = [];
    for (let i = hi; i < end; i++) { // faded first, so the trail is drawn on top
      const [color, mixed] = this.color(tr, i);
      fixes.push(point([tr.lon[i], tr.lat[i]], { t: tr.t[i], color, mixed, past: false }));
    }
    for (let i = lo; i < hi; i++) {
      const [color, mixed] = this.color(tr, i);
      fixes.push(point([tr.lon[i], tr.lat[i]], { t: tr.t[i], color, mixed, past: true }));
    }
    const multi = (coordinates, past) => ({ type: "Feature", properties: { past }, geometry: { type: "MultiLineString", coordinates } });
    const after = end > hi ? lines(Math.max(lo, hi - 1), end) : [];
    this.set("line", collection([multi(after, false), multi(lines(lo, hi), true)]));
    this.set("fixes", collection(fixes));
  }

  // The number of fixes drawn in full colour (past) or faded, for the self-test
  countTrack(past) {
    const f = this.data.fixes;
    return f ? f.features.filter((x) => x.properties.past === past).length : 0;
  }

  // Repaint after a colour change
  paintFixes() {
    this.painted = null;
    this.paintTrack();
    this.paintPopulation();
  }

  // The cursor time: the trails end there
  setTime(t) {
    this.time = t;
    if (this.mode === "one") this.paintTrack();
  }

  // Where the focus bird was at t, from its track: as the server's positions,
  // up to 30 min from a fix; [lon, lat] or null
  trackPosition(t) {
    const tr = this.track;
    if (!tr || !tr.t.length || t == null) return null;
    const i = upperBound(tr.t, t) - 1;
    const n = tr.t.length;
    if (i >= 0 && i + 1 < n && tr.t[i + 1] - tr.t[i] <= NEAR_MS) {
      const f = (t - tr.t[i]) / (tr.t[i + 1] - tr.t[i]);
      return [tr.lon[i] + f * (tr.lon[i + 1] - tr.lon[i]), tr.lat[i] + f * (tr.lat[i + 1] - tr.lat[i])];
    }
    if (i >= 0 && t - tr.t[i] <= NEAR_MS) return [tr.lon[i], tr.lat[i]];
    if (i + 1 < n && tr.t[i + 1] - t <= NEAR_MS) return [tr.lon[i + 1], tr.lat[i + 1]];
    return null;
  }

  // All birds at the cursor time (the server's population), with their trails
  setPopulation(pop, focus) {
    this.pop = pop;
    this.focus = focus;
    this.paintPopulation();
  }

  paintPopulation() {
    const pop = this.pop;
    if (!pop) return;
    const lines = [], fixes = [], now = [];
    for (const b of pop.birds) {
      const f = b.fixes;
      const n = f.t.length;
      const line = [];
      for (let i = lowerBound(f.t, pop.start); i < n; i++) {
        const [color, mixed] = this.color(f, i);
        fixes.push(point([f.lon[i], f.lat[i]], { t: f.t[i], device: b.device, color, mixed }));
        line.push([f.lon[i], f.lat[i]]);
      }
      if (b.seen == null) line.push([b.lon, b.lat]); // to where it is now
      if (line.length > 1) lines.push(line);
      const recent = n > 0 && pop.t - f.t[n - 1] <= NEAR_MS;
      const [color, , label] = recent ? this.color(f, n - 1) : [UNLABELED, false, null];
      now.push(point([b.lon, b.lat], {
        device: b.device, color, label: label ?? -1, focus: b.device === this.focus, seen: b.seen ?? -1,
      }));
    }
    now.sort((a, b) => a.properties.focus - b.properties.focus); // the focus bird on top
    this.set("pop-line", collection([{ type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: lines } }]));
    this.set("pop-fixes", collection(fixes));
    this.set("pop-now", collection(now));
  }

  // The IMU window's records where the bird was, coloured by label, broken at gaps
  setWindow(w) {
    this.win = w;
    const colors = this.classes.colors;
    const features = [];
    let run = null;
    const flush = () => {
      if (run && run.coords.length > 1) {
        features.push({ type: "Feature", properties: { color: run.color }, geometry: { type: "LineString", coordinates: run.coords } });
      }
    };
    const sets = { ann: w.ann || [], gt: w.gt, pred: w.pred };
    const at = { ann: 0, gt: 0, pred: 0 }; // the interval to look at, per set
    for (let i = 0; i < (w.lat || []).length; i++) {
      const t = w.t[i];
      const labels = {};
      for (const [k, list] of Object.entries(sets)) {
        while (at[k] < list.length && list[at[k]].t_end <= t) at[k]++;
        const iv = list[at[k]];
        labels[k] = [iv && iv.t_start <= t ? iv.label : null, false];
      }
      const [label] = this.pick(labels);
      const color = label == null ? UNLABELED : colors[label] || "#000";
      const pos = w.lat[i] == null ? null : [w.lon[i], w.lat[i]];
      const gap = i > 0 && w.t[i] - w.t[i - 1] > GAP_MS;
      if (!pos || gap || !run || run.color !== color) {
        const last = run && !gap && pos ? run.coords[run.coords.length - 1] : null;
        flush();
        run = pos ? { color, coords: last ? [last, pos] : [pos] } : null;
      } else {
        run.coords.push(pos);
      }
    }
    flush();
    this.set("path", collection(features));
  }

  // The cursor; the map follows it when it leaves the view
  setCursor(pos) {
    this.cursorPos = pos;
    this.set("cursor", collection(pos ? [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: pos } }] : []));
    if (pos && this.isReady && !this.map.getBounds().contains(pos)) this.map.easeTo({ center: pos, duration: 300 });
  }

  // Show the whole track; with all birds, all of them
  fit() {
    const points = [];
    if (this.mode === "all" && this.pop) {
      for (const b of this.pop.birds) points.push([b.lon, b.lat]);
    } else if (this.track) {
      const tr = this.track;
      for (let i = lowerBound(tr.t, this.trackFrom); i < tr.t.length; i++) points.push([tr.lon[i], tr.lat[i]]);
    }
    if (!points.length) return;
    let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
    for (const [x, y] of points) {
      w = Math.min(w, x); e = Math.max(e, x);
      s = Math.min(s, y); n = Math.max(n, y);
    }
    this.map.fitBounds([[w, s], [e, n]], { padding: 40, maxZoom: 15, duration: 0 });
  }

  resize() {
    this.map.resize();
  }
}
