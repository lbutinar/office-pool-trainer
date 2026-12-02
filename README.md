# Office pool trainer

We're turning the office pool table into a training setup: a camera over the table, a screen beside it,
and an app that replays every shot and tracks our progress.

## Why
We all play a lot, but we don't get much better, because nobody sees their own mistakes. Most of what
holds amateurs back is the stroke and the cue ball's path after the hit, and both are easy to fix once you
can watch them. So the plan is simple: see every shot again a few seconds later, practise real drills
instead of only playing games, and keep score so we can see who is actually improving.

## What we're building
We build it in stages, so the first useful part works early and the clever parts come later.

1. **Instant replay.** A camera above the table and a screen next to it. Take your shot, then watch it
   again about 10 seconds later, without touching anything. A phone on a small tripod at the end of the
   table films the stroke itself. (`replay/replay.py`)
2. **Drills and a leaderboard.** A library of standard drills for 8-ball, 9-ball and snooker-style skills:
   straight-in shots, stop, follow and draw, running a line of balls, leaving the cue ball in a target
   zone. One tap on a phone logs each attempt. The screen shows a weekly leaderboard and each player's
   progress.
3. **Ball tracking.** The app finds the balls on the overhead image, draws the cue ball's path on the
   replay and scores position drills automatically (for example, "stopped 14 cm from the target"). Over
   time: potting percentage by shot distance, per player.
4. **Projector overlay (maybe later).** Drawing aim lines and target zones directly onto the cloth. On
   hold for now: the table lamp is in the way and daylight from the windows would wash it out.

## Hardware
| Item | What it does | Status |
|---|---|---|
| GEEKOM A5 mini PC (Ryzen 7 7730U, 16 GB, 500 GB) | Runs the apps and the camera processing | Ordered |
| 180° fisheye USB camera with housing (1080p at 30 fps, 720p at 60 fps) | Sees the whole table from the lamp | Ordered |
| LINDY 42680 USB 2.0 over Cat6 extender, 50 m | Carries the camera signal and power ~15 m through the ceiling, no socket needed at the lamp | Ordered |
| Cat6 patch cable (~20 m) and zip ties | Links the two extender boxes; mounts the camera on the lamp | Ordered |
| Screen next to the table (office TV or monitor) | Shows the replay, drills and leaderboard | To decide |

The stroke camera is just an old phone or iPad on a tripod to start with.

## How it fits at the table
The camera hangs from the middle of the table lamp, looking straight down. A 180° lens is needed because a
phone's ultra-wide test from the lamp came up about 5 cm short on each side. No socket is needed at the
lamp: the extender sends power up the same cable. The stroke camera (a phone on a tripod) is separate.

## Next steps
- [ ] Decide where the screen and the mini PC go
- [ ] Measure the table's playing surface and the height from the cloth to the lamp
- [ ] Set up the mini PC (it stays on Windows for now) when it arrives, see [docs/deployment.md](docs/deployment.md)
- [ ] Run the cable through the ceiling and mount the camera on the lamp
- [ ] First version: live and delayed replay on the screen
- [ ] Second version: drills and leaderboard

## How you can help
Get involved. Bring ideas for drills, features and what the screen should show, test the early versions
and tell us what works, and give us a hand with the cabling through the ceiling.

## Idea backlog (from the team, 27 Nov)
- Detect balls that moved though not in play (±0.5 cm) after each shot. Domen Brumec
- Remember last ball positions so the table can be set up again after a reset. Domen Brumec
- Tournament mode: draw, results tracking, short video. Matej Jakša
- Auto-print a certificate when a game ends. Matej Jakša
- Snooker mode with scoreboard; the app acts as referee and score keeper. Domen Brumec (idea by Matej Jakša)
- Foul board: count each kind of foul, only when training mode is switched on. Domen Brumec
- Projector drawing lines in real time (stage 4). Matej Jakša
- Live advice in tricky situations. Iztok Serbec
- Alarm on a double hit. Rok Resman

## Running the replay prototype
```
pip install -r requirements.txt
python replay/replay.py --camera 0 --delay 10
```
Keys: `q` quit, `l` live view, `d` delayed view. You can pass a video file instead of a camera index.

## Deployment
Merging to `main` updates the app on the table PC automatically. How it works and how to set it up:
[docs/deployment.md](docs/deployment.md).

## Contributing
All changes go through pull requests, never straight to `main`. [CONTRIBUTING.md](CONTRIBUTING.md) covers the git workflow, code standards, testing, docs, changelog and reviews. Ideas and bugs go in [Issues](../../issues).

## License
MIT, see [LICENSE](LICENSE).
