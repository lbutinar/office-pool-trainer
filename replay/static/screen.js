// Table screen: asks the server what each camera is doing and shows the right stream with its caption.
// By default it shows the table live and, when the server reports that a shot has ended, plays the shot back
// (the `shot` streams, in step on every camera), then returns to live by itself. The fixed delay of stage 1
// (key d) and live only (key l) are still there. NO SIGNAL when a camera is gone. After a deploy the server
// restarts; the page reconnects and reloads itself so new page code is picked up.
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

  // While the table shows the past, a live corner lets players line up the next shot.
  const inset = mode.inset && feeds.table.connected && main.color === "replay";
  panels.inset.hidden = !inset;
  show(panels.inset, "table", inset ? { view: "live", caption: "LIVE", color: "live" } : { view: null, caption: "" });

  showProgress(main.color === "replay" ? shotReplay(status) : null);
  if (!controls.hidden) updateControls();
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

function goOffline() {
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
    last = status;
    $("#offline").hidden = true;
    render(status);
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

// --- Controls: a bar that shows when someone moves the mouse (or presses Esc) and hides again by itself.
// Kiosk mode has no title bar, so Minimise and Close ask the app to do it (see window.py).

const CONTROLS_HIDE_MS = 4000;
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
    inset: mode.view !== "live" && mode.inset,
  };
  for (const [action, on] of Object.entries(pressed)) {
    controls.querySelector(`[data-action="${action}"]`).setAttribute("aria-pressed", String(on));
  }
  controls.querySelector('[data-action="inset"]').disabled = mode.view === "live";
  controls.querySelector('[data-action="skip"]').disabled = !(last && shotReplay(last));
  controls.querySelector(".window-buttons").hidden = last !== null && !last.window_controls;
}

function note(text) {
  controls.querySelector(".note").textContent = text;
}

function showControls() {
  if (controls.hidden) {
    note("");
    updateControls();
    controls.hidden = false;
    document.body.classList.add("pointer");
  }
  clearTimeout(hideTimer);
  hideTimer = setTimeout(hideControls, CONTROLS_HIDE_MS);
}

function hideControls() {
  clearTimeout(hideTimer);
  if (controls.matches(":hover")) {
    hideTimer = setTimeout(hideControls, CONTROLS_HIDE_MS); // still pointing at it
    return;
  }
  if (controls.contains(document.activeElement)) document.activeElement.blur();
  controls.hidden = true;
  document.body.classList.remove("pointer");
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
    hideControls();
  } catch (error) {
    note(`Could not ${action} (${error.message}). Alt+F4 closes the screen.`);
    showControls();
  }
}

controls.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const action = button.dataset.action;
  if (!setMode(action)) windowAction(action);
  showControls();
});

document.addEventListener("mousemove", (event) => {
  // The browser sends a move without movement when the page (re)loads under a resting mouse: not a person.
  if (event.movementX || event.movementY) showControls();
});
document.addEventListener("pointerdown", showControls);

const KEYS = { a: "shots", d: "delay", l: "live", i: "inset", r: "replay-shot", " ": "skip" };

document.addEventListener("keydown", (event) => {
  const key = event.key.toLowerCase();
  if (key === "escape") {
    if (controls.hidden) showControls();
    else hideControls();
    return;
  }
  if (!controls.hidden) showControls(); // keep it up while someone uses the keyboard on it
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

poll();
