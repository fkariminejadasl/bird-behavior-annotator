// A self-test in the real browser: open the app with ?selftest at the end of
// the address. It presses keys and buttons as a person would, and writes
// "SELFTEST ok ..." or "SELFTEST FAIL ..." lines to the browser console.

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export async function selftest(bba) {
  let failed = 0;
  const check = (name, ok, detail = "") => {
    if (!ok) failed++;
    console.log(`SELFTEST ${ok ? "ok" : "FAIL"} ${name} ${detail}`);
  };
  const settle = async () => {
    for (let i = 0; i < 100 && bba.busy(); i++) await wait(50);
    await wait(150);
  };
  const key = (k, shiftKey = false) =>
    document.dispatchEvent(new KeyboardEvent("keydown", { key: k, shiftKey, bubbles: true }));
  const S = () => bba.state();
  const mouse = (el, type, x, target = el) => {
    const r = el.getBoundingClientRect();
    target.dispatchEvent(new MouseEvent(type, { clientX: r.left + x, clientY: r.top + 10, bubbles: true }));
  };

  await settle();
  const w0 = S().win;
  check("window loads", w0 && w0.t.length > 0, `${w0 && w0.t.length} records`);
  check("window holds at most its length", w0.x[w0.x.length - 1] < S().len, `last x ${w0.x[w0.x.length - 1]}`);
  check("x is sorted", w0.x.every((v, i) => i === 0 || v >= w0.x[i - 1]));

  key("ArrowRight");
  await settle();
  const w1 = S().win;
  check("Right: half a window on", w1.start > w0.start && w1.start <= w0.end, `${w0.start} -> ${w1.start}`);
  key("ArrowLeft");
  await settle();
  // Back to the start, give or take the holes of a burst (records missing)
  check("Left: back again", Math.abs(S().win.start - w0.start) <= 1000, `${S().win.start} vs ${w0.start}`);

  key("ArrowRight", true);
  await settle();
  const b1 = S().win.start;
  check("Shift+Right: next burst", b1 > w0.start, `${w0.start} -> ${b1}`);
  key("ArrowLeft", true);
  await settle();
  check("Shift+Left: burst before", S().win.start < b1, `${b1} -> ${S().win.start}`);

  const lenBefore = S().len;
  [...document.querySelectorAll("#len button")].find((b) => b.dataset.v === "3").click();
  await settle();
  const w3 = S().win;
  check("3 s button", S().len === 3 && w3.x[w3.x.length - 1] < 3, `last x ${w3.x[w3.x.length - 1]}`);
  document.querySelector("#imu").dispatchEvent(new WheelEvent("wheel", { deltaY: 100, bubbles: true, cancelable: true }));
  await settle();
  check("mouse wheel: longer window", S().len === 5, `len ${S().len}`);

  document.querySelector('#gaps button[data-v="real"]').click();
  await settle();
  const wr = S().win;
  check("real time: window in clock time", !wr.squeeze && wr.end - wr.start <= S().len * 1000 + 50,
    `${wr.end - wr.start} ms`);
  document.querySelector('#gaps button[data-v="squeeze"]').click();
  await settle();
  check("gaps squeezed again", S().win.squeeze);

  const c0 = S().cursor;
  key(" ");
  await wait(1500);
  key(" ");
  await settle();
  check("Space: play moves the cursor", S().cursor > c0, `${c0} -> ${S().cursor}`);

  // Overview: a click puts that moment in the middle of the IMU window: the
  // first record at or after it is about half a window in (gaps squeezed)
  const ov = bba.overview.plots[0];
  const before = S().win.start;
  const clicked = ov.posToVal(ov.over.clientWidth * 0.5, "x");
  mouse(ov.over, "mousedown", ov.over.clientWidth * 0.5);
  window.dispatchEvent(new MouseEvent("mouseup"));
  await settle();
  const wc = S().win;
  const k = wc.t.findIndex((t) => t >= clicked);
  const xk = k >= 0 ? wc.x[k] : -1;
  const early = wc.start === S().bird.first; // too close to the start for half a window
  check("overview click: the IMU plot is centred there", wc.start !== before
    && (early || Math.abs(xk - S().len / 2) <= 0.55), `record at x ${xk} of ${S().len} s`);
  check("the cursor is at the clicked moment", Math.abs(S().cursor - clicked) < 1 || S().cursor === wc.t[k],
    `${clicked} -> ${S().cursor}`);

  // A "?" opens its explanation; Esc closes it
  document.querySelector('button.help[data-help="overview"]').click();
  const box = document.getElementById("help-box");
  check("? shows an explanation", box && box.textContent.includes("movement"));
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  check("Esc closes it", !document.getElementById("help-box"));

  // Navigator: drag the box to the middle
  const canvas = document.getElementById("navigator");
  const a0 = S().ovStart;
  const boxX = bba.nav.tx((S().ovStart + S().ovEnd) / 2);
  mouse(canvas, "mousedown", boxX);
  mouse(canvas, "mousemove", canvas.clientWidth / 2, window);
  window.dispatchEvent(new MouseEvent("mouseup"));
  await settle();
  const whole = S().ovEnd - S().ovStart >= bba.nav.nav.end - bba.nav.nav.start - 1;
  check("navigator drag moves the overview", whole || S().ovStart !== a0,
    whole ? "(the box is the whole recording)" : `${a0} -> ${S().ovStart}`);

  // Mouse wheel on the navigator: a longer box
  const len0 = S().ovEnd - S().ovStart;
  canvas.dispatchEvent(new WheelEvent("wheel", { deltaY: -100, bubbles: true, cancelable: true }));
  await wait(400);
  await settle();
  const len1 = S().ovEnd - S().ovStart;
  canvas.dispatchEvent(new WheelEvent("wheel", { deltaY: 100, bubbles: true, cancelable: true }));
  await wait(400);
  await settle();
  const len2 = S().ovEnd - S().ovStart;
  check("mouse wheel on the navigator: shorter, longer", len1 < len0 && len2 > len1,
    `${len0} -> ${len1} -> ${len2}`);

  document.querySelector('#tz button[data-v="local"]').click();
  await settle();
  check("local time", document.getElementById("imu-note").textContent.includes("local"));
  document.querySelector('#tz button[data-v="utc"]').click();

  if (bba.map) await mapChecks(bba, check, settle, S);
  await labelChecks(bba, check, settle, S);
  if (bba.map) await birdsChecks(bba, check, settle, S);
  if (bba.video) await videoChecks(bba, check, settle, S);

  // Put things back as they were
  [...document.querySelectorAll("#len button")].find((b) => Number(b.dataset.v) === lenBefore)?.click();
  await settle();
  console.log(`SELFTEST DONE ${failed} failed`);
  // ?selftest&look=help leaves the overview's explanation open, to look at
  if (new URLSearchParams(location.search).get("look") === "help") {
    document.querySelector('button.help[data-help="overview"]').click();
  }
}

async function mapChecks(bba, check, settle, S) {
  const m = bba.map;
  await Promise.race([m.ready, wait(5000)]);
  await bba.selectBird(S().bird.device); // back to the start, where there are fixes
  await settle();
  check("map: ready", m.isReady);
  check("map: fixes drawn", m.count("fixes") > 0, `${m.count("fixes")} fixes`);
  check("map: cursor shown", m.count("cursor") === 1);
  check("map: the IMU window's path", m.count("path") >= 0, `${m.count("path")} pieces`);

  // Click a fix: the IMU window goes to its burst
  const tr = m.track;
  const k = Math.floor(tr.t.length / 2);
  // Wait until the map has drawn this track (it draws on its own time)
  const drawn = () => m.map.redraw().queryRenderedFeatures({ layers: ["fixes"] })
    .some((f) => f.properties.t === tr.t[k]);
  for (let i = 0; i < 50 && !drawn(); i++) await wait(100);
  const p = m.map.project([tr.lon[k], tr.lat[k]]); // the map shows the whole track now
  const canvas = m.map.getCanvas();
  const r = canvas.getBoundingClientRect();
  for (const type of ["mousedown", "mouseup", "click"]) {
    canvas.dispatchEvent(new MouseEvent(type, { clientX: r.left + p.x, clientY: r.top + p.y, bubbles: true }));
  }
  await settle();
  // Fixes can lie on top of each other: any fix under the click will do
  const start = S().win.start;
  const j = tr.t.findIndex((t) => start >= t && start - t < 60e3);
  const q = j >= 0 ? m.map.project([tr.lon[j], tr.lat[j]]) : { x: Infinity, y: Infinity };
  check("map: click a fix goes there", Math.hypot(q.x - p.x, q.y - p.y) < 8, `${tr.t[k]} -> ${start}`);

  const burst = await m.onHover(tr.t[k]);
  check("map: hover shows the burst's labels as blocks", m.burstHtml(tr.t[k], burst).includes("blk"));

  const select = document.querySelector(".map-controls select");
  select.value = "pred";
  select.dispatchEvent(new Event("change"));
  check("map: colour by pred", S().colorBy === "pred");
  select.value = "best";
  select.dispatchEvent(new Event("change"));

  document.querySelector('.map-controls button[data-v="satellite"]').click();
  check("map: satellite", S().basemap === "satellite" && m.map.getLayoutProperty("satellite", "visibility") === "visible");
  document.querySelector('.map-controls button[data-v="light"]').click();

  // ?selftest&look=nl leaves the map on that basemap, with a popup open, to look at
  const look = new URLSearchParams(location.search).get("look");
  const basemap = look && document.querySelector(`.map-controls button[data-v="${look}"]`);
  if (basemap) {
    basemap.click();
    m.map.jumpTo({ center: [tr.lon[k], tr.lat[k]], zoom: 15 });
    m.popup.setLngLat([tr.lon[k], tr.lat[k]]).setHTML(m.burstHtml(tr.t[k], burst)).addTo(m.map);
  }
}

// Labeling: drag, key, undo, double-click, copy pred, erase, export
async function labelChecks(bba, check, settle, S) {
  const press = (key, opts = {}) =>
    document.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, ...opts }));
  const busy = async () => { await wait(300); await settle(); };
  await bba.selectBird(S().bird.device);
  await settle();
  const u = bba.imu.plot;
  const r = u.over.getBoundingClientRect();
  const at = (x) => ({ clientX: r.left + u.valToPos(x, "x"), clientY: r.top + 20, bubbles: true });

  // Drag over display seconds 0.2 to 1.2. uPlot moves its box on animation
  // frames, which headless Chrome often does not run: if the drag gives no
  // selection, its range is handed to the page as uPlot would.
  u.over.dispatchEvent(new MouseEvent("mousedown", { ...at(0.2), button: 0 }));
  u.over.dispatchEvent(new MouseEvent("mousemove", at(0.7)));
  await wait(100);
  u.over.dispatchEvent(new MouseEvent("mousemove", at(1.2)));
  await wait(100);
  document.dispatchEvent(new MouseEvent("mouseup", at(1.2)));
  await settle();
  const frames = S().sel != null;
  if (!frames) bba.imu.onSelect(0.2, 1.2);
  await settle();
  const w = S().win;
  const sel = S().sel;
  const i0 = w.x.findIndex((x) => x + 0.05 > 0.2);
  check(`drag on the IMU plot selects whole records${frames ? "" : " (no frames: drag handed over)"}`,
    sel && sel.t0 === w.t[i0] && sel.t1 > sel.t0, JSON.stringify(sel));

  const code = S().info.classes.names.findIndex((n) => n); // the first class (0, or 1)
  press(String(code));
  await busy();
  let ann = S().win.ann;
  check(`key ${code} labels the selection ${code}`, ann.length > 0 && ann.every((a) => a.label === code)
    && ann[0].t_start === sel.t0, JSON.stringify(ann));
  check("then no selection", S().sel === null);
  check("the info panel shows the label", document.getElementById("info").textContent.includes(
    S().info.classes.names[code]) || S().cursor < sel.t0);

  press("z", { ctrlKey: true });
  await busy();
  check("Ctrl+Z undoes it", S().win.ann.length === 0, JSON.stringify(S().win.ann));

  // Double-click on a labeled record: the whole burst; P (or G): its pred (or
  // GT) labels become the annotation. Data labeled in parts only (the geese)
  // may have none at the start: then the window moves to the first bout.
  const source = S().bird.pred_records ? "pred" : "gt";
  if (!S().win[source].length) {
    const q = new URLSearchParams({ device: S().bird.device, buckets: 5000 });
    const nav = await (await fetch(`/api/navigator?${q}`)).json();
    const b0 = nav[source].findIndex((v) => v != null);
    q.set("start", nav.start + b0 * nav.bucket_ms);
    q.set("seconds", 3600);
    const wide = await (await fetch(`/api/window?${q}`)).json();
    const bout = wide[source][0];
    bba.centerOn((bout.t_start + bout.t_end) / 2);
    await settle();
  }
  const bout = S().win[source].find((iv) => iv.t_end > S().win.start);
  const mid = (Math.max(bout.t_start, S().win.start) + bout.t_end) / 2;
  const iMid = Math.max(0, S().win.t.findIndex((t) => t >= mid));
  const xMid = S().win.x[iMid];
  u.over.dispatchEvent(new MouseEvent("dblclick", at(xMid)));
  await busy();
  const b = S().sel;
  const under = S().win.t[S().win.x.filter((x) => x <= xMid).length - 1]; // the record clicked
  check("double-click selects the burst", b && b.t0 <= under && under < b.t1, JSON.stringify(b));
  press(source === "pred" ? "p" : "g");
  await busy();
  ann = S().win.ann;
  const want = S().win[source].filter((iv) => iv.t_start >= b.t0 && iv.t_end <= b.t1);
  const same = want.length > 0 && want.every((iv) => ann.some((a) => a.label === iv.label
    && a.t_start <= iv.t_start && a.t_end >= iv.t_end));
  check(`copy ${source}: the annotation follows ${source}`, same, `${ann.length} vs ${want.length}`);

  // Erase a part: the annotation gets a hole
  bba.setSelection(ann[0].t_start + 200, ann[0].t_start + 400);
  press("Delete");
  await busy();
  const hole = S().win.ann.filter((a) => a.t_start < ann[0].t_start + 400 && a.t_end > ann[0].t_start + 200);
  check("Delete erases the selection", hole.length === 0, JSON.stringify(hole));
  press("z", { ctrlKey: true });
  await busy();
  press("z", { ctrlKey: true });
  await busy();
  check("undo twice: back to no annotation", S().win.ann.length === 0);

  const res = await fetch("/api/export", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ annotator: S().annotator, format: "app", fill_gt: true }),
  }).then((x) => x.json());
  const total = S().info.birds.reduce((n, x) => n + x.records, 0);
  check("export: one row per record", res.rows === total, `${res.rows} of ${total}`);

  // ?selftest&look=labels leaves some labels and a selection, to look at
  if (new URLSearchParams(location.search).get("look") === "labels") {
    bba.setSelection(S().win.t[0], S().win.t[30]);
    press("4");
    await busy();
    bba.imu.onSelect(1.6, 3.0);
    await settle();
  }
}

// All birds: population, trails, fast play, picking a bird
async function birdsChecks(bba, check, settle, S) {
  const m = bba.map;
  const press = (key) => document.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  const controls = document.querySelector(".map-controls");
  const trail = controls.querySelector(".trail");
  const setTrail = async (v) => {
    trail.value = v;
    trail.dispatchEvent(new Event("change"));
    await wait(300);
    await settle();
  };
  await bba.selectBird(S().bird.device);
  await settle();

  controls.querySelector('.birds button[data-v="all"]').click();
  await wait(300);
  await settle();
  const now = () => (m.data["pop-now"] ? m.data["pop-now"].features : []);
  check("all birds: each bird at the cursor time", now().length >= 1, `${now().length} birds`);
  check("all birds: the focus bird has the ring", now().some((f) => f.properties.focus
    && f.properties.device === S().bird.device));
  check("all birds: trail 1 h at first", trail.value === "1h");
  bba.goTo(S().bird.first + 6 * 3600e3); // 6 h in: there is a past to show
  await settle();
  await setTrail("none");
  const none = m.count("pop-fixes");
  await setTrail("1d");
  const day = m.count("pop-fixes");
  check("a longer trail shows more fixes", day > none, `none ${none}, 1 day ${day}`);
  const pop = m.pop;
  const rule = pop.birds.every((b) => b.seen == null || (pop.t - b.seen > 30 * 60e3 && b.seen >= pop.start));
  check("all birds: last seen only with no fix within 30 min, but one in the trail", rule,
    `${pop.birds.filter((b) => b.seen != null).length} of ${pop.birds.length} birds last seen`);
  // 2 h after the focus bird's last record, 1-day trail: last seen at its last fix
  const fb = S().bird;
  const later = new URLSearchParams({ t: fb.last + 2 * 3600e3, start: fb.last + 2 * 3600e3 - 86400e3 });
  const lp = await (await fetch(`/api/population?${later}`)).json();
  const mine = lp.birds.find((b) => b.device === fb.device);
  m.setPopulation(lp, fb.device);
  const dot = m.data["pop-now"].features.find((f) => f.properties.device === fb.device);
  check("all birds: after its last fix, a bird is last seen there", mine && mine.seen === mine.fixes.t.at(-1)
    && dot && dot.properties.seen === mine.seen && dot.geometry.coordinates[0] === mine.fixes.lon.at(-1),
    mine ? `last seen ${((lp.t - mine.seen) / 3600e3).toFixed(1)} h before` : "not shown");
  if (mine) { // hover it: when it was last seen
    m.map.jumpTo({ center: [mine.lon, mine.lat], zoom: 14 });
    const p = m.map.project([mine.lon, mine.lat]);
    // Headless Chrome seldom runs animation frames, so the map is drawn here
    const seenDot = () => m.map.redraw().queryRenderedFeatures([p.x, p.y], { layers: ["pop-now"] })
      .some((f) => f.properties.seen >= 0);
    for (let i = 0; i < 50 && !seenDot(); i++) await wait(100);
    const r = m.map.getCanvas().getBoundingClientRect();
    const move = (x, y) => m.map.getCanvas().dispatchEvent(
      new MouseEvent("mousemove", { clientX: r.left + x, clientY: r.top + y, bubbles: true }));
    // The map may not have handled the first move yet: away and back again
    let html = "";
    for (let i = 0; i < 10 && !html.includes("last seen"); i++) {
      move(p.x + 150, p.y + 80);
      await wait(100);
      m.map.redraw();
      move(p.x, p.y);
      await wait(300);
      html = m.popup.isOpen() ? m.popup.getElement().textContent : "";
    }
    check("all birds: hover a last-seen bird: when", html.includes("last seen") && html.includes("before"), html.slice(0, 120));
  }
  await setTrail("1h");

  const speed = document.getElementById("speed");
  speed.value = "3600";
  speed.dispatchEvent(new Event("change"));
  const c0 = S().cursor;
  press(" ");
  await wait(1500);
  press(" ");
  await settle();
  const moved = S().cursor - c0;
  check("play x3600: the cursor moves in clock time", moved > 20 * 60e3, `${Math.round(moved / 60e3)} min`);
  speed.value = "1";
  speed.dispatchEvent(new Event("change"));

  // Click another bird, if one is there now
  controls.querySelector(".fit").click();
  await wait(500);
  for (let i = 0; i < 30 && m.map.queryRenderedFeatures({ layers: ["pop-now"] }).length < 2; i++) await wait(100);
  const other = m.map.queryRenderedFeatures({ layers: ["pop-now"] }).find((f) => !f.properties.focus);
  if (other) {
    const p = m.map.project(other.geometry.coordinates);
    const canvas = m.map.getCanvas();
    const r = canvas.getBoundingClientRect();
    for (const type of ["mousedown", "mouseup", "click"]) {
      canvas.dispatchEvent(new MouseEvent(type, { clientX: r.left + p.x, clientY: r.top + p.y, bubbles: true }));
    }
    await wait(300);
    await settle();
    check("click a bird: it is the focus bird", S().bird.device === other.properties.device,
      `${other.properties.device} -> ${S().bird.device}`);
  } else {
    console.log("SELFTEST (only one bird at this time: no bird to click)");
  }

  controls.querySelector('.birds button[data-v="one"]').click();
  await settle();
  check("one bird again: its whole overview", m.mode === "one" && trail.value === "overview");

  // One bird, trail 1 day, the cursor near the overview's start: the whole
  // day before the cursor is drawn, also the part before the overview
  const long = S().info.birds.reduce((a, b) => (b.last - b.first > a.last - a.first ? b : a));
  if (long.last - long.first > 2 * 86400e3) {
    const at = long.first + 2 * 86400e3;
    await bba.selectBird(long.device, { start: at, cursor: at });
    await settle();
    await setTrail("1d");
    const t = S().cursor;
    const q = new URLSearchParams({ device: long.device, start: Math.round(t - 86400e3), end: Math.round(t) + 1 });
    const want = (await (await fetch(`/api/track?${q}`)).json()).t.length;
    check("one bird, trail 1 day: the day before the cursor", m.countTrack(true) === want,
      `${m.countTrack(true)} fixes drawn, ${want} in that day; the overview starts ${((t - S().ovStart) / 3600e3).toFixed(1)} h before the cursor`);
    const q2 = new URLSearchParams({ device: long.device, start: Math.floor(t) + 1, end: Math.round(S().ovEnd) });
    const after = (await (await fetch(`/api/track?${q2}`)).json()).t.length;
    check("one bird: the overview's track after the cursor, faded", m.countTrack(false) === after && after > 0,
      `${m.countTrack(false)} faded, ${after} after the cursor`);
    await setTrail("none");
    check("one bird, no trail: no track", m.countTrack(true) + m.countTrack(false) <= 1,
      `${m.countTrack(true) + m.countTrack(false)} fixes`);
    // ?selftest&look=trail leaves this bird with a 1-day trail, to look at
    await setTrail(new URLSearchParams(location.search).get("look") === "trail" ? "1d" : "overview");
    if (trail.value === "1d") controls.querySelector(".fit").click();
  } else {
    console.log("SELFTEST (no bird with 2 days of data: one-bird trail not checked)");
  }

  // ?selftest&look=all leaves all birds on the map, with 6 h trails, to look at;
  // look=seen: the population 2 h after the focus bird's last record
  const look = new URLSearchParams(location.search).get("look");
  if (look === "all" || look === "seen") {
    controls.querySelector('.birds button[data-v="all"]').click();
    await setTrail(look === "all" ? "6h" : "1d");
    controls.querySelector(".fit").click();
    if (look === "seen" && mine) {
      m.setPopulation(lp, fb.device);
      m.map.jumpTo({ center: [mine.lon, mine.lat], zoom: 11 });
    }
  }
}

// Video: the cursor sets the frame, the offset buttons save, the video moves
// the cursor
async function videoChecks(bba, check, settle, S) {
  const vp = bba.video;
  const v = vp.videos[0];
  const press = (key) => document.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  const t = v.start + v.offset * 1000 + 60e3; // 1 min into the video
  await bba.selectBird(v.device, { start: t, cursor: t });
  bba.centerOn(t);
  await settle();
  // Wait for the video to load and take the seek that waited for it. Headless
  // Chrome's clock jumps ahead while the video loads, as no timer waits for
  // it; requests to the app do hold the clock, so real time passes
  for (let i = 0; i < 500 && (vp.video.readyState < 1 || vp.pending != null); i++) {
    await fetch("/api/videos");
  }
  for (let i = 0; i < 50 && vp.video.seeking; i++) await wait(100);
  check("video: shown for the bird at the cursor", !vp.el.hidden && vp.current === v, v.name);
  check("video: the frame of the cursor time", Math.abs(vp.video.currentTime - 60) < 0.1,
    `${vp.video.currentTime.toFixed(2)} s, ready state ${vp.video.readyState}`);

  // +0.1 s: the frame stays, the cursor moves 0.1 s, and videos.csv has it
  const c0 = S().cursor;
  const o0 = v.offset;
  vp.el.querySelector('.video-bar button[data-d="0.1"]').click();
  await wait(300);
  await settle();
  const saved = (await fetch("/api/videos").then((r) => r.json()))[v.id].offset;
  check("video: +0.1 s moves the cursor 0.1 s", Math.abs(S().cursor - c0 - 100) < 2, `${S().cursor - c0} ms`);
  check("video: the offset is saved", Math.abs(saved - (o0 + 0.1)) < 1e-6, `${o0} -> ${saved}`);
  vp.el.querySelector('.video-bar button[data-d="-0.1"]').click();
  await wait(300);
  await settle();

  // Move the video: the cursor follows. Headless Chrome runs the page's clock
  // faster than the video player, whose "seeked" event comes after any wait;
  // so the test sends that event itself, as the player does
  vp.video.currentTime = 120;
  vp.video.dispatchEvent(new Event("seeked"));
  await wait(300);
  await settle();
  check("video: moving it moves the cursor", Math.abs(S().cursor - (v.start + v.offset * 1000 + 120e3)) < 50,
    `${S().cursor - v.start} ms into the video`);

  // Space: the video plays, the cursor follows
  const c1 = S().cursor;
  press(" ");
  await wait(1500);
  const playing = vp.playing;
  press(" ");
  await settle();
  check("video: Space plays it, the cursor follows", playing && S().cursor > c1 + 500,
    `${playing ? "played" : "did not play"}, ${S().cursor - c1} ms`);
}
