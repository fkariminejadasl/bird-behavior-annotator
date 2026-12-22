// The "?" buttons: a short explanation of each part of the page, in a box
// under the button. Click the button again, elsewhere, or Esc to close it.

const HELP = {
  map: `<b>Map</b>: where the bird was.
    <ul>
    <li><b>One bird</b>: each dot is a GPS fix, coloured by the most common label of its burst;
      a dark ring: the burst has more labels; grey: no label. In full colour: the <b>trail</b>,
      the fixes before the cursor (1 h, 6 h, 1 day, or from the overview's start). Faded: the
      track after the cursor, to the overview's end (none with Trail none).
      The thick line: where the bird was during the IMU window. The orange dot: the cursor.</li>
    <li>Records between fixes: on the straight line between the fix before and after, if at
      most 30 min apart; else at a fix at most 60 s away; else no position.</li>
    <li><b>All birds</b>: every bird with a fix within 30 min of the cursor, where it was then,
      coloured by the label of its last fix (grey if older than 30 min); the focus bird has a
      black ring. A white dot with a grey ring: <b>last seen</b>, no fix within 30 min but one
      in its trail; it sits at its last fix. Other birds are not shown.</li>
    <li>Hover a dot: the labels of its burst, as coloured blocks. Click a dot: the IMU window goes
      there; a dot of another bird: that bird becomes the focus bird.</li>
    <li><b>Colour</b>: by your label, GT or pred; best: yours, else GT, else pred.</li>
    </ul>`,
  nav: `<b>Whole recording</b>: the bird's whole recording, from left to right.
    <ul>
    <li>Colour: the most common label in each stretch of time (yours, else GT, else pred);
      grey: records without a label; light: no records. The orange tick: the IMU window.</li>
    <li>The <b>blue box</b> is the time the overview below shows (1 day at first). Outside it the
      strip is darker.</li>
    <li>Click: the box and the IMU window go there; the IMU plot is centred on the click.
      Drag the box to move it; drag its edges, or turn the mouse wheel over it, to make it
      longer or shorter.</li>
    </ul>`,
  overview: `<b>Overview</b>: the time of the blue box in the strip above.
    <ul>
    <li><b>speed</b>: GPS speed of each fix, m/s. <b>altitude</b>: GPS height of each fix, m (only
      if the CSV has it). <b>movement</b>: how much the acceleration changes within each second
      (the spread of x, y and z, in g): near 0 at rest or in smooth soaring flight, high when
      flapping, walking or pecking.</li>
    <li>The <b>orange box</b>: the clock time the IMU window covers. With gaps squeezed, 10 s of
      data can span hours, so the box can be wide. The <b>blue band</b>: your selection.</li>
    <li>Click or drag: the IMU plot is centred there. Shift+drag: select a long stretch, to label
      it at once.</li>
    </ul>`,
  imu: `<b>IMU window</b>: the accelerometer, record by record.
    <ul>
    <li>x (red), y (green), z (blue), in g, for 10 s of data (buttons and mouse wheel: other
      lengths). A gap between bursts is drawn as 0.5 s; the dashed line says how long it was,
      and the speed and altitude of the next fix.</li>
    <li>Lanes above: <b>annotation</b> (your labels), <b>GT</b> (labels that came with the data),
      <b>pred</b> (the model's; paler where it is less sure).</li>
    <li>Click: the cursor (black line). Drag: select records (blue band). Double-click: select
      the burst. Keys: &larr; &rarr; half a window, Shift+&larr; &rarr; the burst before or after,
      Space: play.</li>
    </ul>`,
  label: `<b>Label</b>: select records, then give them a label.
    <ul>
    <li>Select: drag in the IMU plot, double-click a burst, or Shift+drag in the overview.</li>
    <li>Then a key 0-9 or a button: the number is the class code, as in the CSV files and the
      export. Delete: erase. G, P: the GT or pred labels become yours. Ctrl+Z: undo.</li>
    <li>Snap: the selection covers whole records, or whole seconds.</li>
    <li>Saved at each change, in labels_&lt;your name&gt;.sqlite in the dataset folder.
      Export&hellip;: a CSV of the records with your labels, for training.</li>
    </ul>`,
};

let open = null; // the button whose box is open

function close() {
  const box = document.getElementById("help-box");
  if (box) box.remove();
  open = null;
}

export function setupHelp() {
  for (const button of document.querySelectorAll("button.help")) {
    button.title = "What is this?";
    button.addEventListener("click", (e) => {
      e.stopPropagation();
      if (open === button) {
        close();
        return;
      }
      close();
      const box = document.createElement("div");
      box.id = "help-box";
      box.innerHTML = HELP[button.dataset.help];
      document.body.appendChild(box);
      const r = button.getBoundingClientRect();
      const left = Math.min(r.left, window.innerWidth - box.offsetWidth - 10);
      const below = r.bottom + 6 + box.offsetHeight < window.innerHeight;
      box.style.left = `${Math.max(10, left)}px`;
      box.style.top = `${below ? r.bottom + 6 : Math.max(10, r.top - box.offsetHeight - 6)}px`;
      open = button;
      button.blur();
    });
  }
  document.addEventListener("click", (e) => {
    if (open && !e.target.closest("#help-box")) close();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
  });
}
