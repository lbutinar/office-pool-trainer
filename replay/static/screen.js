// Table screen: asks the server what each camera is doing and shows the right stream with its caption.
// By default it shows the table live and, when the server reports that a shot has ended, plays the shot back
// (the `shot` streams, in step on every camera), then returns to live by itself. The fixed delay of stage 1
// (key d) and live only (key l) are still there. NO SIGNAL when a camera is gone. After a deploy the server
// restarts; the page reconnects and reloads itself so new page code is picked up.
// Under the table, the strip shows what the table is doing (games.py): a QR code for the phone remote while
// it is free, the game being set up, the players and today's tally during a game, and the result after it.
// What just happened (a pot, a foul, a replay, a win) gets a short animation, and a sound if the remote's
// sound switch is on (effects.js).
"use strict";

const POLL_MS = 250; // a replay starts at most this long after the server found the shot

// view: "shots" (live, and every shot replayed), "delay" (everything `delay` seconds late) or "live".
const mode = { view: "shots", inset: true };
let started = null; // server run id from /api/status
let last = null; // last status, to redraw at once on a key press

const $ = (sel) => document.querySelector(sel);
const panels = {
  main: $("#main"),
  inset: $("#inset"),
  side: $("#side"),
};
const progress = $("#progress");

// What one panel shows for one feed: a stream view or a message, and a caption.
function feedPanel(feed, status, prefix = "") {
  if (!feed || !feed.connected) {
    return { view: null, message: "NO SIGNAL", caption: prefix.trim(), color: "muted" };
  }
  if (mode.view === "delay") {
    const delay = status.delay;
    if (feed.replay_ready) {
      return { view: "replay", caption: `${prefix}REPLAY -${delay} s`, color: "replay" };
    }
    const remaining = Math.max(1, Math.ceil(delay - feed.buffered));
    // The replay stream sends the live picture until the buffer is full, then switches by itself.
    return { view: "replay", caption: `${prefix}LIVE - replay starts in ${remaining} s`, color: "live" };
  }
  const replay = shotReplay(status);
  if (replay) {
    return { view: "shot", caption: `${prefix}REPLAY  shot ${replay.shot}`, color: "replay" };
  }
  return { view: "live", caption: `${prefix}LIVE`, color: "live" };
}

// The shot being replayed, or null.
function shotReplay(status) {
  return mode.view === "shots" ? status.shots.replay : null;
}

function setStream(img, url) {
  if (url === null) {
    if (img.hasAttribute("src")) img.removeAttribute("src"); // closes the stream
  } else if (img.getAttribute("src") !== url) {
    img.src = url;
  }
}

function streamUrl(name, view, slot) {
  // The run id makes the browser open a fresh stream after the server restarts. The slot keeps two pictures
  // of the same stream (main and inset, while switching) from sharing one download.
  return view ? `/stream/${name}/${view}?run=${started}&in=${slot}` : null;
}

function show(el, name, p) {
  setStream(el.querySelector(":scope > img"), streamUrl(name, p.view, el.id));
  const message = el.querySelector(":scope > .message");
  if (message) message.textContent = p.message || "";
  const caption = el.querySelector(":scope > .caption");
  caption.textContent = p.caption;
  caption.dataset.color = p.color;
}

function render(status) {
  const { feeds } = status;
  const main = feedPanel(feeds.table, status);
  show(panels.main, "table", main);

  const hasStroke = "stroke" in feeds;
  panels.side.hidden = !hasStroke;
  if (hasStroke) {
    show(panels.side, "stroke", feedPanel(feeds.stroke, status, "STROKE  "));
  }

  // In fixed delay the table always shows the past, so a live corner lets players line up the next shot. A
  // shot replay is short and the players watch it, so it gets the whole picture.
  const inset = mode.view === "delay" && mode.inset && feeds.table.connected && main.color === "replay";
  panels.inset.hidden = !inset;
  show(panels.inset, "table", inset ? { view: "live", caption: "LIVE", color: "live" } : { view: null, caption: "" });

  showProgress(main.color === "replay" ? shotReplay(status) : null);
  renderStrip(status);
  updateControls();
}

// --- The strip under the table. Rebuilt only when what it shows changes; the game clock ticks on its own.

const strip = $("#strip");
let stripKey = null;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const child of children) if (child !== null && child !== undefined) node.append(child);
  return node;
}

function minutes(seconds) {
  const m = Math.floor(seconds / 60);
  const s = String(Math.floor(seconds % 60)).padStart(2, "0");
  return `${m}:${s}`;
}

function qr(cls = "qr") {
  return el("img", { className: cls, src: `/qr.svg?run=${started}`, alt: "QR code for the remote" });
}

function remoteNote(status) {
  // Phones can't open localhost: say how to fix it instead of showing a code that leads nowhere.
  return status.remote_url.includes("//localhost") ? "Remote only on this PC (start the app with --host 0.0.0.0)" : null;
}

// A player's box: name and a line under it, and during a game the score on the side nearest the middle and a
// green edge while they are at the table.
function playerBox(name, meta, { right = false, score = null, turn = false } = {}) {
  const cls = ["player", right ? "right" : "", name ? "" : "empty", turn ? "turn" : ""].filter(Boolean).join(" ");
  const box = el("div", { className: cls });
  const text = el(
    "div",
    { className: "text" },
    el("p", { className: "name", textContent: name || "…" }),
    el("p", { className: "meta", textContent: meta || " " }),
  );
  box.append(text);
  if (score !== null) box.append(el("p", { className: "score", textContent: String(score) }));
  return box;
}

function middle(kind, tally, clockText, lastTap = null) {
  return el(
    "div",
    { className: "middle" },
    el("p", { className: "kind", textContent: kind }),
    tally ? el("p", { className: "tally", textContent: tally }) : null,
    el("p", { className: "clock", textContent: clockText }),
    lastTap ? el("p", { className: "tap", textContent: lastTap }) : null,
  );
}

const FOUL_KINDS = {
  cue_ball: "cue ball in",
  no_rail: "no rail",
  wrong_ball: "wrong ball first",
  double_hit: "double hit",
  other: "other",
};

// The last tap, which Undo on a remote would take back (0003 point 1).
function tapText(tap) {
  if (!tap) return null;
  if (tap.action === "swap") return `Last: table to ${tap.name}`;
  if (tap.action === "pot") return `Last: ${tap.name} potted${tap.ball ? ` the ${tap.ball}` : ""}`;
  return `Last: foul by ${tap.name}${tap.kind ? `, ${FOUL_KINDS[tap.kind]}` : ""}`;
}

// The line under a player's name during a game: at the table with the run (break in snooker), and fouls.
function scoreMeta(g, i) {
  const s = g.score;
  const p = s.players[i];
  const parts = [];
  if (s.turn === p.id) parts.push(s.run ? `${g.kind === "snooker" ? "break" : "run"} ${s.run}` : "at the table");
  if (p.fouls) parts.push(`${p.fouls} foul${p.fouls === 1 ? "" : "s"}`);
  return parts.join(" · ");
}

// A small QR code at the end of the strip during a game, so others can join in on their phones.
function remoteBox() {
  return el("div", { className: "remote" }, qr(), el("p", { textContent: "Remote" }));
}

function freeStrip(t, status) {
  const sub = el("p", { className: "sub", textContent: `Scan to start a game · ${remoteNote(status) || status.remote_url}` });
  const text = el("div", {}, el("p", { className: "big", textContent: "Table's free" }), sub);
  const last = t.last;
  if (last) {
    const [a, b] = last.players;
    const winner = last.players.find((p) => p.id === last.winner);
    const result = winner
      ? `${winner.name} beat ${winner.id === a.id ? b.name : a.name}`
      : `${a.name} vs ${b.name}, no result`;
    text.append(
      el("p", { className: "sub" }, "Last game ", el("b", { textContent: result }), ` · ${last.kind} · ${minutes(last.duration)}`),
    );
  }
  return el("div", { className: "free" }, qr(), text);
}

function setupStrip(t) {
  const s = t.setup;
  const name = (id) => (t.players.find((p) => p.id === id) || {}).name;
  const meta = (id) => (id !== undefined && id === s.breaker ? "breaks" : null);
  return el(
    "div",
    { className: "game" },
    playerBox(name(s.picked[0]), meta(s.picked[0])),
    middle(`New game · ${s.kind}`, null, "Choose on the remote"),
    playerBox(name(s.picked[1]), meta(s.picked[1]), { right: true }),
    remoteBox(),
  );
}

function playingStrip(t) {
  const g = t.game;
  const [a, b] = g.players;
  const s = g.score;
  const box = (p, i) =>
    playerBox(p.name, scoreMeta(g, i), { right: i === 1, score: s.players[i].score, turn: s.turn === p.id });
  // With the scores either side, today's tally is smaller so it doesn't read as a third score.
  const clock = middle(g.kind, `today ${g.today[0]} – ${g.today[1]}`, minutes(g.elapsed), tapText(s.last_tap));
  clock.querySelector(".tally").classList.add("small");
  clock.querySelector(".clock").dataset.clock = "game";
  return el("div", { className: "game" }, box(a, 0), clock, box(b, 1), remoteBox());
}

function overStrip(t) {
  const last = t.last;
  const [a, b] = last.players;
  const winner = last.players.find((p) => p.id === last.winner);
  const loser = winner && (winner.id === a.id ? b : a);
  const tally = (pair) => (winner && winner.id === b.id ? `${pair[1]} – ${pair[0]}` : `${pair[0]} – ${pair[1]}`);
  return el(
    "div",
    { className: "over" },
    el("p", { className: "k", textContent: `Game over · ${last.kind}` }),
    el("p", { className: "who", textContent: winner ? `${winner.name} wins` : "No result" }),
    el(
      "p",
      { className: "vs" },
      winner ? "beat " : `${a.name} vs ${b.name} · `,
      winner ? el("b", { textContent: loser.name }) : null,
      ` in ${minutes(last.duration)} · score `,
      el("b", { textContent: tally(last.score.players.map((p) => p.score)) }),
      " · fouls ",
      el("b", { textContent: tally(last.score.players.map((p) => p.fouls)) }),
      " · today ",
      el("b", { textContent: tally(last.today) }),
      " · all time ",
      el("b", { textContent: tally(last.all_time) }),
    ),
  );
}

function renderStrip(status) {
  const t = status.table;
  const { elapsed, ...game } = t.game || {};
  const key = JSON.stringify([started, status.remote_url, t.state, t.version, t.game_over, game, t.last && t.last.id]);
  if (key !== stripKey) {
    stripKey = key;
    let content;
    if (t.state === "setup") content = setupStrip(t);
    else if (t.state === "playing") content = playingStrip(t);
    else if (t.game_over && t.last) content = overStrip(t);
    else content = freeStrip(t, status);
    strip.replaceChildren(content);
  }
  const clock = strip.querySelector('[data-clock="game"]');
  if (clock && t.game) clock.textContent = minutes(t.game.elapsed);
}

// --- Sounds and animations for what changed since the last status (effects.js), on the strip just drawn.

function showEffects(events, status) {
  const shown = events.filter((e) => e.type !== "replay" || shotReplay(status)); // not in fixed delay or live
  if (status.table.sound) {
    Effects.preload(status.sounds);
    Effects.play(shown, status.sounds);
  }
  const boxes = strip.querySelectorAll(".game > .player"); // in the order of the game's players
  for (const e of shown) {
    const box = boxes[e.side];
    switch (e.type) {
      case "replay": Effects.restart(panels.main, "fade"); break;
      case "pot": Effects.dropBall(box, e.colour); break;
      case "foul": Effects.restart(box, "foul"); break;
      case "score": Effects.countUp(box && box.querySelector(".score"), e.from, e.to); break;
      case "turn": Effects.restart(box, "turn-in"); break;
      case "win": Effects.restart(strip.querySelector(".over .who"), "win"); break;
      default: break;
    }
  }
}

// --- Replay bar: how far the replay is, moved smoothly between status updates.

let bar = null; // { position, duration, at } of the replay shown, or null
let drawing = false; // whether the drawing loop runs

function showProgress(replay) {
  progress.hidden = replay === null;
  bar = replay && { position: replay.position, duration: replay.duration, at: performance.now() };
  if (bar && !drawing) {
    drawing = true;
    requestAnimationFrame(drawProgress);
  }
}

function drawProgress() {
  if (!bar) {
    drawing = false;
    return;
  }
  const position = Math.min(bar.duration, bar.position + (performance.now() - bar.at) / 1000);
  progress.querySelector(".fill").style.width = `${(100 * position) / bar.duration}%`;
  progress.querySelector(".time").textContent = `1×   ${position.toFixed(1)} / ${bar.duration.toFixed(1)} s`;
  requestAnimationFrame(drawProgress);
}

// Whether the last poll got no answer. The first status after that is not compared with the one before the
// gap, or everything that happened meanwhile (a pot and the win, say) would play at once.
let offline = false;

function goOffline() {
  offline = true;
  $("#offline").hidden = false;
  for (const img of document.querySelectorAll("img")) setStream(img, null);
  showProgress(null);
}

async function poll() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw new Error(`status ${response.status}`);
    const status = await response.json();
    if (started !== null && status.started !== started) {
      location.reload(); // the server restarted, maybe with new code: start clean
      return;
    }
    started = status.started;
    const before = offline ? null : last;
    offline = false;
    last = status;
    $("#offline").hidden = true;
    render(status);
    showEffects(Effects.changes(before, status), status);
  } catch {
    goOffline();
  } finally {
    setTimeout(poll, POLL_MS);
  }
}

// Replay last shot and Skip go to the server, so every screen follows.
async function shotCommand(action) {
  try {
    await fetch(`/api/shots/${action}`, { method: "POST" });
  } catch {
    // offline: the next poll shows it
  }
}

// --- Controls: a bar that always shows above the pictures. The mouse pointer shows when someone moves the
// mouse and hides again by itself. Kiosk mode has no title bar, so Minimise and Close ask the app to do it
// (see window.py).

const POINTER_HIDE_MS = 4000;
const controls = $("#controls");
let hideTimer = null;

// One place for what the buttons and the keys do. False for an action that isn't about the picture.
function setMode(action) {
  switch (action) {
    case "shots":
    case "delay":
    case "live":
      mode.view = action;
      break;
    case "inset": mode.inset = !mode.inset; break;
    case "replay-shot":
      mode.view = "shots";
      shotCommand("replay");
      break;
    case "skip":
      shotCommand("skip");
      return true;
    default: return false;
  }
  if (last) render(last);
  updateControls();
  return true;
}

function updateControls() {
  const pressed = {
    shots: mode.view === "shots",
    delay: mode.view === "delay",
    live: mode.view === "live",
    inset: mode.view === "delay" && mode.inset,
  };
  for (const [action, on] of Object.entries(pressed)) {
    controls.querySelector(`[data-action="${action}"]`).setAttribute("aria-pressed", String(on));
  }
  controls.querySelector('[data-action="inset"]').disabled = mode.view !== "delay";
  controls.querySelector('[data-action="skip"]').disabled = !(last && shotReplay(last));
  controls.querySelector(".window-buttons").hidden = last !== null && !last.window_controls;
}

function note(text) {
  controls.querySelector(".note").textContent = text;
}

// Someone is using the mouse or keyboard: show the pointer until they stop for a few seconds.
function showPointer() {
  document.body.classList.add("pointer");
  clearTimeout(hideTimer);
  hideTimer = setTimeout(hidePointer, POINTER_HIDE_MS);
}

function hidePointer() {
  clearTimeout(hideTimer);
  if (controls.matches(":hover")) {
    hideTimer = setTimeout(hidePointer, POINTER_HIDE_MS); // still pointing at a button
    return;
  }
  if (controls.contains(document.activeElement)) document.activeElement.blur();
  document.body.classList.remove("pointer");
  note("");
}

async function windowAction(action) {
  note("");
  try {
    const response = await fetch(`/api/window/${action}`, {
      method: "POST",
      headers: { "X-Screen-Control": "1" },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || `status ${response.status}`);
    }
    hidePointer();
  } catch (error) {
    note(`Could not ${action} (${error.message}). Alt+F4 closes the screen.`);
    showPointer();
  }
}

controls.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const action = button.dataset.action;
  if (!setMode(action)) windowAction(action);
  showPointer();
});

document.addEventListener("mousemove", (event) => {
  // The browser sends a move without movement when the page (re)loads under a resting mouse: not a person.
  if (event.movementX || event.movementY) showPointer();
});
document.addEventListener("pointerdown", showPointer);

const KEYS = { a: "shots", d: "delay", l: "live", i: "inset", r: "replay-shot", " ": "skip" };

document.addEventListener("keydown", (event) => {
  const key = event.key.toLowerCase();
  if (key in KEYS) {
    if (key === " ") event.preventDefault(); // space would also press the focused button
    setMode(KEYS[key]);
    return;
  }
  switch (key) {
    case "f":
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen();
      break;
    default: break;
  }
});

updateControls();
poll();
