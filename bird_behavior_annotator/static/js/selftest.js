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
  check("Left: back again", S().win.start === w0.start, `${S().win.start} vs ${w0.start}`);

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

  // Overview: click near the right end moves the IMU window there
  const ov = bba.overview.plots[0];
  const before = S().win.start;
  mouse(ov.over, "mousedown", ov.over.clientWidth * 0.9);
  window.dispatchEvent(new MouseEvent("mouseup"));
  await settle();
  check("overview click moves the window", S().win.start !== before, `${before} -> ${S().win.start}`);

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

  document.querySelector('#tz button[data-v="local"]').click();
  await settle();
  check("local time", document.getElementById("imu-note").textContent.includes("local"));
  document.querySelector('#tz button[data-v="utc"]').click();

  // Put things back as they were
  [...document.querySelectorAll("#len button")].find((b) => Number(b.dataset.v) === lenBefore)?.click();
  await settle();
  console.log(`SELFTEST DONE ${failed} failed`);
}
