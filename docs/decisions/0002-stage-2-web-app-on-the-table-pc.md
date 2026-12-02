# 0002 Stage 2: the table screen as a web app, with phones as remotes
Status: proposed
Date: 2026-12-02

## Context
Stage 2 adds games, drills and a leaderboard. To build it, we need:

- **the table screen as the app**: it opens on the mini PC by itself and shows everything (menus, players,
  the game, replays, leaderboard). A **phone is just a remote** for it: buttons to press and a keyboard for
  typing names;
- **games**: *Start game*, choose the players, play; *End game* and say who won;
- **a replay of every shot, by itself**: the screen shows the live table, and after each shot it plays that
  shot back, then returns to live. Stage 1 shows the whole table on a fixed 10 s delay instead, which means
  watching everything late, aiming and walking around included;
- a **drill library**: straight-in shots, stop, follow and draw, running a line of balls, position play, for
  8-ball, 9-ball and snooker, with one tap per attempt;
- **on the table screen**: who is playing, the replay, the current drill and recent attempts, a weekly
  leaderboard and each player's progress;
- results that **survive** deploys, restarts and power cuts.

Constraints:

- One Windows mini PC (Ryzen 7 7730U, 16 GB) runs everything. Phones are on the office Wi-Fi and reach the PC
  over it. Nothing depends on the internet.
- The repo is public. Players' names and results must never end up in git.
- Every merge to `main` replaces the app folder and restarts the app (0001).
- Today the screen is an OpenCV window drawn by `replay/screen.py`. OpenCV only has its built-in Hershey fonts,
  which are ASCII-only, so names like *Jakša* cannot be drawn correctly. Building a leaderboard, menus and
  layout from `cv2.putText` and rectangles would also be slow work.
- The team knows Python. We prefer few, well-known dependencies and no front-end build step.

## Decision
**One Python web app on the table PC. The table screen is the app; phones are remotes for it.**

1. **Server:** FastAPI on uvicorn, listening on the office network (port 8000). It runs the camera feeds
   (`Feed` and the frame buffer are reused), shot detection and the stage 2 logic in one process. One
   scheduled task starts it at logon, as the replay app is started today.
2. **Table screen (the app):** a web page (`/screen`) that the same task opens full screen in Microsoft Edge
   kiosk mode, so the PC boots straight into it. It shows everything: the menus, the player lists, the game,
   the replays and the leaderboard. Pictures reach the page as MJPEG streams (an `<img>` whose source never
   ends). The buffer already holds every frame as a JPEG (`--jpeg-quality`), so frames are streamed with no
   re-encoding. Layout and text are HTML and CSS, so every name shows correctly. A keyboard plugged into the
   PC works too.
3. **Phone (the remote):** a mobile page (`/`), opened from a QR code on the screen. It shows only the buttons
   for what the screen is showing right now, nothing else: on the home screen *Start game*, *Drill*,
   *Leaderboard*; while choosing players a button per name and *Add player*, which opens a text box (the
   phone's keyboard is the easy way to type names); during a game *Replay last shot*, *Skip*, *End game*;
   during a drill *Made* and *Missed*. Any number of phones can be remotes at once.
4. **One state, two views:** what the app is doing (home, choosing players, playing, drill, leaderboard) is a
   small state machine on the server, in plain Python. Remote buttons send actions to it, and the screen and
   every phone redraw from the new state, pushed to them at once (server-sent events or a WebSocket). This
   keeps them in step and lets us test the whole flow without a browser.
5. **Games:** *Start game*, choose the game (8-ball, 9-ball, snooker) and the players. The screen switches to
   the game: the players' names and the live table. *End game* asks who won, and the result goes into the
   leaderboard. No logins.
6. **Shot-triggered replay:** the app keeps the last 20 s of every camera in memory and watches the table
   camera for motion. A shot is *motion on the cloth, then the table still again* (default: still for 1.5 s).
   When a shot ends, the screen plays it back once, with the stroke camera beside it over the same seconds,
   then returns to live. The clip runs from 1 s before the motion started to the moment the balls stopped,
   at most 10 s. Motion is measured on a small, blurred, grey copy of the cropped table picture (the share of
   pixels that changed since the previous frame), so it costs little CPU. All timings and thresholds are
   settings. The remote has *Replay last shot* and *Skip* buttons for when detection gets it wrong.
   Outside a game the screen stays live; the fixed-delay replay from stage 1 remains as an option.
7. **Storage:** SQLite through Python's built-in `sqlite3`, no ORM. The database file lives in
   `C:\apps\office-pool-trainer\data\`, outside the folder a deploy replaces. Changes to the database layout are
   numbered SQL scripts that the app applies at start-up. A daily copy goes to `data\backups\` (the last 14 are
   kept).
8. **Drills are files in the repo**, one TOML file each (`drills/*.toml`): name, game, set-up, instructions,
   how an attempt is scored (made or missed, or a number such as balls run), and attempts per set. Anyone can
   add a drill with a pull request. Results stay in the database, never in git.
9. **Players** are added with the remote, by their real name, which is what the screen shows. No logins: this
   is an office table, and anyone on the office network can start games and log attempts. Names live only in
   the database on the PC.
10. **Front end:** plain HTML, CSS and JavaScript served by the app. No npm and no build step.

New dependencies: `fastapi` and `uvicorn` (runtime), `httpx` (tests, for FastAPI's test client). The minimum
Python goes up from 3.10 to 3.11 for `tomllib`, which reads TOML and is built into Python from 3.11. The PC
and CI run 3.12.

### How we get there (one small PR each)
1. Web server plus `/screen` with the same picture as today (replay, live inset, stroke camera), and the task
   starts Edge in kiosk mode. `replay.py` stays as a fallback until the web screen is proven at the table.
2. Shot detection and the automatic replay on the screen. The `test` camera gets shots (the ball moves, then
   stops) so this can be tried without the table, and the thresholds get tuned on clips filmed at the table.
3. The remote and games: the state machine, the home and player screens, the remote page with its QR code,
   the database and players, *Start game*, *End game* with the winner, *Replay last shot* and *Skip*.
4. Drills: the first few drill files, choosing a drill on the screen, *Made* and *Missed* on the remote.
5. Leaderboard (games won, drill results) and progress per player on the screen.
6. Daily backup, and an export of results (CSV).
7. Remove `replay.py` and the OpenCV screen code once nobody misses them.

## Alternatives considered
- **Keep the OpenCV window and draw stage 2 into it**, with a separate small web server only for the phones.
  No browser needed, and `replay.py` stays as it is. Rejected: no non-ASCII text, every bit of layout drawn by
  hand, and two processes that have to share data.
- **Desktop GUI toolkit (Qt / PySide6)** for the screen. Good text and layout, but a large dependency, and the
  phones still need a web server, so we would build two user interfaces instead of one.
- **Separate processes** for the camera and for the web app, passing frames between them. More moving parts
  for no gain on one PC; we can split them later if the camera work in stage 3 needs its own process.
- **Hosted service or Google Forms/Sheets** for logging. No server code, but it needs the internet and
  accounts, and players' data would leave the office. Rejected.
- **JSON or CSV files instead of SQLite.** Several phones writing at once can corrupt or lose data, and weekly
  leaderboards are a few lines of SQL. Rejected.
- **A front-end framework (React, Vue) with a build step.** Not needed for a handful of pages, and it adds
  Node.js to CI and to the PC. Rejected for now.
- **The app on the phone**, with menus and lists on the phone and the screen only showing pictures. Rejected:
  the table screen is where everyone looks, and the phone should stay a simple remote.
- **A plain arrow-key remote** (up, down, OK, back) on the phone, moving a highlight on the screen. Simple, but
  picking a player by stepping through a list is slow, and typing names needs the phone's keyboard anyway. The
  remote shows the actual choices as buttons instead; arrow keys can still come later for the keyboard on the PC.
- **Replay only on request** (a button after every shot) instead of detecting shots. Reliable, but someone has
  to tap after every shot, and the point is to see it without touching anything. Kept as the fallback button.
- **Detecting shots by tracking the balls.** The most reliable signal (a ball moved, so there was a shot), but
  it is stage 3 work. Motion detection now; ball tracking replaces it when it exists.

## Consequences
- The screen's layout moves from `replay/screen.py` to HTML and CSS, which is much easier to change. The
  camera code (`feed.py`, `sources.py`, `frames.py`) stays; the delay buffer grows into a buffer of the last
  20 s that clips can be cut from. 20 s of 1080p JPEG frames from two cameras is about 400 MB of memory.
- Motion detection will sometimes be fooled: an arm reaching over the cloth, racking the balls, someone
  leaning on the table after the shot. Expect a few wrong or missed replays until it is tuned on real clips;
  *Skip* and *Replay last shot* cover the rest, and stage 3 ball tracking makes it reliable.
- Stage 3 overlays (the cue ball's path, target zones) can be drawn either into the frames on the server or
  over the picture in the browser (canvas or SVG). Stage 4's projector would be just another browser window.
- The app becomes reachable from the office network on port 8000, so the PC needs a Windows Firewall rule for
  that port on the private network profile. It must not be reachable from the internet. Anyone on the office
  network can start games and log attempts; that is accepted.
- The first PR checks that a phone on the office Wi-Fi really opens the page; Wi-Fi that isolates devices from
  each other would block it.
- Real names are shown on the screen, which visitors walking past can see. The team chose that.
- The PC's setup gets two more steps: the firewall rule, and Edge in kiosk mode (preinstalled on Windows 11).
  `install-app-task.ps1` and `docs/deployment.md` change accordingly.
- The database becomes the only copy of everyone's results. The daily backup sits on the same disk, so a
  second copy off the PC (a network share or a USB stick) is worth adding once there is data worth keeping.
- The server and the shot detector are easy to test without a camera or a browser (FastAPI's test client,
  generated frames). The screen's look is checked by hand.

## Decided in review
- Phones are on the office Wi-Fi.
- The screen shows real names.
- The app opens on the mini PC and runs on the monitor. The phone is only a remote: buttons, and typing names.
- *Start game*, choose players, then the screen shows the live table, and every detected shot is replayed
  automatically.

## Open questions for the team
- During a game, do we keep score with the remote (for example balls left, or snooker points), or only record
  the winner at the end?
- Replay speed: normal speed, or slow motion around the moment of the hit?
- When nobody is playing: the live table, or the leaderboard?
- The leaderboard week: Monday to Sunday? Minimum attempts before a player appears for a drill?
- Which drills first? Please add them as `idea` issues with the *drills & leaderboard* stage.
