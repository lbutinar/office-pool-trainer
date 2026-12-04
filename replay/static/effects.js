// Sound effects and animations on the table screen (issue #33): a pot, a foul, the turn passing, a replay starting
// and a game won. screen.js compares each status with the one before (`Effects.changes`), then plays the sounds
// and starts the animations on the strip it has just drawn.
//
// The sounds are made by the browser (Web Audio), so there are no sound files to keep. They are short and quiet,
// and only play while the sound switch on the remote is on: it is an open-plan office (decision record 0003,
// point 8). The animations always run, but are over within a second, so they never hold up the next replay. A
// screen set to reduce motion gets none (screen.css).
"use strict";

const Effects = (() => {
  // --- what changed between two statuses

  // The events between two statuses of the same server run, in the order to show them. `side` is 0 or 1: the
  // player's place in the game, the same as their box on the strip.
  function changes(prev, next) {
    if (!prev || !next || prev.started !== next.started) return [];
    const out = [];
    const before = prev.shots.replay;
    const now = next.shots.replay;
    if (now && (!before || before.shot !== now.shot || now.position < before.position)) out.push({ type: "replay" });

    const pt = prev.table;
    const nt = next.table;
    const pg = pt.state === "playing" ? pt.game : null;
    const ng = nt.state === "playing" ? nt.game : null;
    if (pg && ng && pg.id === ng.id) {
      const side = (player) => ng.players.findIndex((p) => p.id === player);
      const oldTap = pg.score.last_tap;
      const tap = ng.score.last_tap;
      // Tap ids only go up, so an older last tap means one was taken back (Undo): nothing to celebrate.
      if (tap && tap.action !== "swap" && (!oldTap || tap.id > oldTap.id)) {
        out.push({ type: tap.action, side: side(tap.player), ball: tap.ball });
      }
      ng.score.players.forEach((p, i) => {
        const from = pg.score.players[i].score;
        if (p.score > from) out.push({ type: "score", side: i, from, to: p.score });
      });
      if (ng.score.turn !== pg.score.turn && ng.score.turn !== null) out.push({ type: "turn", side: side(ng.score.turn) });
    }
    const last = nt.last;
    if (pg && nt.state === "idle" && nt.game_over && last && last.id === pg.id && last.winner !== null) {
      out.push({ type: "win" });
    }
    if (!pt.sound && nt.sound) out.push({ type: "sound-on" }); // so whoever switched it on hears it works
    return out;
  }

  // --- sounds

  const SOUNDS = { pot: pot, foul: foul, replay: chime, win: fanfare, "sound-on": chime };
  const VOLUME = 0.5;
  let audio = null;

  function context() {
    if (!audio) {
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context) return null;
      audio = new Context();
      const out = audio.createGain();
      out.gain.value = VOLUME;
      out.connect(audio.destination);
      audio.out = out;
    }
    // A browser may hold sound back until someone has touched the page. The table screen's Edge is started
    // so that it doesn't (scripts/install-app-task.ps1); elsewhere the first key or click lets it through.
    if (audio.state === "suspended") audio.resume().catch(() => {});
    return audio;
  }

  function unlock() {
    if (audio) context();
  }

  // One note: a wave at `freq` Hz from `at` seconds from now, quickly up to `level` and then dying away.
  function tone(ctx, { type = "sine", freq, to = null, at = 0, length, level, into = ctx.out }) {
    const t = ctx.currentTime + at;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t);
    if (to) osc.frequency.exponentialRampToValueAtTime(to, t + length);
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(level, t + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
    osc.connect(gain).connect(into);
    osc.start(t);
    osc.stop(t + length + 0.05);
  }

  // A short burst of noise, filtered around `freq` Hz: the click of two balls.
  function click(ctx, { at = 0, freq, level }) {
    const t = ctx.currentTime + at;
    const length = 0.04;
    const buffer = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * length), ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 3;
    const noise = ctx.createBufferSource();
    noise.buffer = buffer;
    const filter = ctx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = freq;
    filter.Q.value = 4;
    const gain = ctx.createGain();
    gain.gain.value = level;
    noise.connect(filter).connect(gain).connect(ctx.out);
    noise.start(t);
  }

  // A ball potted: a click, and a soft knock as it drops into the pocket.
  function pot(ctx) {
    click(ctx, { freq: 2600, level: 0.9 });
    tone(ctx, { freq: 190, to: 70, at: 0.07, length: 0.25, level: 0.5 });
  }

  // A foul: a low buzz, twice.
  function foul(ctx) {
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = 900;
    filter.connect(ctx.out);
    tone(ctx, { type: "sawtooth", freq: 110, length: 0.16, level: 0.35, into: filter });
    tone(ctx, { type: "sawtooth", freq: 98, at: 0.2, length: 0.24, level: 0.35, into: filter });
  }

  // A replay starts (0003 point 8): two soft bell notes.
  function chime(ctx) {
    tone(ctx, { freq: 1046.5, length: 0.5, level: 0.18 });
    tone(ctx, { freq: 1568, at: 0.12, length: 0.7, level: 0.14 });
  }

  // A game won: four notes up, the last one held.
  function fanfare(ctx) {
    const notes = [523.25, 659.25, 783.99, 1046.5];
    notes.forEach((freq, i) => {
      const last = i === notes.length - 1;
      tone(ctx, { type: "triangle", freq, at: i * 0.12, length: last ? 0.8 : 0.16, level: 0.3 });
    });
  }

  function play(events) {
    const wanted = events.filter((e) => e.type in SOUNDS);
    if (!wanted.length) return;
    const ctx = context();
    if (!ctx) return;
    for (const e of wanted) SOUNDS[e.type](ctx);
  }

  // --- animations

  // Start a CSS animation again from the beginning, even if the class is still on from the last time.
  function restart(node, cls) {
    if (!node) return;
    node.classList.remove(cls);
    void node.offsetWidth; // makes the browser notice the class was gone
    node.classList.add(cls);
    const done = (event) => {
      if (event.target !== node) return; // the end of an animation inside it, such as the score's
      node.classList.remove(cls);
      node.removeEventListener("animationend", done);
    };
    node.addEventListener("animationend", done);
  }

  const COUNT_MS = 400;

  // A score going up: it counts up (a snooker black is 7 points) and pops.
  function countUp(node, from, to) {
    if (!node) return;
    restart(node, "bump");
    if (to - from <= 1 || reducedMotion()) return;
    const begin = performance.now();
    const step = (now) => {
      const done = Math.min(1, (now - begin) / COUNT_MS);
      node.textContent = String(Math.round(from + (to - from) * done));
      if (done < 1 && node.isConnected) requestAnimationFrame(step);
    };
    node.textContent = String(from);
    requestAnimationFrame(step);
  }

  const BALLS = {
    red: "#c0262d",
    yellow: "#e9c822",
    green: "#1f7a3a",
    brown: "#7a4a24",
    blue: "#2457c5",
    pink: "#e98bb0",
    black: "#111",
  };

  // A potted ball dropping out of sight past the player's score: in its colour in snooker.
  function dropBall(box, ball) {
    if (!box || reducedMotion()) return;
    const drop = document.createElement("span");
    drop.className = "drop";
    if (ball && BALLS[ball]) drop.style.setProperty("--ball", BALLS[ball]);
    box.append(drop);
    drop.addEventListener("animationend", () => drop.remove(), { once: true });
  }

  function reducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  document.addEventListener("keydown", unlock);
  document.addEventListener("pointerdown", unlock);

  return { changes, play, restart, countUp, dropBall };
})();
