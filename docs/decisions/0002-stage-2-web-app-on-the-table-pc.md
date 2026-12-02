# 0002 Stage 2: a web app on the table PC for the screen and the phones
Status: proposed
Date: 2026-12-02

## Context
Stage 2 adds drills and a leaderboard. To build it, we need:

- a **drill library**: straight-in shots, stop, follow and draw, running a line of balls, position play, for
  8-ball, 9-ball and snooker;
- **logging from a phone**: one tap per attempt, by whoever is at the table, with no account or app to install;
- **on the table screen**, next to the replay: the current drill, recent attempts, a weekly leaderboard and
  each player's progress;
- results that **survive** deploys, restarts and power cuts.

Constraints:

- One Windows mini PC (Ryzen 7 7730U, 16 GB) runs everything. Phones reach it over the office Wi-Fi. Nothing
  depends on the internet.
- The repo is public. Players' names and results must never end up in git.
- Every merge to `main` replaces the app folder and restarts the app (0001).
- Today the screen is an OpenCV window drawn by `replay/screen.py`. OpenCV only has its built-in Hershey fonts,
  which are ASCII-only, so names like *Jakša* cannot be drawn correctly. Building a leaderboard, menus and
  layout from `cv2.putText` and rectangles would also be slow work.
- The team knows Python. We prefer few, well-known dependencies and no front-end build step.

## Decision
**One Python web app on the table PC serves both the table screen and the phones.**

1. **Server:** FastAPI on uvicorn, listening on the office network (port 8000). It runs the camera feeds
   (`Feed` and `DelayBuffer` are reused as they are) and the stage 2 logic in one process. One scheduled task
   starts it, as the replay app is started today.
2. **Table screen:** a web page (`/screen`) shown full screen by Microsoft Edge in kiosk mode, started by the
   same task. The replay reaches the page as an MJPEG stream (an `<img>` whose source never ends). The buffer
   already holds every frame as a JPEG (`--jpeg-quality`), so the delayed picture is streamed with no
   re-encoding. Layout, text and leaderboard are HTML and CSS, so any name shows correctly. The keys
   (`d`, `l`, `i`, `f`) are handled by the page.
3. **Phones:** a mobile page (`/`). Pick who you are once (the phone remembers it), pick the drill, then tap
   *made* or *missed* (or enter a count, for drills scored that way). Wrong taps can be undone. The table screen
   shows a QR code with the address, so nobody has to type it. The screen updates as soon as an attempt is
   logged (server-sent events or a WebSocket).
4. **Storage:** SQLite through Python's built-in `sqlite3`, no ORM. The database file lives in
   `C:\apps\office-pool-trainer\data\`, outside the folder a deploy replaces. Changes to the database layout are
   numbered SQL scripts that the app applies at start-up. A daily copy goes to `data\backups\` (the last 14 are
   kept).
5. **Drills are files in the repo**, one TOML file each (`drills/*.toml`): name, game, set-up, instructions,
   how an attempt is scored (made or missed, or a number such as balls run), and attempts per set. Anyone can
   add a drill with a pull request. Results stay in the database, never in git.
6. **Players** are just names (or nicknames) added from a phone. No logins: this is an office table, and
   anyone on the office network can log attempts. They live only in the database on the PC.
7. **Front end:** plain HTML, CSS and JavaScript served by the app. No npm and no build step.

New dependencies: `fastapi` and `uvicorn` (runtime), `httpx` (tests, for FastAPI's test client). The minimum
Python goes up from 3.10 to 3.11 for `tomllib`, which reads TOML and is built into Python from 3.11. The PC
and CI run 3.12.

### How we get there (one small PR each)
1. Web server plus `/screen` with the same picture as today (replay, live inset, stroke camera), and the task
   starts Edge in kiosk mode. `replay.py` stays as a fallback until the web screen is proven at the table.
2. Database, players, the first few drills and the phone page for logging attempts.
3. Current drill and recent attempts on the screen, then the weekly leaderboard and progress per player.
4. Daily backup, and an export of results (CSV).
5. Remove `replay.py` and the OpenCV screen code once nobody misses them.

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

## Consequences
- The screen's layout moves from `replay/screen.py` to HTML and CSS, which is much easier to change. The
  camera code (`feed.py`, `delay_buffer.py`, `sources.py`, `frames.py`) stays as it is.
- Stage 3 overlays (the cue ball's path, target zones) can be drawn either into the frames on the server or
  over the picture in the browser (canvas or SVG). Stage 4's projector would be just another browser window.
- The app becomes reachable from the office network on port 8000, so the PC needs a Windows Firewall rule for
  that port on the private network profile. It must not be reachable from the internet. Anyone on the office
  network can log attempts; that is accepted.
- Phones have to reach the PC over the office Wi-Fi. **To check with IT first:** a guest network, or Wi-Fi that
  isolates devices from each other, would block this.
- The PC's setup gets two more steps: the firewall rule, and Edge in kiosk mode (preinstalled on Windows 11).
  `install-app-task.ps1` and `docs/deployment.md` change accordingly.
- The database becomes the only copy of everyone's results. The daily backup sits on the same disk, so a
  second copy off the PC (a network share or a USB stick) is worth adding once there is data worth keeping.
- The server is easy to test with FastAPI's test client, without a camera or a browser. The screen's look is
  checked by hand.

## Open questions for the team
- How the screen is shared: replay always big with a strip for the drill and recent attempts, and the full
  leaderboard when nobody has logged anything for a few minutes? Or a key or phone button to switch?
- The leaderboard week: Monday to Sunday? Minimum attempts before a player appears for a drill?
- Real names or nicknames on the screen (visitors walk past it)?
- Which drills first? Please add them as `idea` issues with the *drills & leaderboard* stage.
