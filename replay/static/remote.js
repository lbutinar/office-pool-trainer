// Phone remote: shows only the buttons for what the table screen is doing now, and sends taps to the server.
//
// The server holds the state (games.py). This page waits on /api/table?after=<version>&settings=<count>,
// which answers as soon as anything changes, and redraws from it. Every tap is a command with its own id, sent
// again unchanged if the network drops it, so a retry never counts twice. Commands that act on what this phone
// shows carry the version it was drawn from; if someone else changed things in between, the server says
// "conflict", and the page redraws so the player can look again (decision record 0002, point 4).
"use strict";

const RETRIES = [500, 1000, 2000, 4000]; // ms to wait before each retry of a command that got no answer
const $ = (sel) => document.querySelector(sel);

let view = null; // the last state from the server
let started = null; // server run id: a change means a restart (a deploy), so reload for new page code
let busy = false; // a command is on its way
let local = null; // a question this phone is asking before it sends: "end", "rematch" or "add"

// --- talking to the server

function newId() {
  // crypto.randomUUID needs https; getRandomValues works on the plain http of the office network.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// `keep` leaves a question this phone has open (such as "End game, who won?"): for the sound switch.
async function send(action, args = {}, keep = false) {
  if (busy || !view) return;
  busy = true;
  note("");
  render();
  const body = JSON.stringify({ id: newId(), action, version: view.version, ...args });
  try {
    for (let attempt = 0; ; attempt++) {
      try {
        const response = await fetch("/api/command", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body,
        });
        if (!response.ok) {
          const problem = await response.json().catch(() => ({}));
          note(problem.detail || `The table PC said no (${response.status}).`);
          return;
        }
        const answer = await response.json();
        if (answer.conflict) note("Someone else changed it just now. Here's how it looks.");
        else if (answer.error) note(answer.error);
        if ((answer.ok || answer.conflict) && !keep) local = null;
        show(answer.view);
        return;
      } catch {
        if (attempt >= RETRIES.length) {
          note("No answer from the table PC. Tap again.");
          return;
        }
        await sleep(RETRIES[attempt]); // same id: if the first try got through, the server ignores this one
      }
    }
  } finally {
    busy = false;
    render();
  }
}

async function follow() {
  for (;;) {
    try {
      const after = view ? `?after=${view.version}&settings=${view.settings}` : "";
      const response = await fetch(`/api/table${after}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`status ${response.status}`);
      const next = await response.json();
      if (started !== null && next.started !== started) {
        location.reload();
        return;
      }
      started = next.started;
      $("#offline").hidden = true;
      show(next);
    } catch {
      $("#offline").hidden = false;
      await sleep(1500);
    }
  }
}

let waiting = false; // a redraw is waiting until the name field is left

function typingName() {
  const focused = document.activeElement;
  return focused !== null && focused.tagName === "INPUT";
}

function show(next) {
  const changed = !view || next.version !== view.version || next.settings !== view.settings;
  if (view && next.state !== view.state) local = null; // a question this phone was asking no longer fits
  view = next;
  if (!changed && !waiting) return; // the wait for a change timed out: nothing to redraw
  if (typingName() && local === "add") {
    // Redrawing would replace the field and close the phone's keyboard mid-name: wait until it's left.
    waiting = true;
    return;
  }
  waiting = false;
  render();
}

document.addEventListener("focusout", () => {
  setTimeout(() => {
    if (waiting && !typingName()) show(view);
  }, 0);
});

function note(text) {
  $("#note").textContent = text;
}

// --- drawing

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "on") node.addEventListener("click", value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child !== null && child !== undefined) node.append(child);
  return node;
}

function button(label, action, { cls = "", hint = null, disabled = false } = {}) {
  const b = el("button", { type: "button", className: cls, disabled: disabled || busy, on: action });
  b.append(el("span", { textContent: label }));
  if (hint) b.append(el("em", { textContent: hint }));
  return b;
}

const nameOf = (id) => (view.players.find((p) => p.id === id) || { name: "?" }).name;

function header(over, title) {
  $("header .over").textContent = over;
  $("h1").textContent = title;
  document.title = `${title} · Pool trainer`;
}

function shotButtons() {
  return el(
    "div",
    { className: "row" },
    button("↺ Replay last shot", () => send("replay")),
    button("Skip replay", () => send("skip")),
  );
}

function renderIdle(box) {
  const last = view.last;
  if (view.game_over && last) {
    const winner = last.players.find((p) => p.id === last.winner);
    header(`${last.kind} · game over`, winner ? `${winner.name} won` : "No result");
  } else {
    header("Table's free", "Play a game");
  }

  if (local === "rematch" && last) {
    // 0003 point 5: same players, same game; the loser of the last game breaks unless they choose otherwise.
    const loser = last.players.find((p) => p.id !== last.winner && last.winner !== null);
    box.append(el("h2", { textContent: `Rematch · ${last.kind} · who breaks?` }));
    for (const p of last.players) {
      box.append(
        button(p.name, () => send("rematch", { breaker: p.id }), {
          cls: loser && p.id === loser.id ? "picked" : "",
          hint: loser && p.id === loser.id ? "lost last game" : null,
        }),
      );
    }
    box.append(button("Back", () => ((local = null), render()), { cls: "quiet" }));
    return;
  }

  box.append(button("Start game", () => send("new_game"), { cls: "go" }));
  if (last) {
    box.append(
      button(`Rematch · ${last.players[0].name} vs ${last.players[1].name}`, () => ((local = "rematch"), render()), {
        hint: last.kind,
      }),
    );
  }
  box.append(shotButtons());
}

function renderSetup(box) {
  const setup = view.setup;
  header("New game", setup.picked.length === 2 ? setup.picked.map(nameOf).join(" vs ") : "Who's playing?");

  const kinds = el("div", { className: "chips" });
  for (const kind of view.kinds) {
    const b = button(kind, () => send("kind", { kind }));
    b.setAttribute("aria-pressed", String(kind === setup.kind));
    kinds.append(b);
  }
  box.append(kinds);

  box.append(el("h2", { textContent: "Players · tap two" }));
  const list = el("div", { className: "players" });
  for (const p of view.players) {
    const at = setup.picked.indexOf(p.id);
    list.append(
      button(p.name, () => send("pick", { player: p.id }), {
        cls: at >= 0 ? "picked" : "",
        hint: at >= 0 ? `player ${at + 1}` : null,
      }),
    );
  }
  if (local === "add") {
    const input = el("input", {
      type: "text",
      name: "name",
      maxLength: 30,
      autocomplete: "off",
      autocapitalize: "words",
      enterKeyHint: "done",
      placeholder: "Name",
      ariaLabel: "New player's name",
    });
    const form = el("form", { className: "name" }, input, el("button", { type: "submit", textContent: "Add" }));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (input.value.trim()) {
        waiting = false;
        send("add_player", { name: input.value });
      }
    });
    list.append(form);
    setTimeout(() => input.focus(), 0);
  } else {
    list.append(button("+ Add player", () => ((local = "add"), render()), { cls: "add" }));
  }
  box.append(list);

  if (setup.picked.length === 2) {
    box.append(el("h2", { textContent: "Who breaks?" }));
    const breaks = el("div", { className: "chips" });
    for (const id of setup.picked) {
      const b = button(nameOf(id), () => send("breaker", { player: id }));
      b.setAttribute("aria-pressed", String(id === setup.breaker));
      breaks.append(b);
    }
    box.append(breaks);
  }

  const ready = setup.picked.length === 2 && setup.breaker !== null;
  box.append(
    button(ready ? `Start · ${setup.kind}` : "Start", () => send("start"), { cls: "go", disabled: !ready }),
    button("Cancel", () => send("cancel"), { cls: "quiet" }),
  );
}

// --- the score (decision record 0002 point 5, turns 0003 point 6)

const FOUL_KINDS = [
  ["cue_ball", "Cue ball in"],
  ["no_rail", "No rail"],
  ["wrong_ball", "Wrong ball first"],
  ["double_hit", "Double hit"],
  ["other", "Other"],
];

// What differs between kinds of game (game_kinds.py): whether a pot names its ball, the foul penalties and
// what a run is called.
function rules(game) {
  return view.rules?.[game.kind] || { points: false, penalties: [], run: "run", balls: [] };
}

function tapText(tap, game) {
  if (tap.action === "swap") return `Table handed to ${tap.name}`;
  if (tap.action === "pot") return tap.ball ? `${tap.name} potted the ${tap.ball}` : `${tap.name} potted`;
  const kind = FOUL_KINDS.find(([k]) => k === tap.kind);
  const other = game.players.find((p) => p.id !== tap.player);
  const penalty = tap.penalty ? ` · ${tap.penalty} to ${other.name}` : "";
  return `Foul by ${tap.name}${kind ? ` · ${kind[1].toLowerCase()}` : ""}${penalty}`;
}

function scoreBoard(game) {
  const score = game.score;
  const side = (p, i) => {
    const s = score.players[i];
    const atTable = score.turn === p.id;
    const run = `${rules(game).run} ${score.run}`;
    const meta = [atTable ? (score.run ? `at the table · ${run}` : "at the table") : null];
    if (s.fouls) meta.push(`${s.fouls} foul${s.fouls === 1 ? "" : "s"}`);
    return el(
      "div",
      { className: `side${atTable ? " turn" : ""}` },
      el("span", { className: "who", textContent: p.name }),
      el("b", { textContent: String(s.score) }),
      el("small", { textContent: meta.filter(Boolean).join(" · ") || " " }),
    );
  };
  return el("div", { className: "board" }, ...game.players.map(side));
}

function scoreButtons(game) {
  const balls = rules(game).balls;
  const columns = el("div", { className: "columns" });
  for (const p of game.players) {
    const column = el("div", { className: `column${game.score.turn === p.id ? " turn" : ""}` });
    column.append(el("h2", { textContent: p.name }));
    if (balls.length) {
      const row = el("div", { className: "balls" });
      for (const { ball, points, colour, text, wide, outline } of balls) {
        const cls = `ball${wide ? " wide" : ""}${outline ? " outline" : ""}`;
        const b = button(String(points), () => send("pot", { player: p.id, ball }), { cls });
        b.style.setProperty("--ball", colour);
        b.style.setProperty("--ball-text", text);
        b.setAttribute("aria-label", `${p.name} potted the ${ball}`);
        row.append(b);
      }
      column.append(row);
    } else {
      column.append(button("Potted", () => send("pot", { player: p.id }), { cls: "pot" }));
    }
    column.append(button("Foul", () => send("foul", { player: p.id }), { cls: "foul" }));
    columns.append(column);
  }
  return columns;
}

// The second tap on a foul: its kind, and its penalty in a kind with penalties (snooker). Shown while the foul is the last tap.
function foulDetail(game, tap) {
  const box = el("div", { className: "detail" });
  box.append(el("h2", { textContent: `Foul by ${tap.name} · what kind?` }));
  const kinds = el("div", { className: "chips" });
  for (const [kind, label] of FOUL_KINDS) {
    const b = button(label, () => send("foul_detail", { tap: tap.id, kind: tap.kind === kind ? null : kind }));
    b.setAttribute("aria-pressed", String(tap.kind === kind));
    kinds.append(b);
  }
  box.append(kinds);
  if (rules(game).penalties.length) {
    const penalties = el("div", { className: "chips" });
    for (const penalty of rules(game).penalties) {
      const b = button(`${penalty} points`, () => send("foul_detail", { tap: tap.id, penalty }));
      b.setAttribute("aria-pressed", String(tap.penalty === penalty));
      penalties.append(b);
    }
    box.append(penalties);
  }
  return box;
}

function renderPlaying(box) {
  const game = view.game;
  const score = game.score;
  header(`${game.kind} · today ${game.today[0]}–${game.today[1]}`, game.players.map((p) => p.name).join(" vs "));

  if (local === "end") {
    // The player ahead is already selected (0002 point 5).
    box.append(el("h2", { textContent: "Who won?" }));
    for (const [i, p] of game.players.entries()) {
      const leads = score.leader === p.id;
      const other = score.players[1 - i].score;
      box.append(
        button(`${p.name} won`, () => send("end", { winner: p.id }), {
          cls: leads ? "picked" : "",
          hint: leads ? `leads ${score.players[i].score}–${other}` : null,
        }),
      );
    }
    box.append(
      button("No result", () => send("end", { winner: null }), { cls: "quiet", hint: "doesn't count" }),
      button("Back to the game", () => ((local = null), render()), { cls: "quiet" }),
    );
    return;
  }
  box.append(scoreBoard(game));
  box.append(scoreButtons(game));

  const tap = score.last_tap;
  if (tap && tap.action === "foul") box.append(foulDetail(game, tap));
  box.append(
    el(
      "div",
      { className: "last" },
      el("p", {}, el("small", { textContent: "Last tap" }), tap ? tapText(tap, game) : "None yet"),
      button("Undo", () => send("undo", { tap: tap.id }), { disabled: !tap }),
    ),
  );
  const other = game.players.find((p) => p.id !== score.turn);
  box.append(button(`⇄ Swap turn · ${other.name} to the table`, () => send("swap"), { cls: "quiet" }));
  box.append(shotButtons());
  box.append(button("End game", () => ((local = "end"), render()), { cls: "end" }));
}

// Sound effects on the table screen: off unless someone turns them on, since it is an open-plan office.
function renderSound() {
  const sound = $("#sound");
  sound.hidden = false;
  sound.disabled = busy;
  sound.textContent = view.sound ? "🔊 Sound on" : "🔇 Sound off";
  sound.setAttribute("aria-pressed", String(view.sound));
  sound.title = "Sound effects on the table screen";
}

$("#sound").addEventListener("click", () => send("sound", { on: !view.sound }, true));

function render() {
  if (!view) return;
  renderSound();
  const box = $("#buttons");
  const focused = document.activeElement;
  const typing = focused && focused.tagName === "INPUT" ? focused.value : null;
  box.replaceChildren();
  if (view.state === "setup") renderSetup(box);
  else if (view.state === "playing") renderPlaying(box);
  else renderIdle(box);
  if (typing !== null) {
    const input = box.querySelector("input");
    if (input) input.value = typing; // a redraw while typing a name keeps what was typed
  }
}

follow();
