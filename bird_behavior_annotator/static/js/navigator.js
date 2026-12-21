// The navigator: the whole recording of one bird. Where there are records it
// is coloured by the annotation, else the GT label, else the pred label, else
// grey. The box is the time shown in the overview: drag it, or its edges; the
// mouse wheel makes it longer or shorter. A click (no drag) puts the box and
// the IMU window there, the IMU window centred on the click.

import * as T from "./timefmt.js";

const BAR_H = 28;
const EDGE = 6; // px from an edge of the box that grabs it
const MIN_MS = 60e3;

export class Navigator {
  constructor(canvas, colors, { onRange }) {
    this.canvas = canvas;
    this.colors = colors;
    this.onRange = onRange;
    this.nav = null;
    this.a = 0;
    this.b = 1;
    this.win = null;
    this.mode = null;
    canvas.addEventListener("mousedown", (e) => this.down(e));
    canvas.addEventListener("mousemove", (e) => this.hover(e));
    window.addEventListener("mousemove", (e) => this.drag(e));
    window.addEventListener("mouseup", () => this.up());
    canvas.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
  }

  // Mouse wheel: the box 1.5 times longer (down) or shorter (up), same middle
  wheel(e) {
    if (!this.nav || !e.deltaY) return;
    e.preventDefault();
    const mid = (this.a + this.b) / 2;
    const len = Math.max(MIN_MS, (this.b - this.a) * (e.deltaY > 0 ? 1.5 : 1 / 1.5));
    this.place(mid - len / 2, mid + len / 2);
    this.draw();
    clearTimeout(this.wheelEnd);
    this.wheelEnd = setTimeout(() => this.onRange(this.a, this.b), 300);
  }

  buckets() {
    return Math.max(100, Math.round(this.canvas.clientWidth));
  }

  setData(nav) { this.nav = nav; this.draw(); }
  setRange(a, b) { this.a = a; this.b = b; this.draw(); }
  setWindow(w0, w1) { this.win = [w0, w1]; this.draw(); }

  tx(t) {
    const n = this.nav;
    return ((t - n.start) / Math.max(1, n.end - n.start)) * this.canvas.clientWidth;
  }

  xt(px) {
    const n = this.nav;
    return n.start + (px / this.canvas.clientWidth) * (n.end - n.start);
  }

  draw() {
    const c = this.canvas;
    const n = this.nav;
    if (!n) return;
    const dpr = window.devicePixelRatio || 1;
    const W = c.clientWidth, H = c.clientHeight;
    if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) {
      c.width = Math.round(W * dpr);
      c.height = Math.round(H * dpr);
    }
    const ctx = c.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#eee";
    ctx.fillRect(0, 0, W, BAR_H);
    const bw = W / n.n.length;
    for (let i = 0; i < n.n.length; i++) {
      if (!n.n[i]) continue;
      const label = (n.ann && n.ann[i]) ?? n.gt[i] ?? n.pred[i];
      ctx.fillStyle = label != null ? this.colors[label] || "#000" : "#aaa";
      ctx.fillRect(i * bw, 0, Math.max(bw, 1), BAR_H);
    }
    const x0 = this.tx(this.a), x1 = Math.max(this.tx(this.b), x0 + 2);
    ctx.fillStyle = "rgba(0, 0, 0, 0.2)";
    ctx.fillRect(0, 0, x0, BAR_H);
    ctx.fillRect(x1, 0, W - x1, BAR_H);
    ctx.strokeStyle = "#2c6fbb";
    ctx.lineWidth = 2;
    ctx.strokeRect(x0, 1, x1 - x0, BAR_H - 2);
    if (this.win) {
      ctx.fillStyle = "#e67e00";
      ctx.fillRect(this.tx(this.win[0]) - 1, 0, 2, BAR_H);
    }
    ctx.fillStyle = "#555";
    ctx.font = "11px system-ui, sans-serif";
    ctx.textBaseline = "bottom";
    ctx.textAlign = "left";
    ctx.fillText(T.dateTime(n.start), 2, H - 1);
    ctx.textAlign = "right";
    ctx.fillText(T.dateTime(n.end), W - 2, H - 1);
    ctx.textAlign = "center";
    const mid = Math.min(Math.max((x0 + x1) / 2, 200), W - 200);
    ctx.fillText(`box: ${T.dateTime(this.a)}, ${T.duration(this.b - this.a)}`, mid, H - 1);
  }

  where(px) {
    const x0 = this.tx(this.a), x1 = this.tx(this.b);
    // A box a few pixels wide (1 day of 2 years) is moved, not resized by mistake
    if (x1 - x0 < 3 * EDGE) return px >= x0 - EDGE && px <= x1 + EDGE ? "move" : "outside";
    if (Math.abs(px - x0) <= EDGE) return "left";
    if (Math.abs(px - x1) <= EDGE) return "right";
    if (px > x0 && px < x1) return "move";
    return "outside";
  }

  down(e) {
    if (!this.nav) return;
    const t = this.xt(e.offsetX);
    this.mode = this.where(e.offsetX);
    if (this.mode === "outside") { // center the box here
      const len = this.b - this.a;
      this.place(t - len / 2, t + len / 2);
      this.mode = "move";
    }
    this.grab = t - this.a;
    this.downT = t;
    this.downX = e.clientX;
    this.moved = false;
    e.preventDefault();
  }

  drag(e) {
    if (!this.mode) return;
    if (Math.abs(e.clientX - this.downX) > 3) this.moved = true; // not hand jitter
    const rect = this.canvas.getBoundingClientRect();
    const t = this.xt(e.clientX - rect.left);
    if (this.mode === "move") {
      const len = this.b - this.a;
      this.place(t - this.grab, t - this.grab + len);
    } else if (this.mode === "left") {
      this.a = Math.max(this.nav.start, Math.min(t, this.b - MIN_MS));
    } else if (this.mode === "right") {
      this.b = Math.min(this.nav.end, Math.max(t, this.a + MIN_MS));
    }
    this.draw();
  }

  // Put the box at a..b, inside the recording, keeping its length
  place(a, b) {
    const len = Math.min(b - a, this.nav.end - this.nav.start);
    a = Math.max(this.nav.start, Math.min(a, this.nav.end - len));
    this.a = a;
    this.b = a + len;
  }

  up() {
    if (!this.mode) return;
    this.mode = null;
    this.onRange(this.a, this.b, this.moved ? null : this.downT);
  }

  hover(e) {
    if (!this.nav || this.mode) return;
    const w = this.where(e.offsetX);
    this.canvas.style.cursor = w === "left" || w === "right" ? "ew-resize" : w === "move" ? "grab" : "pointer";
    this.canvas.title = T.dateTime(this.xt(e.offsetX));
  }
}
