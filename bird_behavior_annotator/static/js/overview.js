// The overview: GPS speed, altitude and activity over the time chosen on the
// navigator. An orange box marks the IMU window; click or drag to move it.

import * as T from "./timefmt.js";

const SERIES = [
  { id: "ov-speed", group: "fixes", key: "speed", label: "speed (m/s)", color: "#2c6fbb" },
  { id: "ov-alt", group: "fixes", key: "alt", label: "altitude (m)", color: "#8c564b" },
  { id: "ov-act", group: "seconds", key: "activity", label: "activity (g)", color: "#444" },
];
const HEIGHT = 50;
const AXIS_H = 24;

// Lines break where two points are further apart than this
function withBreaks(t, v, maxGap) {
  const xs = [], ys = [];
  for (let i = 0; i < t.length; i++) {
    if (i > 0 && t[i] - t[i - 1] > maxGap) {
      xs.push(t[i - 1] + 1);
      ys.push(null);
    }
    xs.push(t[i]);
    ys.push(v[i]);
  }
  return [xs, ys];
}

export class Overview {
  // altitude: false hides the altitude plot (the CSV has no altitude column)
  constructor({ onSeek, altitude = true }) {
    this.onSeek = onSeek;
    this.series = SERIES.filter((s) => altitude || s.key !== "alt");
    if (!altitude) document.getElementById("ov-alt").style.display = "none";
    this.start = 0;
    this.end = 1;
    this.win = null;
    this.data = null;
    this.plots = [];
    this.dragging = false;
    window.addEventListener("mouseup", () => { this.dragging = false; });
    this.make();
  }

  make() {
    for (const p of this.plots) p.destroy();
    const self = this;
    this.plots = this.series.map((s, k) => {
      const el = document.getElementById(s.id);
      const last = k === this.series.length - 1;
      const u = new uPlot({
        width: Math.max(300, el.clientWidth),
        height: HEIGHT + (last ? AXIS_H : 0),
        ms: 1,
        tzDate: (ts) => uPlot.tzDate(new Date(ts), T.ianaZone()),
        padding: [10, 16, 0, 0],
        scales: { x: { time: true, range: () => [self.start, self.end] } },
        axes: [
          { show: last, size: AXIS_H, space: 70, values: (u, splits) => splits.map((v) => self.tick(v)) },
          { size: 78, space: 22, ticks: { size: 3 } },
        ],
        series: [{}, { label: s.label, stroke: s.color, width: 1 }],
        cursor: { sync: { key: "overview" }, drag: { x: false, y: false } },
        legend: { show: false },
        hooks: { draw: [(u) => self.draw(u, s)] },
      }, [[], []], el);
      u.over.style.cursor = "pointer";
      u.over.addEventListener("mousedown", (e) => { self.dragging = true; self.seek(u, e); });
      u.over.addEventListener("mousemove", (e) => { if (self.dragging) self.seek(u, e); });
      return u;
    });
    if (this.data) this.setData(this.data, this.start, this.end);
  }

  // Clock time; with the date over more than 2 days
  tick(v) {
    return this.end - this.start > 2 * 86400e3 ? T.dateTime(v).slice(5, 16) : T.clock(v).slice(0, 5);
  }

  seek(u, e) {
    this.onSeek(u.posToVal(e.offsetX, "x"));
  }

  setData(ov, start, end) {
    this.data = ov;
    this.start = start;
    this.end = end;
    const maxGap = Math.max(30 * 60e3, 3 * ov.bucket_ms);
    this.series.forEach((s, k) => {
      const g = ov[s.group];
      this.plots[k].setData(withBreaks(g.t, g[s.key], maxGap));
    });
  }

  setWindow(w0, w1) {
    this.win = [w0, w1];
    for (const p of this.plots) p.redraw(false, false);
  }

  resize() {
    this.series.forEach((s, k) => {
      const el = document.getElementById(s.id);
      this.plots[k].setSize({ width: Math.max(300, el.clientWidth), height: this.plots[k].height });
    });
  }

  draw(u, s) {
    const ctx = u.ctx;
    const dpr = uPlot.pxRatio;
    const { left, top, width, height } = u.bbox;
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, width, height);
    ctx.clip();
    if (this.win) {
      const x0 = u.valToPos(this.win[0], "x", true);
      const x1 = u.valToPos(this.win[1], "x", true);
      const w = Math.max(x1 - x0, 3 * dpr);
      ctx.fillStyle = "rgba(255, 140, 0, 0.25)";
      ctx.fillRect(x0, top, w, height);
      ctx.strokeStyle = "#e67e00";
      ctx.lineWidth = dpr;
      ctx.strokeRect(x0, top, w, height);
    }
    ctx.font = `${11 * dpr}px system-ui, sans-serif`;
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    ctx.fillStyle = "#555";
    const g = this.data && this.data[s.group];
    const empty = !g || !g[s.key].some((v) => v != null);
    ctx.fillText(empty ? `${s.label}: none here` : s.label, left + 4 * dpr, top + 2 * dpr);
    ctx.restore();
  }
}
