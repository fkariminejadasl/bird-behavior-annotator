// Times shown in UTC or in Dutch time; all times inside are ms since 1970 UTC.

const ZONES = { utc: "UTC", local: "Europe/Amsterdam" };
let zone = "UTC";
const formats = {};

export function setZone(name) { zone = ZONES[name] || "UTC"; }
export function zoneName() { return zone === "UTC" ? "UTC" : "local"; }
export function ianaZone() { return zone; }

function parts(ms) {
  if (!formats[zone]) {
    formats[zone] = new Intl.DateTimeFormat("en-GB", {
      timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    });
  }
  const p = {};
  for (const x of formats[zone].formatToParts(new Date(ms))) p[x.type] = x.value;
  return p;
}

function fraction(ms, decimals) {
  if (!decimals) return "";
  const f = (((ms % 1000) + 1000) % 1000) / 1000;
  return f.toFixed(decimals).slice(1);
}

// 2013-05-28 10:02:50.15
export function dateTime(ms, decimals = 0) {
  const p = parts(ms);
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}${fraction(ms, decimals)}`;
}

export function date(ms) {
  const p = parts(ms);
  return `${p.year}-${p.month}-${p.day}`;
}

// 10:02:50.15
export function clock(ms, decimals = 0) {
  const p = parts(ms);
  return `${p.hour}:${p.minute}:${p.second}${fraction(ms, decimals)}`;
}

// 0.8 s, 12 s, 5 min 12 s, 2 h 3 min, 3 d 4 h
export function duration(ms) {
  const s = ms / 1000;
  if (s < 10) return `${s.toFixed(1)} s`;
  if (s < 60) return `${Math.round(s)} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${Math.round(s - 60 * m)} s`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} h ${m - 60 * h} min`;
  const d = Math.floor(h / 24);
  return `${d} d ${h - 24 * d} h`;
}
