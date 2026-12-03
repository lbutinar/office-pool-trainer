# Shot detection and the automatic replay

The web screen (`replay/web.py`) shows the table live and replays every shot by itself, as decided in
[0002](decisions/0002-stage-2-web-app-on-the-table-pc.md) (point 6) and
[0003](decisions/0003-table-screen-layout-turns-and-rating.md) (point 2). This page explains how a shot is
found, what the options do, and how to tune them on a clip filmed at the table.

## How it works
1. Every table camera frame is shrunk to a small grey picture (`--shot-width`, 320 pixels wide) and blurred,
   so camera noise and JPEG blocks don't count.
2. It is compared with the small picture from a moment earlier (`--shot-gap`, 0.2 s). A pixel has *changed*
   if its brightness moved by more than `--shot-pixel` (20 out of 255). The **motion** is the share of the
   picture that changed, in percent.
3. The table is **moving** while the motion is at least `--shot-motion` (0.05 %). A ball is about 0.1 % of
   the table picture, so one rolling ball is enough.
4. A **shot** starts with the first moving frame and ends when the table has been still for `--shot-still`
   (1.5 s). Motion shorter than `--shot-shortest` (0.3 s, a flicker) or longer than `--shot-longest` (20 s,
   racking or someone leaning over the table) is not a shot.
5. When a shot ends, the screen plays it back once at normal speed: from `--replay-before` (1 s) before the
   motion started to `--replay-after` (0.5 s) after it stopped, at most `--replay-longest` (10 s, the end is
   kept). The stroke camera plays the same seconds beside it. Then the screen goes back to live.

So a replay starts about 1.5 s after the last ball stops. Every camera keeps the last `--history` seconds
(20 s) in memory for this, about 200 MB per camera at 1080p. Detection costs about 2 ms per 1080p frame.

On the screen, `r` plays the last shot again and `space` skips a replay. Later the phone remote gets
*Replay last shot* and *Skip* buttons for the same thing.

## What fools it
- An arm, a cue or a body over the cloth is motion too. A player leaning over to aim and then standing still
  for 1.5 s can produce a short replay of the arm. `--shot-shortest` filters the quickest ones.
- Racking the balls is long motion and is ignored if it lasts longer than `--shot-longest`.
- Light that flickers or changes (a cloud, a lamp switched on) can count as motion everywhere at once.
- The 180° camera may see beyond the cloth. Cut the picture down to the table with `--crop`, so people
  walking past don't count.

Skip and replay-last-shot cover the mistakes; ball tracking in stage 3 will replace motion detection.

## Tuning on a clip
Film a few minutes of real play with the table camera (with the same `--crop` and `--rotate` you use at the
table), then run:

```
python replay/find_shots.py table-clip.mp4 --crop 200,40,1520,1000
```

It reads the clip as fast as it can and prints every shot it finds, when it was found and what would be
replayed, plus how much of the picture moved over the whole clip:

```
shot 1: motion 12.3-16.1 s (3.8 s), found at 17.6 s, replay 11.3-16.6 s
shot 2: motion 41.0-43.2 s (2.2 s), found at 44.7 s, replay 40.0-43.7 s
motion in % of the picture (threshold 0.05): median 0.000, 90% 0.210, 99% 0.640, max 1.900
```

Compare it with what really happened in the clip:

- **Shots missing, or ending too early while a ball still creeps:** lower `--shot-motion` or `--shot-pixel`.
- **Replays of nothing (still table):** the median motion is close to the threshold. Raise `--shot-pixel`
  (camera noise) or `--shot-motion`.
- **Two shots merged into one:** lower `--shot-still`.
- **One shot cut in two (a slow ball that nearly stopped):** raise `--shot-still` or `--shot-gap`.

All shot options work the same in `find_shots.py` and `web.py`. On the running app, `/api/status` shows the
live motion value (`shots.motion`), which helps to see what a still table or a leaning player measures.
Put the options that work into the task on the table PC with `-ExtraArgs` (see [deployment.md](deployment.md)).
