# Changelog
All notable changes are listed here. Format based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]
### Added
- Controls bar on the web screen: it shows when the mouse moves (or on `Esc`) and hides by itself, with
  replay, live, the live corner, and *Minimise* and *Close* for the kiosk window, which has no title bar.
  `install-app-task.ps1` adds a desktop shortcut that opens the screen again.
- Web screen (`replay/web.py`): the same replay as a web page at `/screen`, shown full screen by Edge in
  kiosk mode on the table PC. It reconnects and reloads by itself after every deploy. The first step of stage 2.
- `install-app-task.ps1` sets up the web screen by default (the app without a console window, plus an Edge
  task at logon); `-Screen window` goes back to the OpenCV window.
- The web app logs to `logs\web.log` on the table PC (`--log-file`).
- Stage 1 prototype: delayed replay of a camera or video file (`replay/replay.py`).
- Second camera for the stroke (`--stroke`), shown next to the table, for example a phone stream.
- Live picture in the corner during the replay, and a countdown until the replay starts.
- `--camera test` test pattern, and video files play in real time and loop, so the app runs without a camera.
- Cameras that drop out show NO SIGNAL and reconnect on their own.
- Full screen (`--fullscreen`, key `f`), `--rotate`, `--crop` and `--stroke-rotate`.
- The table PC task starts the app in full screen and takes `-Stroke` and `-ExtraArgs`.
- The app logs the size and frame rate each camera really delivers.

### Changed
- Cameras are asked for 1080p at 30 fps by default (was 720p at 30, which the table camera delivers at
  only 9 fps), and the camera opens in about 1 s instead of about 14 s on Windows.
- Buffered frames are stored as JPEG (`--jpeg-quality`, default 85), so 10 s of 1080p takes about
  100 MB instead of about 2 GB.
