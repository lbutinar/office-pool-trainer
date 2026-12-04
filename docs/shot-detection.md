# Shot detection and the automatic replay

The web screen (`replay/web.py`) shows the table live and replays every shot by itself, as decided in
[0002](decisions/0002-stage-2-web-app-on-the-table-pc.md) (point 6) and
[0003](decisions/0003-table-screen-layout-turns-and-rating.md) (point 2). This page explains how a shot is
found, what the options do, and how to tune them on a clip filmed at the table.

A shot is found by **finding the balls and watching whether they move**, not by watching the whole picture
for motion. People walk around the table, lean over it and swing their cue all the time; none of that moves
a ball. The first version measured motion and replayed arms and bodies, so at the table on 3 December 2026
it was replaced by this one.

## How it works
1. Every table camera frame is shrunk to a small picture (`--shot-width`, 520 pixels wide).
2. **The table, locked in place** (`replay/table_area.py`, #50). The camera doesn't move, so the table is
   found once and then kept where it is; every frame only looks for balls on it. To find it, the cloth's
   colour is taken from the middle of the picture (its hue, the median of the centre). Every pixel within
   `--cloth-hue` (12 of 179) of that hue and at least `--cloth-shadow` (0.35) as bright as the middle, so
   cloth in a shadow still counts, is cloth. The hue allows a lot, because the cloth is not the same colour
   all over: on 4 December 2026 the lamp and the camera's exposure made the left third of the cloth 4 to 6
   hue steps off the middle, and with 5 that third was taken for not cloth. So in a single picture something
   of a similar blue touching the cloth (jeans or a shirt against the rail, a blue mat) can join it, and the
   table found on each frame wobbled with the lamp and the exposure. Instead the table is **learnt** from the
   first 10 seconds of pictures, one every 0.5 s: a pixel that was cloth in at least half of them is cloth,
   and the largest patch of those is the table as the camera sees it. Its edge is ragged where the cloth's
   colour is off: a lamp's reflection, dark spots on a cushion, and the dark line where the cloth meets a
   cushion, which can cut along a whole cushion between two pockets. So the table is made what a pool table
   is: **four straight sides**. Each is a line fitted along the patch's edge where it runs between the pockets
   (10-40 % and 60-90 % of the way along). Those cuts only ever go into the cloth, so of the lines through
   either stretch or both, the one with the fewest edge points outside it is the side. The corners are where
   the sides cross.

   That table takes in the cushions where their faces look like cloth, and a cushion's face and the dark line
   under its nose stand out from the playing cloth, so balls lying against a cushion joined them into long
   strips that were thrown out as not balls (#48). So balls are looked for only on the **playing surface**,
   inside the cushions' noses: on the table's average brightness over the same 10 seconds, each side moves in
   past the last pixels darker than the cloth beside it (0.85 of its brightness, looked for in the outer 8 %
   of the width). It is a rectangle, as on a real table. The **pockets** are cut out of it where they really
   are: at each corner and halfway along each long side, the pocket's hole (darker than 0.4 of the cloth's
   brightness, within 6 % of the width) is looked for on that average picture, and a circle round that place
   is cut out as far as the hole reaches into the surface, plus 2 pixels for its blurred edge. Everything
   outside the surface (cushions, rails, pockets, floor, people around the table) is ignored from then on. A
   patch smaller than a fifth of the picture, or nearly all of it (a dark or covered camera), one whose
   straight sides don't fit it, or a surface less than three quarters of the table (the noses were not found)
   is no table, and the app looks again.

   The table is saved in `table.json` in the `--data` folder, with the size of the small picture and the
   camera options that shape the picture (`--width`, `--height`, `--rotate`, `--crop`, `--straighten`,
   `--lens-focal`, `--lens-centre`, `--tilt`, `--shot-width`), and used again on every start, so a restart or
   a deploy doesn't learn it again. When one of those options changes, it is learnt again by itself. **If the
   camera itself is moved, delete `table.json`**: the app learns the table again when it next starts (on the
   table PC, restart the app task). Until the table is learnt, balls are looked for on the table as it looks
   in each frame. `find_shots.py` learns it from the first 10 seconds of the clip.
3. **Balls** stand out from the cloth around them: every pixel is compared with the typical colour (the
   median) of a square `--ball-surround` wide (6 % of the picture's width, several balls wide) around it,
   and those at least `--ball-contrast` (35, a CIELAB distance) from it are not cloth. Outside the table
   counts as the cloth's average colour here, so the cloth along a cushion or a pocket, whose square is half
   rail, does not stand out. So a part of the cloth
   that is brighter, darker or a different shade than the middle still counts as cloth, and a ball on it
   still stands out. On the playing surface its outermost 1.5 pixels are left out: the dark line under a
   cushion's nose blurs into them, and where two sides meet near a pocket it was found as a ball. Balls are
   the patches of such pixels as wide as a ball
   (`--ball-min` to `--ball-max`, 1.5 to 4.5 % of the cloth's width), round or oval and mostly filled.
   `--straighten` stretches the picture towards its edges, so a ball near a cushion looks like an oval up to
   about 1.8 times as wide as tall; `--ball-aspect` (2.2) is the most a ball may be. On the playing surface a
   ball's centre must be at least `--ball-nose` (0.6 % of its width, about 2 pixels) inside its edge: a ball
   against a cushion lies partly under the nose as the camera sees it, its centre some 4 pixels in. Until the
   table is learnt, it must be at least `--ball-edge` (2 % of the cloth's width) from the cloth's edge, so the
   cushions and pockets don't count. A cue or an arm over the cloth is long and thin, so it is not a
   ball; a hand covering a ball hides it, which is not movement either.
4. **Moving:** every ball is paired with the nearest ball in the previous frame and in the frame
   `--shot-gap` earlier (0.3 s), when each is the other's nearest. A ball has moved if its centre moved at
   least `--shot-move` ball widths (0.15) and at most 2 ball widths in one frame (a bigger jump is two
   different balls). The comparison over 0.3 s catches a ball that creeps slowly.
   A still ball can be found a few pixels off from frame to frame, for example when a shadow beside it near a
   cushion counts as cloth in one frame and not in the next; at the table that made shots out of nothing
   (#38). Such a ball jumps back and forth between the same few spots, while a rolling ball leaves its spots
   behind. So a ball has moved only if it is also `--shot-move` ball widths from every spot a still ball was
   found on in the `--shot-jitter` seconds (1 s) before the frame 0.3 s earlier. Only still balls' spots
   count, so a ball rolling slowly along the line another ball has just rolled along (a follow shot) still
   moves. After a start or a gap in the camera picture nothing counts as moving until there are 1.3 s of
   frames. A ball that rolls straight back over its own path, off a cushion, is not seen moving for a moment,
   far less than `--shot-still`.
5. A **shot** starts when the first ball moves and ends when no ball has moved for `--shot-still` (1.5 s).
   Movement shorter than `--shot-shortest` (0.5 s, a nudge) or longer than `--shot-longest` (20 s,
   racking) is not a shot.
6. When a shot ends, the screen plays it back once at normal speed: from `--replay-before` (1 s) before the
   first ball moved to `--replay-after` (0.5 s) after the last one stopped, at most `--replay-longest` (6 s:
   a longer shot is replayed from the hit and cut off after 6 s). The stroke camera plays the same seconds beside it. Then the screen goes back to live.

So a replay starts about 1.5 s after the last ball stops. Every camera keeps the last `--history` seconds
(20 s) in memory for this, about 200 MB per camera at 1080p. Finding the balls costs about 6 ms per frame.

On the screen, `r` plays the last shot again and `space` skips a replay; the controls bar has the same
buttons, and so does the phone remote.

## Ball trails
While a shot replays, each ball that rolled draws its path behind it, from the start of the clip to the moment
shown: white for the cue ball, orange for the others (`replay/trails.py`). The balls found on every frame are
linked into one track per ball. Each track expects its ball where it would be if it had kept rolling the way
it was, and takes a ball found near there: within 2 ball widths, plus as far as it would have rolled while it
was out of sight, since it may have bounced off a cushion. A ball seen only once may be rolling at any speed,
so its track looks as far as the fastest ball rolls (10 m/s, a hard break). When several balls are near
several tracks, the closest pairs go first, and a ball of a different colour counts as further away. So at a
collision the cue ball keeps its own track even when it stops where the object ball was. A ball hidden for up
to half a second (under an arm, two balls touching) carries on with its track. One hidden for longer starts a
new track. A ball gets a trail once it has rolled a ball's width, so balls that stay put and the jitter of
finding them get none.

The cue ball is the ball that rolled first of those about as white as the whitest ball on the table, still
ones included (whiteness is bright and without colour, measured on every frame). The cue ball is hit before
the balls it hits, and under a bright lamp a pale ball can look as white as it. When the white ball was not
found while it rolled, a mostly white stripe does not get its trail. A second track about as white that never
was on the table at the same time as the first is the cue ball too, lost for a moment. This is decided once
per replay, on the whole clip, so the cue ball's trail stays white from start to end (#44).

The trails are drawn only on the table camera's pictures of the replay itself: not on the stroke camera, and
not on the live picture shown when a shot's pictures are no longer kept. That costs about 20 ms per 1080p frame
while a replay plays (it runs beside the web server, not in its way). `--no-trails` turns them off. A ball that
is never found (a yellow ball on yellow-green cloth, one under a lamp's glare) gets no trail. The positions are
kept as long as the pictures (`--history`).

## What fools it
- **Balls hidden for a moment.** A player's arm or body over a ball hides it; when it shows again in the
  same place it has not moved. Two balls touching look like one larger patch and may not count until they
  part. A ball that rolls under an arm is lost for those frames, and the shot may end early if it stays
  hidden for longer than `--shot-still`.
- **Racking and placing balls by hand** move balls too. Racking takes longer than `--shot-longest` and is
  ignored; putting the cue ball back on the spot is a short "shot" and gets a short replay.
- **Shadows.** Cloth in a deep shadow (under someone leaning over the table) can be darker than
  `--cloth-shadow` and leave a hole that looks like a ball. Lower it if that happens.
- **A different cloth colour or a camera that sees beyond the table.** The cloth colour comes from the middle
  of the picture, so cut the picture down to the table with `--crop`; the middle must be cloth.
- **A table learnt wrong.** If something lay over the table for most of the 10 seconds it was learnt in (a
  cover, someone leaning across it), the virtual table (key `v`) shows the cloth's outline cut short. A dark
  ball lying in a pocket's mouth the whole time makes that pocket's hole bigger. Delete `table.json` in the
  `--data` folder and restart the app with the table clear.

Skip and replay-last-shot cover the mistakes.

## Tuning on a clip
Film a few minutes of real play with the table camera (with the same `--crop` and `--rotate` you use at the
table), then run:

```
python replay/find_shots.py table-clip.mp4 --crop 200,40,1520,1000
```

It reads the clip as fast as it can and prints every shot it finds, when it was found and what would be
replayed, plus how many balls it found per frame:

```
shot 1: balls moved 12.3-16.1 s (3.8 s), found at 17.6 s, replay 11.3-16.6 s
shot 2: balls moved 41.0-43.2 s (2.2 s), found at 44.7 s, replay 40.0-43.7 s
balls found per frame: median 9, fewest 4, most 11
```

`--moves` adds a line for every second in which a ball moved (how many at once, in how many frames), which
shows where a shot started, stopped or was cut in two. Compare it with what really happened in the clip:

- **Fewer balls found than are on the table:** look at where they are. The screen's virtual table (key `v`)
  shows which ones on the running app: it draws only the balls that are found, and the table as locked, and
  puts the balls of the game that were not found in a tray under the table. Balls that touch are found as one
  patch, which is not a ball, so a rack shows up empty until the balls are apart. Near a cushion: lower
  `--ball-nose`. Balls of a colour close to the cloth's: lower `--ball-contrast`. A different camera height
  changes the ball size: adjust `--ball-min` and `--ball-max`.
- **A ball with the wrong number, or a "?", on the virtual table:** the balls are told apart by colour and by
  how much of them is white (`replay/layout.py`), against the usual colours of a set (`replay/game_kinds.py`).
  The camera sees colours a little differently; if a ball is often taken for another, adjust its colour in
  `game_kinds.py` to the one the camera sees (`/api/layout` gives each ball's measured `colour`).
- **Replays of nothing (no ball moved):** something on the cloth edge or a shadow is found as a ball and
  jitters. Raise `--ball-contrast`, `--shot-jitter` (if it jitters slowly) or `--ball-nose`.
- **Shots missing, or ending while a ball still creeps:** lower `--shot-move`, or raise `--shot-gap`.
- **Two shots merged into one:** lower `--shot-still`.
- **One shot cut in two (a slow ball that nearly stopped):** raise `--shot-still`.

All shot options work the same in `find_shots.py` and `web.py`. On the running app, `/api/status` shows how
many balls are found right now and how many are moving (`shots.balls`, `shots.moving_balls`), and
`/api/layout` where they are, with the locked table's outline (what the virtual table draws, see
`replay/layout.py`; `locked` is false while the table is still being learnt).
Put the options that work into the task on the table PC with `-ExtraArgs` (see [deployment.md](deployment.md)).
