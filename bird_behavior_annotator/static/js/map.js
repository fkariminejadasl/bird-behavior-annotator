// The map: the bird's track over the overview time, each fix coloured by the
// most common label of its burst (a dark ring: more than one label), the path
// of the IMU window record by record, and the cursor. Hover a fix to see the
// labels of its burst; click it to go there.

import * as maplibregl from "../vendor/maplibre/maplibre-gl.mjs";
import * as T from "./timefmt.js";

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
const UNLABELED = "#9e9e9e";
const TRACK_GAP_MS = 30 * 60e3; // the track line breaks between fixes further apart
const GAP_MS = 500; // the window path breaks at gaps between bursts

const collection = (features) => ({ type: "FeatureCollection", features });
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export class MapView {
  constructor(el, classes, { onJump, onHover, onSettings, basemap, colorBy }) {
    this.el = el;
    this.classes = classes;
    this.onJump = onJump;
    this.onHover = onHover;
    this.onSettings = onSettings;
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
    for (const id of ["line", "fixes", "path", "cursor"]) {
      style.sources[id] = { type: "geojson", data: collection([]) };
    }
    style.layers.push(
      { id: "line", type: "line", source: "line", paint: { "line-color": "#555", "line-width": 1.2, "line-opacity": 0.6 } },
      {
        id: "fixes", type: "circle", source: "fixes",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 2.5, 12, 4.5, 16, 6.5],
          "circle-color": ["get", "color"],
          "circle-stroke-color": ["case", ["get", "mixed"], "#111", "#fff"],
          "circle-stroke-width": ["case", ["get", "mixed"], 2, 0.7],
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
      <button class="fit" title="Show the whole track">Fit</button>`;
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
  }

  setBasemap(id) {
    this.basemap = id;
    for (const b of BASEMAPS) this.map.setLayoutProperty(b.id, "visibility", b.id === id ? "visible" : "none");
    this.onSettings("basemap", id);
  }

  events() {
    const map = this.map;
    map.on("mouseenter", "fixes", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "fixes", () => {
      map.getCanvas().style.cursor = "";
      this.popup.remove();
      this.hoverT = null;
    });
    map.on("mousemove", "fixes", async (e) => {
      const f = e.features[0];
      const t = f.properties.t;
      if (t === this.hoverT) return;
      this.hoverT = t;
      const where = f.geometry.coordinates.slice();
      const burst = await this.onHover(t);
      if (this.hoverT !== t || !burst) return;
      this.popup.setLngLat(where).setHTML(this.burstHtml(t, burst)).addTo(map);
    });
    map.on("click", "fixes", (e) => this.onJump(e.features[0].properties.t));
  }

  // The labels of a burst as coloured blocks, one per run, as wide as its records
  burstHtml(t, b) {
    const c = this.classes;
    const blocks = (runs) => (runs.length ? runs.map((r) => {
      const alpha = r.confidence == null ? 1 : 0.15 + 0.85 * Math.min(1, Math.max(0, (r.confidence - 0.3) / 0.7));
      const name = esc(c.names[r.label] ?? r.label);
      return `<span class="blk" style="flex:${r.n_records};background:${c.colors[r.label] || "#000"};opacity:${alpha}" title="${name}"></span>`;
    }).join("") : "<span class='muted'>&ndash;</span>");
    const speed = b.speed != null ? `, ${b.speed.toFixed(1)} m/s` : "";
    const alt = b.alt != null ? `, ${Math.round(b.alt)} m` : "";
    return `<div class="pop"><div>${T.dateTime(t)} ${T.zoneName()}</div>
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

  setTrack(tr) {
    this.track = tr;
    const lines = [];
    let line = [];
    for (let i = 0; i < tr.t.length; i++) {
      if (i > 0 && tr.t[i] - tr.t[i - 1] > TRACK_GAP_MS) {
        if (line.length > 1) lines.push(line);
        line = [];
      }
      line.push([tr.lon[i], tr.lat[i]]);
    }
    if (line.length > 1) lines.push(line);
    this.set("line", collection([{ type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: lines } }]));
    this.paintFixes();
    if (!this.fitted && tr.t.length) {
      this.fit();
      this.fitted = true;
    }
  }

  paintFixes() {
    const tr = this.track;
    if (!tr) return;
    const colors = this.classes.colors;
    const features = tr.t.map((t, i) => {
      const [label, mixed] = this.pick({
        ann: tr.ann ? [tr.ann[i], tr.ann_mixed[i]] : null,
        gt: [tr.gt[i], tr.gt_mixed[i]],
        pred: [tr.pred[i], tr.pred_mixed[i]],
      });
      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: [tr.lon[i], tr.lat[i]] },
        properties: { t, color: label == null ? UNLABELED : colors[label] || "#000", mixed: !!mixed },
      };
    });
    this.set("fixes", collection(features));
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

  fit() {
    const tr = this.track;
    if (!tr || !tr.t.length) return;
    let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
    for (let i = 0; i < tr.t.length; i++) {
      w = Math.min(w, tr.lon[i]); e = Math.max(e, tr.lon[i]);
      s = Math.min(s, tr.lat[i]); n = Math.max(n, tr.lat[i]);
    }
    this.map.fitBounds([[w, s], [e, n]], { padding: 40, maxZoom: 15, duration: 0 });
  }

  resize() {
    this.map.resize();
  }
}
