// chart.js — ClarityMap interactive wheel page.
// Same engine as the standalone Clarity app (ephemeris.js/house.js/renderer.js/
// map_picker.js under chart-engine/), wired up to this page's styled controls.

const PLANETS = [
  "sun", "mercury", "venus", "earth", "moon",
  "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"
];

const GLYPH_SIZE = 17;
const TZ_OFFSET_HOURS = 10;

const state = {
  seekDay: 0,
  secondsInDay: 0,
  lat: 0.0,
  lon: 0.0,
};

let eph, houseSystem, renderer;
const images = {};

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Failed to load image: ${src}`));
    img.src = src;
  });
}

async function loadAll() {
  const glyphNames = PLANETS.concat(["dec", "zodiac_wheel"]);
  const imgEntries = await Promise.all(
    glyphNames.map(async (n) => [n, await loadImage(`glyphs/${n}.png`)])
  );
  for (const [n, img] of imgEntries) images[n] = img;
  images.worldmap = await loadImage("world_map.jpg");

  const EPH_URL = "https://raw.githubusercontent.com/johnkenzie42-ctrl/life42/main/chart-engine/EPH.bin";
  const ephBuf = await fetch(EPH_URL).then(r => r.arrayBuffer());

  eph = new Ephemeris(ephBuf);
  houseSystem = new HouseSystem();
  renderer = new ChartRenderer(images, GLYPH_SIZE);
}

// ── DOM refs ───────────────────────────────────────────────────────────────

const canvas = document.getElementById("chart-canvas");
const ctx = canvas.getContext("2d");
const canvasWrap = document.getElementById("canvas-wrap");

const varDate = document.getElementById("var-date");
const varTime = document.getElementById("var-time");
const varLat = document.getElementById("var-lat");
const varLon = document.getElementById("var-lon");

function secondsToHHMM(sec) {
  sec = ((sec % 86400) + 86400) % 86400;
  const hh = Math.floor(sec / 3600);
  const mm = Math.floor((sec % 3600) / 60);
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
}

// ── Step / apply handlers ─────────────────────────────────────────────────

function stepDays(delta) {
  state.seekDay = ((state.seekDay + delta) % eph.n_days + eph.n_days) % eph.n_days;
  rerun();
}

function stepTime(deltaSeconds) {
  state.secondsInDay = ((state.secondsInDay + deltaSeconds) % 86400 + 86400) % 86400;
  varTime.value = secondsToHHMM(state.secondsInDay);
  rerun();
}

function applyTimeFromUI() {
  try {
    const s = varTime.value.trim();
    let [hh, mm] = s.split(":").map(x => parseInt(x, 10));
    hh = Math.max(0, Math.min(23, hh));
    mm = Math.max(0, Math.min(59, mm));
    state.secondsInDay = hh * 3600 + mm * 60;
    varTime.value = `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
  } catch (e) {
    varTime.value = secondsToHHMM(state.secondsInDay);
  }
  rerun();
}

function applyLatLonFromUI() {
  try {
    let lat = parseFloat(varLat.value.trim());
    let lon = parseFloat(varLon.value.trim());
    if (Number.isNaN(lat) || Number.isNaN(lon)) throw new Error("nan");
    lat = Math.max(-90.0, Math.min(90.0, lat));
    lon = Math.max(-180.0, Math.min(180.0, lon));
    state.lat = lat;
    state.lon = lon;
    varLat.value = lat.toFixed(4);
    varLon.value = lon.toFixed(4);
  } catch (e) {
    varLat.value = state.lat.toFixed(4);
    varLon.value = state.lon.toFixed(4);
  }
  rerun();
}

async function openMap() {
  const result = await openMapPicker(images.worldmap);
  if (!result) return;
  state.lat = result.lat;
  state.lon = result.lon;
  varLat.value = state.lat.toFixed(4);
  varLon.value = state.lon.toFixed(4);
  rerun();
}

// ── Phase text helpers ─────────────────────────────────────────────────────

function phaseToText(percent, waxing) {
  percent = Math.max(0.0, Math.min(100.0, percent));
  const percentPerSign = 100.0 / 6.0;

  if (waxing) {
    const signs = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo"];
    if (percent >= 100.0) return ["Waxing", "Virgo", 30.0];
    const signIndex = Math.floor(percent / percentPerSign);
    const sign = signs[signIndex];
    const percentIntoSign = percent - (signIndex * percentPerSign);
    const degInSign = (percentIntoSign / percentPerSign) * 30.0;
    return ["Waxing", sign, degInSign];
  } else {
    const signs = ["Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
    if (percent <= 0.0) return ["Waning", "Pisces", 0.0];
    let progress = 100.0 - percent;
    if (progress >= 100.0) progress = 99.999999;
    const signIndex = Math.floor(progress / percentPerSign);
    const sign = signs[signIndex];
    const percentIntoSign = progress - (signIndex * percentPerSign);
    const degInSign = (percentIntoSign / percentPerSign) * 30.0;
    return ["Waning", sign, degInSign];
  }
}

function drawPhaseBlock(x, y, name, percent, waxing, includeSign = true) {
  const [mode, sign, degInSign] = phaseToText(percent, waxing);
  const lines = [name.toUpperCase(), mode, `${percent.toFixed(1)}%`];
  if (includeSign) lines.push(`${sign} ${degInSign.toFixed(1)}°`);

  ctx.fillStyle = "#000000";
  ctx.font = "13px Arial";
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  lines.forEach((line, i) => {
    ctx.fillText(line, x, y + i * 24);
  });
}

// ── Main redraw ─────────────────────────────────────────────────────────────

let resizeTimer = null;

function scheduleRerun() {
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { resizeTimer = null; rerun(); }, 160);
}

function rerun() {
  const [yyyymm, dd] = eph.getDayDisplay(state.seekDay);
  const yyyy = Math.floor(yyyymm / 100);
  const mm = yyyymm % 100;
  varDate.value = `${String(yyyy).padStart(4, "0")}-${String(mm).padStart(2, "0")}-${String(dd).padStart(2, "0")}`;

  const frac = state.secondsInDay / 86400.0;
  const pos = eph.getPositions(state.seekDay, frac);

  const planetAngles = {};
  const planetDeclinations = {};
  const planetRA = {};
  for (const name in pos) {
    planetAngles[name] = -(pos[name].ra);
    planetDeclinations[name] = pos[name].dec;
    planetRA[name] = pos[name].ra;
  }

  if (state.lat < 0) {
    for (const name in planetDeclinations) planetDeclinations[name] = -planetDeclinations[name];
  }

  planetAngles.earth = (360.0 - (((state.lon + 180.0) % 360.0 + 360.0) % 360.0)) % 360.0;

  const hours = state.secondsInDay / 3600.0;
  const targetSunDeg = (90.0 + 15.0 * hours + 180.0) % 360.0;
  const sunNowDeg = planetAngles.sun;
  const timeShiftDeg = ((targetSunDeg - sunNowDeg) % 360.0 + 360.0) % 360.0;

  const houseAngles = houseSystem.getHouseCuspAngles(yyyy, mm, dd, state.lat, state.lon, TZ_OFFSET_HOURS) || {};
  const anchorAngles = houseSystem.getAnchorAngles(yyyy, mm, dd, state.lat, state.lon, TZ_OFFSET_HOURS) || {};

  // Match canvas backing store to its displayed size
  const rect = canvasWrap.getBoundingClientRect();
  canvas.width = Math.max(1, Math.floor(rect.width));
  canvas.height = Math.max(1, Math.floor(rect.height));

  renderer.render(ctx, canvas.width, canvas.height, {
    planetAnglesDeg: planetAngles,
    planetDeclinationsDeg: planetDeclinations,
    timeShiftDeg,
    houseAnglesDeg: Object.keys(houseAngles).length ? houseAngles : null,
    anchorAnglesDeg: Object.keys(anchorAngles).length ? anchorAngles : null,
  });

  // Phase text panel — offsets are clamped to the canvas so the blocks stay
  // fully on-screen regardless of window size or wheel size.
  const w = canvas.width, h = canvas.height;
  const cx = Math.floor(w / 2);
  const cy = Math.floor(h / 2) - 90;

  const textMargin = 55; // ctx.textAlign is "center", so this is half a block's width
  const gapY = 110;
  const blockHeight = 4 * 24; // up to 4 lines per block, 24px each

  let leftX = Math.max(textMargin, cx - 480);
  let rightX = Math.min(w - textMargin, cx + 480);

  let topY = cy - 170;
  topY = Math.max(15, topY);
  topY = Math.min(topY, h - 15 - gapY - blockHeight);
  topY = Math.max(15, topY);

  if (pos.mercury && pos.mercury.phase !== null) {
    drawPhaseBlock(leftX, topY, "Mercury", pos.mercury.phase, pos.mercury.waxing, true);
  }
  if (pos.venus && pos.venus.phase !== null) {
    drawPhaseBlock(leftX, topY + gapY, "Venus", pos.venus.phase, pos.venus.waxing, true);
  }
  if (pos.moon && pos.moon.phase !== null) {
    drawPhaseBlock(rightX, topY, "Moon", pos.moon.phase, pos.moon.waxing, true);
  }
  if (pos.mars && pos.mars.phase !== null) {
    drawPhaseBlock(rightX, topY + gapY, "Mars", pos.mars.phase, pos.mars.waxing, false);
  }
}

// ── Boot ─────────────────────────────────────────────────────────────────

async function main() {
  const loadingEl = document.getElementById("loading");
  try {
    await loadAll();
  } catch (e) {
    loadingEl.textContent = `Failed to load: ${e.message}`;
    return;
  }
  loadingEl.remove();

  document.getElementById("btn-step-min60").addEventListener("click", () => stepTime(-3600));
  document.getElementById("btn-step-min5").addEventListener("click", () => stepTime(-300));
  document.getElementById("btn-step-plus5").addEventListener("click", () => stepTime(300));
  document.getElementById("btn-step-plus60").addEventListener("click", () => stepTime(3600));

  varTime.addEventListener("keydown", (e) => { if (e.key === "Enter") applyTimeFromUI(); });
  varLat.addEventListener("keydown", (e) => { if (e.key === "Enter") applyLatLonFromUI(); });
  varLon.addEventListener("keydown", (e) => { if (e.key === "Enter") applyLatLonFromUI(); });

  document.getElementById("btn-map").addEventListener("click", openMap);

  document.getElementById("btn-day-minus").addEventListener("click", () => stepDays(-1));
  document.getElementById("btn-day-plus").addEventListener("click", () => stepDays(1));
  document.getElementById("btn-month-minus").addEventListener("click", () => stepDays(-30));
  document.getElementById("btn-month-plus").addEventListener("click", () => stepDays(30));
  document.getElementById("btn-year-minus").addEventListener("click", () => stepDays(-365));
  document.getElementById("btn-year-plus").addEventListener("click", () => stepDays(365));
  document.getElementById("btn-dec-minus").addEventListener("click", () => stepDays(-3650));
  document.getElementById("btn-dec-plus").addEventListener("click", () => stepDays(3650));

  new ResizeObserver(scheduleRerun).observe(canvasWrap);

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey && (e.key === "r" || e.key === "Enter")) { e.preventDefault(); rerun(); }
  });

  rerun();
}

main();
