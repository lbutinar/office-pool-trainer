// Table screen: asks the server what each camera is doing and shows the right stream with its caption.
// Same rules as screen.py: replay with a live inset, the live picture with a countdown while the replay
// fills up, NO SIGNAL when a camera is gone. After a deploy the server restarts; the page reconnects and
// reloads itself so new page code is picked up.
"use strict";

const POLL_MS = 500;

const mode = { replay: true, inset: true };
let started = null; // server run id from /api/status
let last = null; // last status, to redraw at once on a key press

const $ = (sel) => document.querySelector(sel);
const panels = {
  main: $("#main"),
  inset: $("#inset"),
  side: $("#side"),
};

// What one panel shows for one feed: a stream view or a message, and a caption.
function feedPanel(feed, delay, replay, prefix = "") {
  if (!feed || !feed.connected) {
    return { view: null, message: "NO SIGNAL", caption: prefix.trim(), color: "muted" };
  }
  if (!replay) {
    return { view: "live", caption: `${prefix}LIVE`, color: "live" };
  }
  if (feed.replay_ready) {
    return { view: "replay", caption: `${prefix}REPLAY -${delay} s`, color: "replay" };
  }
  const remaining = Math.max(1, Math.ceil(delay - feed.buffered));
  // The replay stream sends the live picture until the buffer is full, then switches by itself.
  return { view: "replay", caption: `${prefix}LIVE - replay starts in ${remaining} s`, color: "live" };
}

function setStream(img, url) {
  if (url === null) {
    if (img.hasAttribute("src")) img.removeAttribute("src"); // closes the stream
  } else if (img.getAttribute("src") !== url) {
    img.src = url;
  }
}

function streamUrl(name, view) {
  // The run id makes the browser open a fresh stream after the server restarts.
  return view ? `/stream/${name}/${view}?run=${started}` : null;
}

function show(el, name, p) {
  setStream(el.querySelector(":scope > img"), streamUrl(name, p.view));
  const message = el.querySelector(":scope > .message");
  if (message) message.textContent = p.message || "";
  const caption = el.querySelector(":scope > .caption");
  caption.textContent = p.caption;
  caption.dataset.color = p.color;
}

function render(status) {
  const { feeds, delay } = status;
  show(panels.main, "table", feedPanel(feeds.table, delay, mode.replay));

  const hasStroke = "stroke" in feeds;
  panels.side.hidden = !hasStroke;
  if (hasStroke) {
    show(panels.side, "stroke", feedPanel(feeds.stroke, delay, mode.replay, "STROKE  "));
  }

  const table = feeds.table;
  const inset = mode.replay && mode.inset && table.connected && table.replay_ready;
  panels.inset.hidden = !inset;
  show(panels.inset, "table", inset ? { view: "live", caption: "LIVE", color: "live" } : { view: null, caption: "" });
}

function goOffline() {
  $("#offline").hidden = false;
  for (const img of document.querySelectorAll("img")) setStream(img, null);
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

// --- Controls: a bar that shows when someone moves the mouse (or presses Esc) and hides again by itself.
// Kiosk mode has no title bar, so Minimise and Close ask the app to do it (see window.py).

const CONTROLS_HIDE_MS = 4000;
const controls = $("#controls");
let hideTimer = null;

function setMode(action) {
  switch (action) {
    case "replay": mode.replay = true; break;
    case "live": mode.replay = false; break;
    case "inset": mode.inset = !mode.inset; break;
    default: return false;
  }
  if (last) render(last);
  updateControls();
  return true;
}

function updateControls() {
  const pressed = { replay: mode.replay, live: !mode.replay, inset: mode.replay && mode.inset };
  for (const [action, on] of Object.entries(pressed)) {
    controls.querySelector(`[data-action="${action}"]`).setAttribute("aria-pressed", String(on));
  }
  controls.querySelector('[data-action="inset"]').disabled = !mode.replay;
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

document.addEventListener("keydown", (event) => {
  const key = event.key.toLowerCase();
  if (key === "escape") {
    if (controls.hidden) showControls();
    else hideControls();
    return;
  }
  if (!controls.hidden) showControls(); // keep it up while someone uses the keyboard on it
  switch (key) {
    case "d": setMode("replay"); break;
    case "l": setMode("live"); break;
    case "i": setMode("inset"); break;
    case "f":
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen();
      break;
    default: break;
  }
});

poll();
