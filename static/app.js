"use strict";

// Modes: "giant" (first suggestion, circle bigger than the screen), "feed" (an open circle with
// the other bubbles around it), "list" (one category's events), "idle" (nothing left to suggest).
const ui = { mode: "giant", openCat: null, current: null, shown: [], busy: false, slots: {}, listCat: null, expanded: new Set() };
let data = null;

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const HEADER = 56;
const MOVE_MS = 420;

// ---------- data ----------

async function api(method, path, body) {
  const response = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  if (!response.ok) throw new Error(`${method} ${path}: ${response.status}`);
  return response.json();
}

const category = (key) => data.categories.find((c) => c.key === key);
const isDone = (event) => event.id in data.signups || event.id in data.skips;
const remaining = () => data.events.filter((event) => !isDone(event));

function nextEvent() {
  const left = remaining();
  if (!left.length) return null;
  const lastTwo = ui.shown.slice(-2);
  if (lastTwo.length === 2 && lastTwo[0] === lastTwo[1]) {
    const different = left.find((event) => event.category !== lastTwo[0]);
    if (different) return different;
  }
  return left[0];
}

// ---------- geometry ----------

function viewport() {
  return { w: window.innerWidth, h: window.innerHeight };
}

function openCircle(mode) {
  const { w, h } = viewport();
  if (mode === "giant" || mode === "list") {
    return { x: w / 2, y: h / 2, d: Math.hypot(w, h) * 1.06 };
  }
  const d = Math.min(w * 0.94, (h - HEADER) * 0.62, 640);
  return { x: w / 2, y: HEADER + (h - HEADER) / 2, d };
}

function mulberry32(seed) {
  return function () {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Place one slot per category outside the open circle and the header, spread out.
function packSlots() {
  const { w, h } = viewport();
  const hole = openCircle("feed");
  const k = Math.min(1.5, Math.max(0.8, Math.min(w, h) / 400));
  let scale = 1;
  for (let attempt = 0; attempt < 10; attempt++, scale *= 0.9) {
    const random = mulberry32(7);
    const minD = 38 * k * scale;
    const maxD = 108 * k * scale;
    const order = [...data.categories].sort((a, b) => b.weight - a.weight);
    const high = order[0]?.weight ?? 1;
    const low = order[order.length - 1]?.weight ?? 0;
    const placed = [];
    let ok = true;
    for (const cat of order) {
      // Spread sizes across the range: the best-fitting category is biggest, the weakest smallest.
      const d = minD + (maxD - minD) * Math.pow((cat.weight - low) / (high - low || 1), 0.8);
      const r = d / 2;
      let best = null;
      for (let i = 0; i < 700; i++) {
        const x = r + 6 + random() * (w - d - 12);
        const y = HEADER + r + 4 + random() * (h - HEADER - d - 10);
        let clearance = Math.hypot(x - hole.x, y - hole.y) - hole.d / 2 - r - 10;
        for (const other of placed) clearance = Math.min(clearance, Math.hypot(x - other.x, y - other.y) - r - other.d / 2 - 8);
        // Spread out, but not so far that neighbours never meet while floating.
        const score = Math.min(clearance, 26);
        if (clearance >= 0 && (!best || score > best.score)) best = { x, y, d, clearance, score };
      }
      if (!best) { ok = false; break; }
      placed.push({ key: cat.key, ...best });
    }
    if (ok) {
      ui.slots = Object.fromEntries(placed.map((slot) => [slot.key, slot]));
      return;
    }
  }
  // The window is too small to keep every bubble clear of the circle: stack them along the bottom.
  data.categories.forEach((cat, i) => {
    const d = 40;
    ui.slots[cat.key] = { x: 26 + (i % Math.floor(w / 46)) * 46, y: h - 26 - Math.floor(i / Math.floor(w / 46)) * 46, d };
  });
}

// ---------- bubbles ----------

function buildBubbles() {
  const root = $("bubbles");
  root.innerHTML = "";
  const random = mulberry32(42);
  for (const cat of data.categories) {
    const bubble = document.createElement("button");
    bubble.type = "button";
    bubble.className = "bubble instant";
    bubble.dataset.cat = cat.key;
    bubble.style.setProperty("--c", cat.color);
    physics.bodies[cat.key] = { ox: 0, oy: 0, vx: 0, vy: 0, heading: random() * Math.PI * 2, frozenUntil: 0, el: bubble };
    bubble.setAttribute("aria-label", `${cat.label}: see all suggestions`);
    bubble.innerHTML = `<span class="label">${cat.label}</span>`;
    bubble.addEventListener("click", () => onBubble(cat.key));
    root.appendChild(bubble);
  }
}

// Where the open circle's category name sits, in page coordinates.
function labelSpot(mode, circle) {
  if (mode === "giant" || mode === "list") return { y: 72, size: 15 };
  return { y: circle.y - circle.d * 0.39, size: Math.max(13, circle.d / 26) };
}

function placeBubbles() {
  document.body.dataset.mode = ui.mode;
  for (const bubble of document.querySelectorAll(".bubble")) {
    const key = bubble.dataset.cat;
    const open = key === ui.openCat;
    const geometry = open ? openCircle(ui.mode) : ui.slots[key];
    if (!geometry) continue;
    const top = geometry.y - geometry.d / 2;
    bubble.style.left = `${geometry.x - geometry.d / 2}px`;
    bubble.style.top = `${top}px`;
    bubble.style.width = bubble.style.height = `${geometry.d}px`;
    const body = physics.bodies[key];
    if (open || bubble.classList.contains("open") !== open) {
      // Growing or shrinking: hold still while the size and place animate.
      Object.assign(body, { ox: 0, oy: 0, vx: 0, vy: 0, frozenUntil: performance.now() + MOVE_MS + 40 });
      bubble.style.translate = "0px 0px";
    }
    bubble.classList.toggle("open", open);
    bubble.tabIndex = open && ui.mode !== "feed" ? -1 : 0;
    const label = bubble.querySelector(".label");
    if (open) {
      const spot = labelSpot(ui.mode, geometry);
      label.style.top = `${spot.y - top}px`;
      label.style.fontSize = `${spot.size}px`;
      label.style.transform = "translateY(-50%)";
    } else {
      label.style.top = `${geometry.d / 2}px`;
      const fit = (geometry.d * 0.84) / (0.68 * label.textContent.length);
      label.style.fontSize = `${Math.max(10, Math.min(17, geometry.d / 5.2, fit))}px`;
      label.style.transform = "translateY(-50%)";
    }
    const empty = !data.events.some((event) => event.category === key && !isDone(event));
    bubble.classList.toggle("spent", empty && !open);
  }
}


// ---------- floating: each bubble wanders near its slot and bumps off the others ----------

const physics = { bodies: {}, last: 0, running: false, bumps: 0, still: window.matchMedia("(prefers-reduced-motion: reduce)").matches };

function stepPhysics(now) {
  const dt = Math.min(3, (now - (physics.last || now)) / 16.7);
  physics.last = now;
  const { w, h } = viewport();
  const live = [];
  for (const [key, body] of Object.entries(physics.bodies)) {
    const slot = ui.slots[key];
    if (key === ui.openCat || !slot || now < body.frozenUntil) continue;
    // A slow random wander, a soft pull home, and a little drag.
    body.heading += (Math.random() - 0.5) * 0.25 * dt;
    body.vx += Math.cos(body.heading) * 0.016 * dt - body.ox * 0.0005 * dt;
    body.vy += Math.sin(body.heading) * 0.016 * dt - body.oy * 0.0005 * dt;
    body.vx *= Math.pow(0.985, dt);
    body.vy *= Math.pow(0.985, dt);
    const speed = Math.hypot(body.vx, body.vy);
    if (speed > 0.55) { body.vx *= 0.55 / speed; body.vy *= 0.55 / speed; }
    body.ox += body.vx * dt;
    body.oy += body.vy * dt;
    live.push({ body, r: slot.d / 2, slot });
  }
  const pos = (item) => ({ x: item.slot.x + item.body.ox, y: item.slot.y + item.body.oy });

  // Bubble against bubble: push apart and bounce.
  for (let i = 0; i < live.length; i++) {
    for (let j = i + 1; j < live.length; j++) {
      const a = live[i], b = live[j];
      const pa = pos(a), pb = pos(b);
      const dx = pb.x - pa.x, dy = pb.y - pa.y;
      const dist = Math.hypot(dx, dy) || 0.01;
      const overlap = a.r + b.r + 3 - dist;
      if (overlap <= 0) continue;
      const nx = dx / dist, ny = dy / dist;
      a.body.ox -= nx * overlap / 2; a.body.oy -= ny * overlap / 2;
      b.body.ox += nx * overlap / 2; b.body.oy += ny * overlap / 2;
      const closing = (b.body.vx - a.body.vx) * nx + (b.body.vy - a.body.vy) * ny;
      if (closing < 0) {
        if (-closing > 0.1) physics.bumps += 1;
        const impulse = -closing * 0.9;
        a.body.vx -= nx * impulse; a.body.vy -= ny * impulse;
        b.body.vx += nx * impulse; b.body.vy += ny * impulse;
        if (-closing > 0.35) sound.bump();
      }
    }
  }

  // Against the open circle, the header and the window edges.
  const hole = ui.mode === "feed" && ui.openCat ? openCircle("feed") : null;
  for (const item of live) {
    const { body, r, slot } = item;
    let p = pos(item);
    if (hole) {
      const dx = p.x - hole.x, dy = p.y - hole.y;
      const dist = Math.hypot(dx, dy) || 0.01;
      const overlap = hole.d / 2 + r + 6 - dist;
      if (overlap > 0) {
        const nx = dx / dist, ny = dy / dist;
        body.ox += nx * overlap; body.oy += ny * overlap;
        const into = body.vx * nx + body.vy * ny;
        if (into < 0) { body.vx -= 1.8 * into * nx; body.vy -= 1.8 * into * ny; }
      }
    }
    p = pos(item);
    if (p.x - r < 4) { body.ox += 4 - (p.x - r); body.vx = Math.abs(body.vx); }
    if (p.x + r > w - 4) { body.ox -= p.x + r - (w - 4); body.vx = -Math.abs(body.vx); }
    if (p.y - r < HEADER) { body.oy += HEADER - (p.y - r); body.vy = Math.abs(body.vy); }
    if (p.y + r > h - 4) { body.oy -= p.y + r - (h - 4); body.vy = -Math.abs(body.vy); }
    body.el.style.translate = `${body.ox.toFixed(1)}px ${body.oy.toFixed(1)}px`;
  }
}

function runPhysics(now) {
  if (document.hidden || physics.still) { physics.running = false; return; }
  stepPhysics(now);
  requestAnimationFrame(runPhysics);
}

function startPhysics() {
  if (physics.running || physics.still) return;
  physics.running = true;
  physics.last = 0;
  requestAnimationFrame(runPhysics);
}
window.foragePhysics = physics;
document.addEventListener("visibilitychange", () => { if (!document.hidden) startPhysics(); });

// ---------- sounds: small synthesized blips, no files ----------

const sound = (() => {
  let context = null;
  let on = localStorage.getItem("forage-sound") !== "off";
  let lastBump = 0;
  function ctx() {
    if (!on) return null;
    if (!context) {
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context) return null;
      context = new Context();
    }
    if (context.state === "suspended") context.resume();
    return context;
  }
  // One note: a pitch that glides from `from` to `to` over `length` seconds.
  function tone({ from, to = from, length = 0.12, type = "sine", volume = 0.18, delay = 0 }) {
    const c = ctx();
    if (!c || c.state !== "running" && c.state !== "suspended") return;
    const start = c.currentTime + delay;
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(from, start);
    osc.frequency.exponentialRampToValueAtTime(to, start + length);
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(volume, start + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
    osc.connect(gain).connect(c.destination);
    osc.start(start);
    osc.stop(start + length + 0.02);
  }
  return {
    get on() { return on; },
    set on(value) { on = value; localStorage.setItem("forage-sound", value ? "on" : "off"); },
    unlock() { ctx(); },
    yes() { tone({ from: 660, length: 0.11, type: "triangle", volume: 0.2 }); tone({ from: 990, length: 0.22, type: "triangle", volume: 0.2, delay: 0.09 }); },
    no() { tone({ from: 420, to: 190, length: 0.16, volume: 0.16 }); },
    swap() { tone({ from: 300, to: 520, length: 0.14, volume: 0.1, delay: 0.05 }); },
    open() { tone({ from: 380, to: 760, length: 0.12, volume: 0.14 }); },
    close() { tone({ from: 700, to: 340, length: 0.12, volume: 0.12 }); },
    tap() { tone({ from: 900, to: 600, length: 0.05, volume: 0.08 }); },
    bump() {
      // Only when the person has already interacted, and rarely, so the floating stays quiet.
      if (!context || context.state !== "running") return;
      const now = performance.now();
      if (now - lastBump < 350) return;
      lastBump = now;
      tone({ from: 240 + Math.random() * 120, to: 180, length: 0.06, volume: 0.035 });
    },
  };
})();

// ---------- the open suggestion ----------

const dateFormat = new Intl.DateTimeFormat("en-US", { weekday: "short", day: "numeric", month: "short" });
const timeFormat = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });

function when(event) {
  const start = new Date(event.start);
  return `${dateFormat.format(start)} · ${timeFormat.format(start)}`;
}
const away = (event) => (event.distance_km < 1.5 ? "near home" : `${event.distance_km} km from home`);
const price = (event) => (event.price_usd ? `$${event.price_usd}` : "Free");
const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
const chips = (event, count) => `<div class="chips">${event.reasons.slice(0, count).map((r) => `<span class="chip">${escapeHtml(r)}</span>`).join("")}</div>`;

function layoutCard() {
  const card = $("card");
  const yes = $("yes");
  const no = $("no");
  const { w, h } = viewport();
  if (ui.mode === "giant") {
    const width = Math.min(w - 48, 560);
    Object.assign(card.style, { left: `${(w - width) / 2}px`, top: "96px", width: `${width}px`, height: `${h - 96 - 116}px` });
    card.style.setProperty("--k", 1);
    const size = 72;
    for (const [button, x] of [[yes, 28], [no, w - 28 - size]]) {
      button.style.setProperty("--size", `${size}px`);
      Object.assign(button.style, { left: `${x}px`, top: `${h - 28 - size}px` });
    }
    return;
  }
  const circle = openCircle("feed");
  const width = circle.d * 0.76;
  const top = circle.y - circle.d * 0.31;
  const bottom = circle.y + circle.d * 0.21;
  Object.assign(card.style, { left: `${circle.x - width / 2}px`, top: `${top}px`, width: `${width}px`, height: `${bottom - top}px` });
  const k = Math.max(0.82, Math.min(1.25, circle.d / 380));
  card.style.setProperty("--k", k);
  card.style.setProperty("--lines", circle.d > 470 ? 4 : circle.d > 330 ? 3 : 2);
  const size = Math.max(46, Math.min(70, circle.d / 6.4));
  for (const [button, dx] of [[yes, -0.27], [no, 0.27]]) {
    button.style.setProperty("--size", `${size}px`);
    Object.assign(button.style, { left: `${circle.x + circle.d * dx - size / 2}px`, top: `${circle.y + circle.d * 0.33 - size / 2}px` });
  }
}

function fillCard(event) {
  const card = $("card");
  const label = category(event.category).label;
  card.classList.toggle("giant", ui.mode === "giant");
  if (ui.mode === "giant") {
    card.innerHTML = `
      <div class="meta">${when(event)} · ${escapeHtml(event.area_name)} · ${price(event)}</div>
      <h1>${escapeHtml(event.title)}</h1>
      ${chips(event, 4)}
      <p class="summary">${escapeHtml(event.summary)}</p>
      <p class="details">${escapeHtml(event.details)}</p>
      <dl class="facts">
        <dt>Where</dt><dd>${escapeHtml(event.venue)}, ${away(event)}</dd>
        <dt>Host</dt><dd>${escapeHtml(event.host)}</dd>
        <dt>Group</dt><dd>${escapeHtml(event.group_size)}${event.first_timer_friendly ? " · first-timers welcome" : ""}</dd>
      </dl>
      <button class="more" type="button">Explore more in ${label}</button>`;
  } else {
    card.innerHTML = `
      <div class="meta">${when(event)} · ${escapeHtml(event.area_name)} · ${price(event)}</div>
      <h1>${escapeHtml(event.title)}</h1>
      ${chips(event, 3)}
      <p class="summary">${escapeHtml(event.summary)}</p>
      <button class="more" type="button">Explore more in ${label}</button>`;
  }
  card.querySelector(".more").addEventListener("click", () => openList(event.category));
  // Drop summary lines until everything fits inside the circle.
  if (ui.mode === "feed") {
    let lines = Number(card.style.getPropertyValue("--lines")) || 3;
    while (card.scrollHeight > card.clientHeight + 1 && lines > 1) card.style.setProperty("--lines", --lines);
  }
}

function showCard(visible) {
  $("card").classList.toggle("show", visible);
  $("yes").classList.toggle("show", visible);
  $("no").classList.toggle("show", visible);
}

function present(event) {
  ui.current = event;
  if (event) ui.shown.push(event.category);
  $("empty").hidden = Boolean(event);
  if (!event) return;
  layoutCard();
  fillCard(event);
  showCard(true);
}

async function decide(choice) {
  if (ui.busy || !ui.current || (ui.mode !== "giant" && ui.mode !== "feed")) return;
  ui.busy = true;
  const event = ui.current;
  data[choice === "signup" ? "signups" : "skips"][event.id] = new Date().toISOString();
  api("POST", `/api/events/${encodeURIComponent(event.id)}/${choice}`).then(applyServerState).catch(console.error);
  updateGoing();

  if (choice === "signup") sound.yes(); else sound.no();
  if (choice === "signup") {
    $("stamp").classList.add("show");
    await wait(320);
  }
  showCard(false);
  await wait(130);
  $("stamp").classList.remove("show");

  const next = nextEvent();
  if (!next) {
    ui.mode = "idle";
    ui.openCat = null;
    placeBubbles();
    await wait(MOVE_MS);
    present(null);
  } else if (next.category !== ui.openCat || ui.mode === "giant") {
    ui.mode = "feed";
    ui.openCat = next.category;
    placeBubbles();
    sound.swap();
    await wait(MOVE_MS);
    present(next);
  } else {
    const bubble = document.querySelector(`.bubble[data-cat="${next.category}"]`);
    bubble.classList.add("pulse");
    await wait(170);
    bubble.classList.remove("pulse");
    await wait(60);
    present(next);
  }
  ui.busy = false;
}

// ---------- one category's list ----------

function onBubble(key) {
  if (ui.busy) return;
  if (ui.mode === "list") return;
  openList(key);
}

async function openList(key) {
  if (ui.busy) return;
  ui.busy = true;
  showCard(false);
  $("empty").hidden = true;
  ui.mode = "list";
  ui.listCat = key;
  ui.openCat = key;
  sound.open();
  placeBubbles();
  renderList();
  $("list").hidden = false;
  $("list").scrollTop = 0;
  await wait(MOVE_MS - 120);
  $("list").classList.add("show");
  $("list-back").focus({ preventScroll: true });
  ui.busy = false;
}

async function closeList() {
  if (ui.busy || ui.mode !== "list") return;
  ui.busy = true;
  $("list").classList.remove("show");
  sound.close();
  await wait(140);
  $("list").hidden = true;
  let event = ui.current && !isDone(ui.current) ? ui.current : null;
  if (!event) {
    event = nextEvent();
  } else {
    ui.shown.pop();
  }
  ui.mode = event ? "feed" : "idle";
  ui.openCat = event ? event.category : null;
  placeBubbles();
  await wait(MOVE_MS);
  present(event);
  ui.busy = false;
}

function renderList() {
  const items = data.events.filter((event) => event.category === ui.listCat);
  $("list-items").innerHTML = items.map((event) => {
    const going = event.id in data.signups;
    const skipped = event.id in data.skips;
    const open = ui.expanded.has(event.id);
    return `
      <li class="item${skipped ? " skipped" : ""}" data-id="${escapeHtml(event.id)}">
        <div class="row">
          <div class="main">
            <div class="meta">${when(event)} · ${escapeHtml(event.area_name)} · ${price(event)}</div>
            <h3>${escapeHtml(event.title)}</h3>
            ${chips(event, 4)}
          </div>
          <span class="match" title="How well this fits your preferences, compared with your best match">${event.match}%</span>
        </div>
        <p class="summary">${escapeHtml(event.summary)}</p>
        ${open ? `<p class="details">${escapeHtml(event.details)}</p>
          <p class="details">${escapeHtml(event.venue)}, ${away(event)} · Host: ${escapeHtml(event.host)} · ${escapeHtml(event.group_size)}${event.first_timer_friendly ? " · first-timers welcome" : ""}</p>
          <a class="raw" href="/api/events/${encodeURIComponent(event.id)}" target="_blank" rel="noopener">Event record</a>` : ""}
        <div class="actions">
          <button class="in" type="button" data-act="signup" aria-pressed="${going}">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>${going ? "Going" : "I'm in"}</button>
          <button class="out" type="button" data-act="skip" aria-pressed="${skipped}">${skipped ? "Passed · undo" : "Pass"}</button>
          <button class="toggle" type="button" data-act="details" aria-expanded="${open}">${open ? "Less" : "More"}</button>
        </div>
      </li>`;
  }).join("");
}

$("list-items").addEventListener("click", async (clickEvent) => {
  const button = clickEvent.target.closest("button[data-act]");
  if (!button) return;
  const id = button.closest(".item").dataset.id;
  const act = button.dataset.act;
  if (act === "details") {
    ui.expanded.has(id) ? ui.expanded.delete(id) : ui.expanded.add(id);
    renderList();
    return;
  }
  const bucket = act === "signup" ? "signups" : "skips";
  const undo = id in data[bucket];
  if (undo) sound.tap(); else if (act === "signup") sound.yes(); else sound.no();
  if (undo) {
    delete data[bucket][id];
  } else {
    data[bucket][id] = new Date().toISOString();
    delete data[act === "signup" ? "skips" : "signups"][id];
  }
  renderList();
  updateGoing();
  applyServerState(await api(undo ? "DELETE" : "POST", `/api/events/${encodeURIComponent(id)}/${act}`));
});

// ---------- sheets ----------

function updateGoing() {
  $("going-count").textContent = Object.keys(data.signups).length;
}

function openSheet(title, html, onReady) {
  $("sheet-title").textContent = title;
  $("sheet-body").innerHTML = html;
  $("sheet").hidden = false;
  $("backdrop").hidden = false;
  if (onReady) onReady($("sheet-body"));
  $("sheet-close").focus({ preventScroll: true });
}

function closeSheet() {
  if (!data.profile.onboarded) return;
  $("sheet").hidden = true;
  $("backdrop").hidden = true;
}

function showGoing() {
  const going = data.events.filter((event) => event.id in data.signups).sort((a, b) => a.start.localeCompare(b.start));
  const html = going.length
    ? `<ol class="going-list">${going.map((event) => `
        <li style="--c:${category(event.category).color}">
          <div class="main"><div class="meta">${when(event)} · ${escapeHtml(event.area_name)}</div><h3>${escapeHtml(event.title)}</h3></div>
          <button type="button" data-id="${escapeHtml(event.id)}">Cancel</button>
        </li>`).join("")}</ol>`
    : `<p class="fineprint">Nothing yet. Tap the check on a suggestion to go.</p>`;
  openSheet("Going", html, (body) => {
    body.querySelectorAll("button[data-id]").forEach((button) => button.addEventListener("click", async () => {
      delete data.signups[button.dataset.id];
      updateGoing();
      applyServerState(await api("DELETE", `/api/events/${encodeURIComponent(button.dataset.id)}/signup`));
      showGoing();
    }));
  });
}

function slider(name, label, value, hint, color) {
  return `<div class="field" ${color ? `style="--c:${color}"` : ""}>
    <label for="f-${name}">${label}<output id="o-${name}">${value}</output></label>
    <input type="range" id="f-${name}" name="${name}" min="1" max="10" step="1" value="${value}">
    ${hint ? `<span class="hint">${hint}</span>` : ""}
  </div>`;
}

function budgetText(value) {
  const cap = data.budget_caps[value - 1];
  return cap === 0 ? "Free only" : value === 10 ? "Any price" : `Up to $${cap}`;
}

function showSettings() {
  const profile = data.profile;
  const prefs = profile.preferences;
  const onboarding = !profile.onboarded;
  const html = `
    ${onboarding ? `<p class="fineprint">Tell Forage what you're into and how far you'll go. Everything here is a 1 to 10 scale, and you can change it any time.</p>` : ""}
    <div class="field"><label for="f-name">Name</label><input type="text" id="f-name" value="${escapeHtml(profile.name)}" autocomplete="given-name"></div>
    ${profile.about && !onboarding ? `<p class="fineprint">${escapeHtml(profile.about)}</p>` : ""}
    <div class="field"><label for="f-home">Home area</label>
      <select id="f-home">${data.places.map((place) => `<option value="${place.key}"${place.key === profile.home_area ? " selected" : ""}>${escapeHtml(place.name)}</option>`).join("")}</select></div>
    <fieldset class="field travel">
      <legend>How far will you go?</legend>
      ${data.travel.map((option) => `
        <label class="travel-option">
          <input type="radio" name="travel" value="${option.key}"${option.key === (prefs.travel || "city") ? " checked" : ""}>
          <span><b>${option.label}</b><small>${escapeHtml(option.hint)}</small></span>
        </label>`).join("")}
    </fieldset>
    ${slider("new_experiences", "New experiences", prefs.new_experiences, "1: stick to what I already like. 10: surprise me.")}
    <div class="field">
      <label for="f-budget">Budget per event<output id="o-budget">${budgetText(prefs.budget)}</output></label>
      <input type="range" id="f-budget" name="budget" min="1" max="10" step="1" value="${prefs.budget}">
    </div>
    <h3 class="group-title">What you're into</h3>
    ${data.categories.map((cat) => `
      <div class="field cat-row" style="--c:${cat.color}">
        <label for="f-cat-${cat.key}"><span><span class="dot"></span>${cat.label}</span></label>
        <input type="range" id="f-cat-${cat.key}" data-cat="${cat.key}" min="1" max="10" step="1" value="${prefs.categories[cat.key] ?? 5}">
        <output id="o-cat-${cat.key}">${prefs.categories[cat.key] ?? 5}</output>
      </div>`).join("")}
    <div class="sheet-actions">
      ${onboarding ? `<button class="primary" type="button" id="start">Start</button>` : ""}
      <button type="button" id="reset-sample">Use the sample person (Priya)</button>
      ${onboarding ? "" : `<button type="button" id="reset-blank">Set up from scratch</button>`}
    </div>
    <p class="fineprint">Events are made-up samples, not real listings. <a href="/sample-events.json" target="_blank" rel="noopener">See all of them</a>.</p>`;

  openSheet(onboarding ? "Set up your profile" : "Settings", html, (body) => {
    let timer = null;
    const pending = { preferences: { categories: {} } };
    const push = () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const body = JSON.parse(JSON.stringify(pending));
        pending.preferences = { categories: {} };
        delete pending.home_area; delete pending.name;
        applyServerState(await api("PUT", "/api/profile", body), { repack: true });
      }, 250);
    };
    body.querySelectorAll("input[type=range]").forEach((input) => input.addEventListener("input", () => {
      const value = Number(input.value);
      if (input.dataset.cat) {
        pending.preferences.categories[input.dataset.cat] = value;
        $(`o-cat-${input.dataset.cat}`).textContent = value;
      } else {
        pending.preferences[input.name] = value;
        $(`o-${input.name}`).textContent = input.name === "budget" ? budgetText(value) : value;
      }
      push();
    }));
    $("f-home").addEventListener("change", (e) => { pending.home_area = e.target.value; push(); });
    body.querySelectorAll("input[name=travel]").forEach((input) => input.addEventListener("change", () => {
      pending.preferences.travel = input.value;
      sound.tap();
      push();
    }));
    $("f-name").addEventListener("change", (e) => { pending.name = e.target.value; push(); });
    $("reset-sample").addEventListener("click", () => reset("sample"));
    if (onboarding) {
      $("start").addEventListener("click", async () => {
        clearTimeout(timer);
        const body = JSON.parse(JSON.stringify(pending));
        body.name = $("f-name").value;
        body.onboarded = true;
        applyServerState(await api("PUT", "/api/profile", body), { repack: true });
        closeSheet();
        restart();
      });
    } else {
      $("reset-blank").addEventListener("click", () => reset("blank"));
    }
  });
}

async function reset(mode) {
  applyServerState(await api("POST", "/api/reset", { mode }), { repack: true });
  if (data.profile.onboarded) {
    closeSheet();
    restart();
  } else {
    showSettings();
  }
}

// ---------- state from the server ----------

function applyServerState(state, { repack = false } = {}) {
  data = state;
  updateGoing();
  if (ui.current) ui.current = data.events.find((event) => event.id === ui.current.id) || ui.current;
  if (repack) {
    packSlots();
    placeBubbles();
  }
  if (ui.mode === "list") renderList();
}

function restart() {
  $("list").classList.remove("show");
  $("list").hidden = true;
  ui.shown = [];
  const first = nextEvent();
  ui.mode = first ? "giant" : "idle";
  ui.openCat = first ? first.category : null;
  for (const bubble of document.querySelectorAll(".bubble")) bubble.classList.add("instant");
  placeBubbles();
  requestAnimationFrame(() => requestAnimationFrame(() => {
    for (const bubble of document.querySelectorAll(".bubble")) bubble.classList.remove("instant");
  }));
  present(first);
}

// ---------- wiring ----------

$("yes").addEventListener("click", () => decide("signup"));
$("no").addEventListener("click", () => decide("skip"));
$("list-back").addEventListener("click", closeList);
$("going-btn").addEventListener("click", showGoing);
$("settings-btn").addEventListener("click", showSettings);
$("sound-btn").setAttribute("aria-pressed", String(sound.on));
$("sound-btn").addEventListener("click", () => {
  sound.on = !sound.on;
  $("sound-btn").setAttribute("aria-pressed", String(sound.on));
  if (sound.on) sound.tap();
});
document.addEventListener("pointerdown", () => sound.unlock(), { once: true });
$("sheet-close").addEventListener("click", () => {
  if (!data.profile.onboarded) { $("start")?.click(); return; }
  closeSheet();
});
$("backdrop").addEventListener("click", closeSheet);
document.addEventListener("keydown", (event) => {
  if (!$("sheet").hidden) { if (event.key === "Escape") closeSheet(); return; }
  if (event.target.closest("input, select, textarea")) return;
  if (event.key === "Escape" && ui.mode === "list") closeList();
  if (event.key === "y" || event.key === "Y") decide("signup");
  if (event.key === "x" || event.key === "X" || event.key === "n" || event.key === "N") decide("skip");
});
let resizeTimer = null;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    packSlots();
    for (const bubble of document.querySelectorAll(".bubble")) bubble.classList.add("instant");
    placeBubbles();
    if (ui.current && (ui.mode === "giant" || ui.mode === "feed")) { layoutCard(); fillCard(ui.current); }
    requestAnimationFrame(() => requestAnimationFrame(() => document.querySelectorAll(".bubble").forEach((b) => b.classList.remove("instant"))));
  }, 120);
});

(async function start() {
  data = await api("GET", "/api/state");
  buildBubbles();
  packSlots();
  updateGoing();
  if (!data.profile.onboarded) {
    ui.mode = "idle";
    placeBubbles();
    showSettings();
    return;
  }
  restart();
  startPhysics();
})();
