// The IMU plot: x, y, z of the IMU window, with the label lanes above it,
// dividers between bursts, the cursor and the selection. Click: cursor; drag:
// select; double-click: select the burst.
//
// Its x axis is in display seconds from the window's first record: with gaps
// squeezed, a gap is drawn as 0.5 s. this.t and this.x hold, per record, its
// time (ms) and its display x (s); timeAt and xOf convert between them.

import * as T from "./timefmt.js";
import { lowerBound, upperBound } from "./api.js";

const GAP_MS = 500; // a longer step from one record to the next is a gap
const STEP_S = 0.05; // one record, at 20 records per second
const LANES = ["annotation", "GT", "pred"];
const LANE_H = 15;
const LANE_GAP = 3;
const TOP_PAD = 4 + LANES.length * (LANE_H + LANE_GAP) + 4;
const AXIS_COLORS = ["#d7301f", "#1a9850", "#2166ac"];
const LEGEND_H = 0; // no legend: the title says which colour is x, y, z

function autoRange(min, max) {
  if (min == null || max == null) return [-1, 1];
  const pad = Math.max(0.05, (max - min) * 0.05);
  return [min - pad, max + pad];
}

export class ImuPlot {
  constructor(el, classes, { onCursor, onWheel, onSelect, onBurst }) {
    this.el = el;
    this.classes = classes;
    this.onCursor = onCursor;
    this.onSelect = onSelect; // (a, b): a drag from display x a to b
    this.onBurst = onBurst; // (fix time): a double-click on a burst
    this.t = [];
    this.x = [];
    this.f = [];
    this.sel = null; // the selection, {t0, t1} in ms
    this.dividers = [];
    this.segs = { annotation: [], GT: [], pred: [] };
    this.cursorX = null;
    this.length = 10;
    this.yFixed = true;
    this.yRange = [-2.5, 2.5];
    this.plot = this.make();
    el.addEventListener("wheel", (e) => {
      e.preventDefault();
      onWheel(Math.sign(e.deltaY));
    }, { passive: false });
  }

  size() {
    return {
      width: Math.max(300, this.el.clientWidth),
      height: Math.max(150, this.el.clientHeight - LEGEND_H),
    };
  }

  make() {
    const self = this;
    const series = [{ value: (u, v) => (v == null || !self.t.length ? "" : T.clock(self.timeAt(v), 2)) }];
    ["x", "y", "z"].forEach((name, k) => series.push({
      label: name, stroke: AXIS_COLORS[k], width: 1, points: { size: 3 },
    }));
    const opts = {
      ...this.size(),
      padding: [TOP_PAD, 16, 0, 0],
      scales: {
        x: { time: false, range: () => [0, self.length] },
        y: { range: (u, min, max) => (self.yFixed ? self.yRange : autoRange(min, max)) },
      },
      axes: [
        { space: 90, values: (u, splits, ai, space, incr) => splits.map((v) => self.tick(v, incr)) },
        { size: 78, label: "acceleration (g)", labelSize: 16 },
      ],
      series,
      cursor: { drag: { x: true, y: false, setScale: false } },
      hooks: {
        draw: [(u) => self.draw(u)],
        setSelect: [(u) => self.selected(u)],
        ready: [(u) => {
          u.over.addEventListener("mousedown", (e) => { self.downX = e.clientX; });
          u.over.addEventListener("click", (e) => self.click(e));
          u.over.addEventListener("dblclick", (e) => self.dblclick(e));
        }],
      },
      legend: { show: false },
    };
    return new uPlot(opts, [[], [], [], []], this.el);
  }

  tick(v, incr) {
    if (!this.t.length) return "";
    return T.clock(this.timeAt(v), incr < 0.1 ? 2 : incr < 1 ? 1 : 0);
  }

  // Time (ms) at display x
  timeAt(v) {
    const i = upperBound(this.x, v) - 1;
    if (i < 0) return this.t[0] + (v - this.x[0]) * 1000;
    return this.t[i] + (v - this.x[i]) * 1000;
  }

  // Display x of a time: at the last record at or before it
  xOf(ms) {
    const i = upperBound(this.t, ms) - 1;
    if (i < 0) return 0;
    return this.x[i] + Math.min((ms - this.t[i]) / 1000, STEP_S);
  }

  lastX() {
    return this.x.length ? this.x[this.x.length - 1] + STEP_S : 0;
  }

  setData(win, length, cursorMs) {
    this.t = win.t;
    this.x = win.x;
    this.f = win.f;
    this.length = length;
    const fixes = new Map((win.fixes || []).map((f) => [f.t, f]));
    const xs = [], ax = [], ay = [], az = [], dividers = [];
    for (let i = 0; i < win.t.length; i++) {
      if (i > 0) {
        const step = win.t[i] - win.t[i - 1];
        const gap = step > GAP_MS;
        if (gap || win.f[i] !== win.f[i - 1]) {
          const mid = gap ? (win.x[i - 1] + STEP_S + win.x[i]) / 2 : win.x[i];
          dividers.push({ x: mid, gap: gap ? step - 50 : 0, fix: fixes.get(win.f[i]) });
          if (gap) { // break the lines over the gap
            xs.push(mid); ax.push(null); ay.push(null); az.push(null);
          }
        }
      }
      xs.push(win.x[i]); ax.push(win.ax[i]); ay.push(win.ay[i]); az.push(win.az[i]);
    }
    this.dividers = dividers;
    this.segs.annotation = this.toSegs(win.ann || []);
    this.segs.GT = this.toSegs(win.gt || []);
    this.segs.pred = this.toSegs(win.pred || []);
    this.cursorX = cursorMs == null || !win.t.length ? null : this.xOf(cursorMs);
    this.plot.setData([xs, ax, ay, az]);
    // The x range stays 0..length, so uPlot keeps the old time labels: redo them
    this.plot.redraw(false, true);
  }

  // Label intervals (ms) to display stretches, over the records they cover
  toSegs(intervals) {
    const segs = [];
    for (const iv of intervals) {
      const i0 = lowerBound(this.t, iv.t_start);
      const i1 = lowerBound(this.t, iv.t_end) - 1;
      if (i0 > i1) continue;
      let alpha = 1;
      if (iv.confidence != null) {
        alpha = 0.15 + 0.85 * Math.min(1, Math.max(0, (iv.confidence - 0.3) / 0.7));
      }
      segs.push({ x0: this.x[i0], x1: this.x[i1] + STEP_S, label: iv.label, alpha });
    }
    return segs;
  }

  // A drag ended: hand the selected display range over, and hide uPlot's box
  selected(u) {
    const { left, width } = u.select;
    if (width < 3) return;
    const a = u.posToVal(left, "x");
    const b = u.posToVal(left + width, "x");
    u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
    this.onSelect(a, b);
  }

  // The record under the mouse
  recordAt(e) {
    const v = this.plot.posToVal(e.offsetX, "x");
    return Math.max(0, upperBound(this.x, v) - 1);
  }

  dblclick(e) {
    if (this.x.length) this.onBurst(this.f[this.recordAt(e)]);
  }

  setSelection(sel) {
    this.sel = sel;
    this.plot.redraw(false, false);
  }

  click(e) {
    if (Math.abs(e.clientX - this.downX) > 3) return; // the end of a drag
    if (!this.x.length) return;
    const v = this.plot.posToVal(e.offsetX, "x");
    const i = Math.max(0, upperBound(this.x, v) - 1);
    this.cursorX = this.x[i];
    this.plot.redraw(false, false);
    this.onCursor(this.t[i]);
  }

  setCursorX(xd) {
    this.cursorX = xd;
    this.plot.redraw(false, false);
  }

  setY(fixed, range) {
    this.yFixed = fixed;
    if (range) this.yRange = range;
    this.plot.setData(this.plot.data);
  }

  redraw() {
    this.plot.redraw(false, true);
  }

  resize() {
    this.plot.setSize(this.size());
  }

  draw(u) {
    const ctx = u.ctx;
    const dpr = uPlot.pxRatio;
    const { left, top, width, height } = u.bbox;
    const px = (v) => u.valToPos(v, "x", true);
    const colors = this.classes.colors;
    const names = this.classes.names;
    ctx.save();
    ctx.font = `${11 * dpr}px system-ui, sans-serif`;
    ctx.textBaseline = "middle";

    // Lanes, above the plot
    LANES.forEach((name, k) => {
      const y = (4 + k * (LANE_H + LANE_GAP)) * dpr;
      const h = LANE_H * dpr;
      ctx.fillStyle = "#f0f0f0";
      ctx.fillRect(left, y, width, h);
      ctx.fillStyle = "#555";
      ctx.textAlign = "right";
      ctx.fillText(name, left - 6 * dpr, y + h / 2);
      ctx.textAlign = "center";
      for (const s of this.segs[name]) {
        const x0 = Math.max(left, px(s.x0));
        const x1 = Math.min(left + width, px(s.x1));
        if (x1 <= x0) continue;
        ctx.globalAlpha = s.alpha;
        ctx.fillStyle = colors[s.label] || "#000";
        ctx.fillRect(x0, y, Math.max(x1 - x0, dpr), h);
        ctx.globalAlpha = 1;
        const text = names[s.label] ?? String(s.label);
        if (ctx.measureText(text).width + 6 * dpr < x1 - x0) {
          ctx.fillStyle = "#000";
          ctx.fillText(text, (x0 + x1) / 2, y + h / 2);
        }
      }
    });

    // Dividers between bursts: gap, and speed and altitude of the next fix
    ctx.beginPath();
    ctx.rect(left, top, width, height);
    ctx.clip();
    ctx.strokeStyle = "#999";
    ctx.lineWidth = dpr;
    ctx.setLineDash([4 * dpr, 3 * dpr]);
    ctx.textAlign = "left";
    ctx.fillStyle = "#555";
    let free = -Infinity;
    for (const d of this.dividers) {
      const x = px(d.x);
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, top + height);
      ctx.stroke();
      const parts = [];
      if (d.gap) parts.push(`+${T.duration(d.gap)}`);
      if (d.fix && d.fix.speed != null) parts.push(`${d.fix.speed.toFixed(1)} m/s`);
      if (d.fix && d.fix.alt != null) parts.push(`${Math.round(d.fix.alt)} m`);
      const text = parts.join(", ");
      if (text && x + 3 * dpr > free) {
        ctx.fillText(text, x + 3 * dpr, top + 8 * dpr);
        free = x + 3 * dpr + ctx.measureText(text).width + 8 * dpr;
      }
    }

    // Selection: a blue band over the lanes and the plot
    if (this.sel && this.t.length) {
      const i0 = lowerBound(this.t, this.sel.t0);
      const i1 = lowerBound(this.t, this.sel.t1) - 1;
      if (i0 <= i1) {
        const x0 = Math.max(left, px(this.x[i0]));
        const x1 = Math.min(left + width, px(this.x[i1] + STEP_S));
        ctx.restore();
        ctx.save();
        ctx.fillStyle = "rgba(44, 111, 187, 0.18)";
        ctx.fillRect(x0, 0, Math.max(x1 - x0, dpr), top + height);
        ctx.strokeStyle = "rgba(44, 111, 187, 0.8)";
        ctx.lineWidth = dpr;
        ctx.strokeRect(x0, dpr, Math.max(x1 - x0, dpr), top + height - dpr);
      }
    }

    // Cursor
    if (this.cursorX != null) {
      const x = px(this.cursorX);
      ctx.setLineDash([]);
      ctx.strokeStyle = "#000";
      ctx.lineWidth = 1.5 * dpr;
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, top + height);
      ctx.stroke();
    }
    ctx.restore();
  }
}
