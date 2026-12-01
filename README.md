# Office pool trainer

Camera over the office pool table, a screen beside it, and an app that replays every shot and tracks progress.
Source: "Office pool trainer: project recap" (Nov 27, 2026).

## Stages
1. **Instant replay**: overhead camera, shot shown again ~10 s later on the screen. (`replay/replay.py`)
2. **Drills and leaderboard**: standard drills, one-tap logging from a phone, weekly leaderboard.
3. **Ball tracking**: find balls, draw cue-ball path, auto-score position drills, potting % by distance.
4. **Projector overlay** (on hold): aim lines and target zones on the cloth.

## Hardware
- GEEKOM A5 mini PC (Ubuntu), Accum 180° fisheye USB camera (1080p30 / 720p60),
  LINDY USB 2.0 over Cat6 extender (50 m), Cat6 patch cable. Screen: to decide.
- Stroke camera: old phone/iPad on a tripod.

## Open next steps
- [ ] Decide where the screen and mini PC go
- [ ] Measure playing surface and cloth-to-lamp height
- [ ] Install Ubuntu on the mini PC
- [ ] Cable through ceiling, mount camera on lamp
- [ ] Stage 1 live + delayed replay (prototype in `replay/`)
- [ ] Stage 2 drills and leaderboard

## Idea backlog (from the team, 27 Nov)
- Detect balls that moved though not in play (±0.5 cm) after each shot. Domen Brumec
- Remember last ball positions to reset the table. Domen Brumec
- Tournament mode: draw, results, short video. Matej Jakša
- Auto-print certificate at game end. Matej Jakša
- Snooker mode with scoreboard / referee. Domen Brumec (idea by Matej Jakša)
- Foul board, only when training mode is on. Domen Brumec
- Projector drawing lines in real time (stage 4). Matej Jakša
- Live advice in tricky situations. Iztok Serbec
- Alarm on double hit. Rok Resman

## Running the replay prototype
```
pip install opencv-python
python replay/replay.py --camera 0 --delay 10
```
Keys: `q` quit, `l` live view, `d` delayed view.

## Contributing
All changes go through pull requests, never straight to `main`. See [CONTRIBUTING.md](CONTRIBUTING.md).
