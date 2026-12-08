// Front end of the evacuation simulation: requests steps from the model and draws the state.
// The model runs either in the local Python server (server.py) or, when the page is hosted as
// static files, in the visitor's browser (Pyodide in web/worker.js). Both answer the same requests.
// Code and comments in English; texts shown to the user in Polish.
"use strict";

// colours of the page (the same as in style.css): green = safety, red = fire and casualties,
// amber = trapped; the plan itself is neutral slate like a printed evacuation plan
const COLORS = {
  floor: "#ffffff", wall: "#1c2833", furniture: "#ddd7cb", door: "#e9edf0",
  exit: "#0b7a4b", fire: "#ef6c00", fireCore: "#ffb300", smoke: [55, 64, 74],
  detector: "rgba(37, 99, 235, 0.6)", detectorOn: "rgba(198, 40, 40, 0.8)",
  ink: "#1c2833", slate: "#5b6875", rule: "#e3e7ea", safe: "#0b7a4b", casualty: "#c62828", trapped: "#a86100",
};
// colours of the groups on the page; chosen so that none is confused with the green of the exits,
// the red of fire and casualties or the amber of trapped people (the thesis figures keep their own)
const GROUP_COLORS = { adult: "#2f5e8c", child: "#1597a6", elderly: "#7a52a8", disabled: "#c2448c" };
const FONT = '"Fira Sans", "Segoe UI", system-ui, sans-serif';
// smoke levels: lowest extinction coefficient K [1/m] of each level and its opacity on the plan
// (the same levels as SMOKE_LEVELS in simulation/toxicity.py)
const SMOKE_LIMITS = [0, 0.1, 0.5, 2, 5, 10];
const SMOKE_OPACITY = [0, 0.15, 0.35, 0.6, 0.75, 0.85];
const SPEEDS = [0.5, 1, 2, 4, 8, 16, 32];          // simulated seconds per real second
const STATE_LABELS = { waiting: "oczekuje (faza przed ruchem)", moving: "ewakuuje się", incapacitated: "ofiara" };

const $ = (id) => document.getElementById(id);
const view = $("view"), ctx = view.getContext("2d");
const chart = $("chart"), cctx = chart.getContext("2d");

let config = null, layout = null, state = null;
let background = null;                   // pre-rendered floor plan
let cell = 10;                           // pixels per cell
let playing = false, busy = false;
let series = [];                         // [{t, inside, evacuated, deaths}] for the chart
let agentsById = new Map();
let fireOrigin = null;                   // [x, y] chosen by clicking, null = scenario / random
let picking = false;

// ------------------------------------------------------------------ communication with the model
let mode = null;                         // "server" (local Python) or "browser" (Pyodide worker)
let worker = null, nextRequest = 1;
const requests = new Map();            // id -> {resolve, reject} of requests sent to the worker

async function serverAvailable() {
  if (new URLSearchParams(location.search).get("mode") === "browser") return false;
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2500);
    const response = await fetch("/api/config", { signal: controller.signal, cache: "no-store" });
    clearTimeout(timer);
    return response.ok && (response.headers.get("Content-Type") || "").includes("application/json");
  } catch (err) {
    return false;
  }
}

function startWorker() {
  return new Promise((resolve, reject) => {
    worker = new Worker("worker.js", { type: "module" });
    worker.onmessage = (event) => {
      const msg = event.data;
      if (msg.type === "progress") setLoading(msg.text);
      else if (msg.type === "ready") resolve();
      else if (msg.type === "fatal") reject(new Error(msg.text));
      else if (requests.has(msg.id)) {
        const { resolve: ok, reject: fail } = requests.get(msg.id);
        requests.delete(msg.id);
        msg.error ? fail(new Error(msg.error)) : ok(msg.data);
      }
    };
    worker.onerror = (event) => reject(new Error(event.message || "błąd wątku symulacji"));
  });
}

async function api(path, body) {
  if (mode === "browser") {
    return new Promise((resolve, reject) => {
      const id = nextRequest++;
      requests.set(id, { resolve, reject });
      worker.postMessage({ id, path, body });
    });
  }
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

function setLoading(text) {
  $("loading").hidden = !text;
  if (text) $("loading-text").textContent = text;
}

function showError(message) {
  const el = $("error");
  el.hidden = !message;
  el.textContent = message || "";
}

// ------------------------------------------------------------------ initialisation
async function init() {
  setLoading("Uruchamianie symulacji…");
  mode = (await serverAvailable()) ? "server" : "browser";
  if (mode === "browser") {
    await startWorker();
    // the browser computes several times slower than local Python: the fastest speed is not offered
    $("speed").max = SPEEDS.indexOf(16);
  }
  config = await api("/api/config");
  for (const [g, color] of Object.entries(GROUP_COLORS)) if (config.groups[g]) config.groups[g].color = color;
  // the plan's exit labels are drawn once on canvas: wait until the page font is loaded
  if (document.fonts) await document.fonts.load(`600 12px ${FONT}`).catch(() => {});
  const select = $("scenario");
  for (const [key, s] of Object.entries(config.scenarios)) {
    select.add(new Option(s.label, key));
  }
  for (const key of ["n_adults", "n_children", "n_elderly", "n_disabled", "helping_propensity"]) {
    $(key).value = config.defaults[key];
  }
  for (const key of GROUP_KEYS) {
    $(key).max = config.max_per_group ?? 100;
    $(key).addEventListener("change", () => groupCount(key));   // a typed 250 becomes 100 at once
  }
  updateHelpOut();
  buildLegend();
  await reset();
  setLoading(null);
  bindControls();
  window.addEventListener("resize", () => { prepareCanvas(); draw(); drawChart(); });
}

// legend in two labelled groups; every entry has an icon box of the same size so the texts line up,
// longer explanations are in the tooltip (title) of the entry
function buildLegend() {
  const entry = (icon, text, hint = "") =>
    `<li${hint ? ` title="${hint}"` : ""}><span class="ico">${icon}</span>${text}</li>`;
  const groups = Object.values(config.groups).map(g =>
    entry(`<i class="dot" style="background:${g.color}"></i>`, g.label));
  const states = [
    entry(`<i class="dot ring"></i>`, "czeka na start", "jeszcze nie rozpoczął ewakuacji (czas reakcji)"),
    entry(`<i class="box trapped-icon"></i>`, "uwięziony", "ogień odciął drogę do wszystkich wyjść"),
    entry(`<b class="cross">✕</b>`, "ofiara", "dawka obrażeń osiągnęła próg grupy"),
    entry(`<i class="line"></i>`, "pomoc", "dorosły prowadzi osobę, której pomaga"),
  ];
  const hazards = [
    entry(`<i class="box" style="background:${COLORS.fire}"></i>`, "ogień"),
    entry(`<i class="box smoke"></i>`, "dym", "im ciemniejszy, tym gęstszy poziom zadymienia"),
    entry(`<i class="box" style="background:${COLORS.exit}"></i>`, "wyjście"),
  ];
  const detectors = [
    entry(`<b class="detector">*</b>`, "czujka - czuwa"),
    entry(`<b class="detector on">*</b>`, "czujka - wykryła dym"),
  ];
  const ul = items => `<ul>${items.join("")}</ul>`;
  $("legend").innerHTML =
    `<div class="legend-group"><h3>Osoby</h3>${ul(groups)}${ul(states)}</div>` +
    `<div class="legend-group"><h3>Budynek i pożar</h3>${ul(hazards)}${ul(detectors)}</div>`;
}

// number of people in one group, kept between 0 and the limit given by the server (100)
const GROUP_KEYS = ["n_adults", "n_children", "n_elderly", "n_disabled"];
function groupCount(key) {
  const max = config.max_per_group ?? 100;
  const n = Math.min(max, Math.max(0, parseInt($(key).value, 10) || 0));
  $(key).value = n;
  return n;
}

function currentSettings() {
  const params = {};
  for (const key of GROUP_KEYS) params[key] = groupCount(key);
  params.helping_propensity = parseFloat($("helping_propensity").value);
  if (fireOrigin) params.fire_origin = fireOrigin;
  const scenarioParams = config.scenarios[$("scenario").value].params;
  if ("helping_propensity" in scenarioParams) delete params.helping_propensity;   // scenario decides
  // no seed is sent: the server draws a new random seed for every run
  return { scenario: $("scenario").value, params };
}

async function reset() {
  pause();
  showError("");
  try {
    const data = await api("/api/reset", currentSettings());
    layout = data.layout;
    series = [];
    updateOriginText();
    prepareCanvas();
    setState(data.state);
  } catch (err) {
    showError("Nie udało się utworzyć symulacji: " + err.message);
  }
}

// ------------------------------------------------------------------ controls
function bindControls() {
  $("btn-play").onclick = () => (playing ? pause() : play());
  $("btn-step").onclick = () => { pause(); step(parseInt($("step-size").value, 10)); };
  $("btn-reset").onclick = reset;
  $("show-detectors").onchange = draw;
  $("btn-apply").onclick = reset;
  $("speed").oninput = () => { $("speed-out").textContent = "×" + SPEEDS[$("speed").value]; };
  $("speed").oninput();
  $("helping_propensity").oninput = updateHelpOut;
  $("btn-pick").onclick = () => setPicking(!picking);
  $("btn-random-origin").onclick = () => { fireOrigin = null; setPicking(false); reset(); };
  view.addEventListener("click", pickOrigin);
  $("scenario").onchange = () => {
    fireOrigin = null;
    const p = config.scenarios[$("scenario").value].params;
    $("helping_propensity").disabled = "helping_propensity" in p;
    if ("helping_propensity" in p) $("helping_propensity").value = p.helping_propensity;
    updateHelpOut();
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { setPicking(false); return; }
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    if (e.code === "Space") { e.preventDefault(); playing ? pause() : play(); }
    else if (e.code === "ArrowRight") { pause(); step(parseInt($("step-size").value, 10)); }
    else if (e.key === "r" || e.key === "R") reset();
  });
  view.addEventListener("mousemove", showTooltip);
  view.addEventListener("mouseleave", () => { $("tooltip").hidden = true; });
}

// ------------------------------------------------------------------ choosing the fire origin
function setPicking(on) {
  picking = on;
  if (on) pause();
  $("btn-pick").classList.toggle("active", on);
  document.body.classList.toggle("picking", on);
  $("pick-hint").hidden = !on;
}

function cellAt(event) {
  const rect = view.getBoundingClientRect();
  return [Math.floor((event.clientX - rect.left) / cell), Math.floor((event.clientY - rect.top) / cell)];
}

function pickOrigin(event) {
  if (!picking) return;
  const [x, y] = cellAt(event);
  const symbol = (layout.rows[y] || "")[x];
  if (!symbol || symbol === "#" || symbol === "E") {
    showError("Pożar może wybuchnąć tylko na podłodze lub meblu, nie w ścianie ani w wyjściu.");
    return;
  }
  fireOrigin = [x, y];
  setPicking(false);
  reset();
}

function updateOriginText() {
  let how = "losowe";
  if (!layout.fire_origin) how = "brak pożaru";
  else if (fireOrigin) how = "wskazane na planie";
  else if ("fire_origin" in config.scenarios[$("scenario").value].params) how = "ze scenariusza";
  $("origin-text").textContent = how;
}

function updateHelpOut() {
  $("help-out").textContent = Math.round(parseFloat($("helping_propensity").value) * 100) + "%";
}

function play() {
  if (!state || !state.stats.running) return;
  playing = true;
  $("btn-play").textContent = "⏸ Pauza";
  loop();
}

function pause() {
  playing = false;
  $("btn-play").textContent = "▶ Start";
}

async function step(steps) {
  if (busy || !state || !state.stats.running) return;
  busy = true;
  try {
    setState(await api("/api/step", { steps }));
  } catch (err) {
    showError(err.message);
    pause();
  } finally {
    busy = false;
  }
}

// plays in real time: requests as many model steps as correspond to the elapsed time x speed
async function loop() {
  let last = performance.now(), pending = 0;
  while (playing) {
    await new Promise(r => setTimeout(r, 40));
    const now = performance.now();
    pending += (now - last) / 1000 * SPEEDS[$("speed").value] / config.time_step_s;
    last = now;
    const steps = Math.floor(pending);
    if (steps < 1) continue;
    pending -= steps;
    pending = Math.min(pending, 4);
    await step(Math.min(steps, 200));
    if (!state.stats.running) pause();
  }
}

// ------------------------------------------------------------------ state and statistics
function setState(s) {
  state = s;
  agentsById = new Map(s.agents.map(a => [a.id, a]));
  const st = s.stats;
  if (!series.length || series[series.length - 1].t !== st.time_s) {
    series.push({ t: st.time_s, inside: st.remaining, evacuated: st.evacuated, deaths: st.deaths, trapped: st.trapped });
  }
  updateStats(st);
  draw();
  drawChart();
}

const fmtS = (v) => (v === null || v === undefined) ? "-" : v.toFixed(1).replace(".", ",") + " s";

function updateStats(st) {
  $("clock").textContent = "t = " + st.time_s.toFixed(2).replace(".", ",") + " s";
  $("s-evac-time").textContent = st.running ? (st.evacuation_time_s ? "> " + Math.round(st.time_s) + " s" : "-")
                                            : fmtS(st.evacuation_time_s);
  $("s-evacuated").textContent = st.evacuated;
  $("s-deaths").textContent = st.deaths;
  $("s-remaining").textContent = st.remaining;
  $("s-trapped").textContent = st.trapped;
  $("s-survival").textContent = (st.survival_rate * 100).toFixed(1).replace(".", ",") + "%";
  $("bar-evac").style.width = (st.evacuated / st.total * 100) + "%";
  $("bar-dead").style.width = (st.deaths / st.total * 100) + "%";
  $("bar-trapped").style.width = (st.trapped / st.total * 100) + "%";
  $("s-alarm").textContent = st.alarm ? "tak (od " + Math.round(st.alarm_time_s) + " s)" : "nie";
  $("s-fire").textContent = st.fire_area_m2.toFixed(1).replace(".", ",") + " m²";
  $("s-wait-move").textContent = st.waiting + " / " + st.moving;
  $("s-pairs").textContent = st.help_pairs;
  $("s-help").textContent = st.help_acts + " / " + st.abandonments;
  $("s-mean").textContent = fmtS(st.mean_evacuation_time_s);
  $("groups").tBodies[0].innerHTML = Object.entries(st.groups).map(([g, v]) =>
    `<tr><td><i style="background:${config.groups[g].color}"></i>${config.groups[g].label}</td>` +
    `<td>${v.total}</td><td>${v.evacuated}</td><td>${v.deaths}</td><td>${v.trapped}</td></tr>`).join("");
  $("btn-play").disabled = $("btn-step").disabled = !st.running;

  const banner = $("banner");
  banner.hidden = st.running;
  if (!st.running) {
    const reason = st.remaining > 0 ? "Osiągnięto limit czasu symulacji." : "Wszyscy opuścili budynek lub zginęli.";
    const trapped = st.trapped > 0 ? ` · uwięzieni: ${st.trapped}` : "";
    banner.innerHTML = `<strong>Koniec symulacji</strong>${reason}<br>Czas ewakuacji: ${fmtS(st.evacuation_time_s)} · ` +
      `przeżycie: ${(st.survival_rate * 100).toFixed(1).replace(".", ",")}% · ofiary: ${st.deaths}${trapped}`;
  }
}

// ------------------------------------------------------------------ drawing the building
function prepareCanvas() {
  if (!layout) return;
  // the whole building must fit in the window: limited by the width left next to the legend and
  // by the height left below the toolbar (no scrolling needed to see the full plan)
  const wrap = $("canvas-wrap");
  const style = getComputedStyle(wrap);
  const padX = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
  const padY = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
  const legendBeside = style.flexDirection === "row";
  const side = legendBeside ? $("legend").offsetWidth + parseFloat(style.columnGap || 0) : 0;
  const wrapWidth = wrap.clientWidth - padX - side;
  const top = wrap.getBoundingClientRect().top + window.scrollY;
  const wrapHeight = window.innerHeight - top - padY - 18;
  // cells may be a fraction of a pixel: the plan then fills the space exactly
  cell = Math.max(4, Math.min(wrapWidth / layout.width, Math.max(240, wrapHeight) / layout.height));
  const dpr = window.devicePixelRatio || 1;
  const w = layout.width * cell, h = layout.height * cell;
  view.width = Math.round(w * dpr);
  view.height = Math.round(h * dpr);
  view.style.width = w + "px";
  view.style.height = h + "px";
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  // the static plan is drawn once, at the screen's full resolution; cell edges are rounded to
  // whole device pixels so that no seams appear between cells
  background = document.createElement("canvas");
  background.width = view.width;
  background.height = view.height;
  const b = background.getContext("2d");
  const colorOf = { ".": COLORS.floor, "#": COLORS.wall, "O": COLORS.furniture, "D": COLORS.door, "E": COLORS.exit };
  const edge = (i) => Math.round(i * cell * dpr);
  layout.rows.forEach((row, y) => {
    for (let x = 0; x < row.length; x++) {
      b.fillStyle = colorOf[row[x]];
      b.fillRect(edge(x), edge(y), edge(x + 1) - edge(x), edge(y + 1) - edge(y));
    }
  });
  b.setTransform(dpr, 0, 0, dpr, 0, 0);
  drawExitLabels(b);
}

function drawExitLabels(g) {
  g.fillStyle = "#ffffff";
  g.textAlign = "center";
  g.textBaseline = "middle";
  for (const e of layout.exits) {
    const cx = e.cells.reduce((s, c) => s + c[0], 0) / e.cells.length;
    const cy = e.cells.reduce((s, c) => s + c[1], 0) / e.cells.length;
    const vertical = e.cells.length > 1 && e.cells[0][0] === e.cells[1][0];
    const length = e.cells.length * cell - 4;
    const label = "WYJŚCIE";
    let size = Math.max(8, cell * 1.05);
    g.font = `600 ${size}px ${FONT}`;
    const width = g.measureText(label).width;
    if (width > length) size = Math.max(6, size * length / width);
    g.font = `600 ${size}px ${FONT}`;
    g.save();
    g.translate((cx + 0.5) * cell, (cy + 0.5) * cell);
    // vertical labels are turned so that the top of the letters faces the inside of the building
    if (vertical) g.rotate(cx < layout.width / 2 ? Math.PI / 2 : -Math.PI / 2);
    g.fillText(label, 0, 1);
    g.restore();
  }
}

function draw() {
  if (!layout || !state) return;
  const W = layout.width * cell, H = layout.height * cell;
  ctx.clearRect(0, 0, W, H);
  ctx.drawImage(background, 0, 0, layout.width * cell, layout.height * cell);


  // smoke: the denser the smoke level, the less transparent the cell
  const k = state.smoke_extinction, r = state.smoke_resolution;
  for (let j = 0; j < k.length; j++) {
    for (let i = 0; i < k[j].length; i++) {
      const value = k[j][i];
      let level = 0;
      while (level + 1 < SMOKE_LIMITS.length && value >= SMOKE_LIMITS[level + 1]) level++;
      if (level === 0) continue;
      const a = SMOKE_OPACITY[level];
      ctx.fillStyle = `rgba(${COLORS.smoke[0]},${COLORS.smoke[1]},${COLORS.smoke[2]},${a.toFixed(3)})`;
      ctx.fillRect(i * r * cell, j * r * cell, r * cell, r * cell);
    }
  }
  // redraw walls over smoke so the plan stays readable
  layout.rows.forEach((row, y) => {
    for (let x = 0; x < row.length; x++) {
      if (row[x] === "#" || row[x] === "E") {
        ctx.fillStyle = row[x] === "#" ? COLORS.wall : COLORS.exit;
        ctx.fillRect(x * cell, y * cell, cell, cell);
      }
    }
  });
  drawExitLabels(ctx);

  for (const [x, y] of state.fire) {
    ctx.fillStyle = COLORS.fire;
    ctx.fillRect(x * cell, y * cell, cell, cell);
    ctx.fillStyle = COLORS.fireCore;
    const f = 0.25 + 0.2 * Math.random();
    ctx.fillRect((x + f) * cell, (y + f) * cell, cell * (1 - 2 * f), cell * (1 - 2 * f));
  }

  drawDetectors();

  // fire origin marker
  if (layout.fire_origin) {
    const [ox, oy] = layout.fire_origin;
    ctx.strokeStyle = COLORS.casualty;
    ctx.lineWidth = 2;
    ctx.setLineDash([3, 2]);
    ctx.strokeRect((ox - 1) * cell, (oy - 1) * cell, 3 * cell, 3 * cell);
    ctx.setLineDash([]);
  }

  // help links
  ctx.strokeStyle = COLORS.ink;
  ctx.lineWidth = Math.max(1.5, cell * 0.18);
  for (const a of state.agents) {
    if (a.helping == null) continue;
    const b = agentsById.get(a.helping);
    if (!b) continue;
    ctx.beginPath();
    ctx.moveTo((a.x + 0.5) * cell, (a.y + 0.5) * cell);
    ctx.lineTo((b.x + 0.5) * cell, (b.y + 0.5) * cell);
    ctx.stroke();
  }

  const radius = cell * 0.62;
  for (const a of state.agents) {
    const cx = (a.x + 0.5) * cell, cy = (a.y + 0.5) * cell;
    const color = config.groups[a.group].color;
    if (a.state === "incapacitated") {
      ctx.strokeStyle = COLORS.ink;
      ctx.lineWidth = Math.max(1.5, cell * 0.2);
      ctx.beginPath();
      ctx.moveTo(cx - radius, cy - radius); ctx.lineTo(cx + radius, cy + radius);
      ctx.moveTo(cx + radius, cy - radius); ctx.lineTo(cx - radius, cy + radius);
      ctx.stroke();
      continue;
    }
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, 2 * Math.PI);
    if (a.state === "waiting") {
      ctx.fillStyle = "#fff";
      ctx.fill();
      ctx.lineWidth = Math.max(1.5, cell * 0.28);
      ctx.strokeStyle = color;
      ctx.stroke();
    } else {
      ctx.fillStyle = color;
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = "#fff";
      ctx.stroke();
    }
    // trapped: no route to any exit – dashed square around the person
    if (a.trapped) {
      ctx.strokeStyle = COLORS.trapped;
      ctx.lineWidth = Math.max(1.5, cell * 0.18);
      ctx.setLineDash([3, 2]);
      ctx.strokeRect(cx - radius - 3, cy - radius - 3, 2 * radius + 6, 2 * radius + 6);
      ctx.setLineDash([]);
    }
    // dose indicator: red ring grows with dose / threshold
    if (a.fed > 0.05) {
      ctx.beginPath();
      ctx.arc(cx, cy, radius + 2, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * Math.min(1, a.fed));
      ctx.strokeStyle = COLORS.casualty;
      ctx.lineWidth = 2;
      ctx.stroke();
    }
  }
}

// smoke detectors on the ceiling: semi-transparent "*", blue = on watch, red = smoke detected.
// Not drawn when the checkbox is off or the scenario has no detection system (no alarm).
function drawDetectors() {
  if (!$("show-detectors").checked || !state.detectors_on || !layout.detectors) return;
  ctx.save();
  ctx.font = `600 ${Math.max(12, cell * 2.4)}px ${FONT}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  layout.detectors.forEach(([x, y], i) => {
    ctx.fillStyle = state.detectors_on[i] ? COLORS.detectorOn : COLORS.detector;
    // the "*" glyph sits high in the line, so it is moved down to the centre of the cell
    ctx.fillText("*", (x + 0.5) * cell, (y + 0.5) * cell + cell * 0.45);
  });
  ctx.restore();
}

function showTooltip(event) {
  if (!state) return;
  const rect = view.getBoundingClientRect();
  const x = Math.floor((event.clientX - rect.left) / cell);
  const y = Math.floor((event.clientY - rect.top) / cell);
  const a = state.agents.find(p => p.x === x && p.y === y);
  const tip = $("tooltip");
  if (picking) {
    const symbol = (layout.rows[y] || "")[x];
    const ok = symbol && symbol !== "#" && symbol !== "E";
    if (ok) { tip.hidden = true; return; }
    tip.innerHTML = "tu nie może wybuchnąć pożar";
  } else if (!a) { tip.hidden = true; return; } else {
    const helping = a.helping != null ? "pomaga osobie #" + a.helping : (a.helped_by != null ? "otrzymuje pomoc od #" + a.helped_by : "-");
    tip.innerHTML = `<b>#${a.id} · ${config.groups[a.group].label}</b><br>` +
      `stan: ${STATE_LABELS[a.state] || a.state}${a.aware ? "" : " (nieświadomy zagrożenia)"}<br>` +
    (a.trapped ? `<b>uwięziony - ogień odciął drogę do wszystkich wyjść</b><br>` : "") +
    (a.trapped && a.fleeing ? `oddala się od ognia (otrzymuje obrażenia)<br>` : "") +
      `prędkość swobodna: ${a.speed.toFixed(2).replace(".", ",")} m/s<br>` +
      `cel: ${a.target ? "wyjście " + a.target : "-"}<br>` +
      `dawka / próg: ${(a.fed * 100).toFixed(1).replace(".", ",")}%<br>pomoc: ${helping}`;
  }
  tip.hidden = false;
  tip.style.left = (event.clientX - rect.left + 22) + "px";
  tip.style.top = (event.clientY - rect.top + 4) + "px";
}

// ------------------------------------------------------------------ chart
function drawChart() {
  const dpr = window.devicePixelRatio || 1;
  const w = chart.clientWidth, h = 170;
  chart.width = w * dpr;
  chart.height = h * dpr;
  cctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  cctx.clearRect(0, 0, w, h);
  if (!state) return;
  const pad = { l: 40, r: 120, t: 8, b: 26 };
  const total = state.stats.total;
  const tMax = Math.max(60, series.length ? series[series.length - 1].t : 0);
  const X = (t) => pad.l + (w - pad.l - pad.r) * t / tMax;
  const Y = (v) => h - pad.b - (h - pad.t - pad.b) * v / total;

  cctx.strokeStyle = COLORS.rule;
  cctx.fillStyle = COLORS.slate;
  cctx.font = `12px ${FONT}`;
  cctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = total * i / 4;
    cctx.beginPath(); cctx.moveTo(pad.l, Y(v)); cctx.lineTo(w - pad.r, Y(v)); cctx.stroke();
    cctx.textAlign = "right";
    cctx.fillText(Math.round(v), pad.l - 6, Y(v) + 4);
  }
  const tickStep = tMax > 300 ? 60 : 30;
  cctx.textAlign = "center";
  for (let t = 0; t <= tMax; t += tickStep) cctx.fillText(t + " s", X(t), h - 8);

  const lines = [["inside", COLORS.slate, "w budynku"], ["evacuated", COLORS.safe, "ewakuowani"],
                 ["deaths", COLORS.casualty, "ofiary"], ["trapped", COLORS.trapped, "uwięzieni"]];
  lines.forEach(([key, color, label], i) => {
    cctx.strokeStyle = color;
    cctx.lineWidth = 2;
    cctx.beginPath();
    series.forEach((p, j) => (j ? cctx.lineTo(X(p.t), Y(p[key])) : cctx.moveTo(X(p.t), Y(p[key]))));
    cctx.stroke();
    cctx.fillStyle = color;
    cctx.textAlign = "left";
    cctx.fillRect(w - pad.r + 14, pad.t + 10 + i * 20, 14, 3);
    cctx.fillText(label, w - pad.r + 34, pad.t + 15 + i * 20);
  });
  if (state.stats.alarm_time_s != null && state.stats.alarm_time_s <= tMax) {
    cctx.strokeStyle = COLORS.ink;
    cctx.setLineDash([3, 3]);
    cctx.beginPath(); cctx.moveTo(X(state.stats.alarm_time_s), pad.t); cctx.lineTo(X(state.stats.alarm_time_s), h - pad.b); cctx.stroke();
    cctx.setLineDash([]);
    cctx.fillStyle = COLORS.ink;
    cctx.fillText("alarm", X(state.stats.alarm_time_s) + 4, pad.t + 10);
  }
}

init().catch(err => {
  setLoading(null);
  showError("Nie udało się uruchomić symulacji: " + err.message);
});
