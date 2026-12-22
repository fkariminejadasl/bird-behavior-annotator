// The video panel: the focus bird's video at the cursor time, if videos.csv
// has one. The cursor sets the frame; while the video plays, or when you move
// it yourself, the cursor follows it. The buttons move the video against the
// data (the offset) and save it.

import * as T from "./timefmt.js";
import { post } from "./api.js";

const STEPS = [-1, -0.1, 0.1, 1]; // s, the offset buttons

export class VideoPanel {
  // onTime(t, playing): the video says the cursor is at t (ms)
  // onState(playing): the video started or stopped
  // onGo(t): a button asks to go to a video's start
  constructor(el, { onTime, onState, onGo }) {
    this.el = el;
    this.onTime = onTime;
    this.onState = onState;
    this.onGo = onGo;
    this.videos = [];
    this.current = null; // the video loaded
    this.pending = null; // a seek waiting for the video to load
    this.target = null; // where we last moved the video (s): that "seeked" is ours
    el.innerHTML = `<video controls preload="metadata" playsinline></video>
      <div class="video-bar">
        <span class="video-name muted"></span>
        <span class="video-offset" title="Seconds added to line the video up with the data; saved in videos.csv"></span>
        <span class="group">${STEPS.map((d) => `<button data-d="${d}">${d > 0 ? "+" : "&minus;"}${Math.abs(d)} s</button>`).join("")}</span>
      </div>
      <div class="video-list"></div>`;
    this.video = el.querySelector("video");
    this.video.addEventListener("loadedmetadata", () => {
      if (this.pending != null) this.seek(this.pending);
      this.pending = null;
    });
    this.video.addEventListener("seeked", () => {
      const now = this.video.currentTime;
      if (this.target != null && Math.abs(now - this.target) < 0.05) return; // our own move
      this.target = null;
      if (this.current) this.onTime(this.dataTime(this.current, now), false); // the person's
    });
    this.video.addEventListener("play", () => {
      this.onState(true);
      this.follow();
    });
    this.video.addEventListener("pause", () => this.onState(false));
    this.video.addEventListener("ended", () => this.onState(false));
    for (const b of el.querySelectorAll(".video-bar button")) {
      b.addEventListener("click", () => {
        this.nudge(Number(b.dataset.d));
        b.blur();
      });
    }
  }

  setVideos(list) {
    this.videos = list.filter((v) => v.exists);
  }

  hasVideos(device) {
    return this.videos.some((v) => v.device === device);
  }

  // The data time at second s of video v
  dataTime(v, s) {
    return v.start + v.offset * 1000 + s * 1000;
  }

  // The video of this bird that shows time t
  covering(device, t) {
    return this.videos.find((v) => v.device === device
      && t >= this.dataTime(v, 0) && t <= this.dataTime(v, v.duration ?? 86400));
  }

  get playing() {
    return !this.video.paused && !this.video.ended;
  }

  // The cursor is at t: show the frame of that moment
  show(device, t) {
    const mine = this.videos.filter((v) => v.device === device);
    this.el.hidden = !mine.length;
    if (!mine.length) {
      this.unload();
      return;
    }
    const v = t == null ? null : this.covering(device, t);
    this.list(mine, v);
    if (!v) {
      this.unload();
      return;
    }
    if (this.current !== v) {
      this.current = v;
      this.video.hidden = false;
      this.video.src = `/video/${v.id}`;
      this.el.querySelector(".video-name").textContent = v.name;
    }
    this.el.querySelector(".video-offset").textContent = `offset ${v.offset >= 0 ? "+" : ""}${v.offset.toFixed(1)} s`;
    if (!this.playing) this.seek((t - this.dataTime(v, 0)) / 1000);
  }

  // This bird's videos, as buttons to go there; the one shown is marked
  list(mine, shown) {
    const box = this.el.querySelector(".video-list");
    const items = mine.map((v) => {
      const len = v.duration ? `, ${T.duration(v.duration * 1000)}` : "";
      return `<button data-id="${v.id}" class="${v === shown ? "on" : ""}" title="${v.name}">${T.clock(this.dataTime(v, 0))}${len}</button>`;
    });
    box.innerHTML = `${shown ? "Videos" : "No video at this time. Videos"} of this bird: ${items.join(" ")}`;
    for (const b of box.querySelectorAll("button")) {
      b.addEventListener("click", () => {
        const v = this.videos.find((x) => x.id === Number(b.dataset.id));
        this.onGo(this.dataTime(v, 0));
        b.blur();
      });
    }
  }

  unload() {
    if (!this.current) return;
    this.video.pause();
    this.video.removeAttribute("src");
    this.video.load();
    this.video.hidden = true;
    this.current = null;
    this.el.querySelector(".video-name").textContent = "";
    this.el.querySelector(".video-offset").textContent = "";
  }

  seek(s) {
    if (this.video.readyState < 1) {
      this.pending = s;
      return;
    }
    s = Math.max(0, Math.min(s, this.video.duration || s));
    if (Math.abs(this.video.currentTime - s) < 0.02) return;
    this.target = s;
    this.video.currentTime = s;
  }

  // Play or pause; true if there is a video to play at the cursor
  toggle() {
    if (!this.current) return false;
    if (this.playing) this.video.pause();
    else this.video.play().catch(() => this.onState(false));
    return true;
  }

  // While playing: the cursor follows the video
  follow() {
    if (!this.playing || !this.current) return;
    this.onTime(this.dataTime(this.current, this.video.currentTime), true);
    setTimeout(() => this.follow(), 40);
  }

  // Move the video against the data by d s: the frame stays, the cursor moves
  async nudge(d) {
    const v = this.current;
    if (!v) return;
    v.offset = Math.round((v.offset + d) * 100) / 100;
    this.el.querySelector(".video-offset").textContent = `offset ${v.offset >= 0 ? "+" : ""}${v.offset.toFixed(1)} s`;
    await post("/api/videos/offset", { id: v.id, offset: v.offset });
    this.onTime(this.dataTime(v, this.video.currentTime), false);
  }
}
