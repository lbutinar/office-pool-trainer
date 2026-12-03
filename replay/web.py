"""Web screen: the table as a web page that replays every shot, for a full-screen browser (Edge kiosk mode).

Shows the table live, with the stroke camera on the right if there is one. When a shot ends (the balls
moved, then the table was still again), it plays the shot back once at normal speed, then returns to live.
The fixed delay of `replay.py`, which it is replacing, is a key away. Open http://localhost:8000/screen once
it runs. Without any camera, try `--camera test`: its ball is hit every 11 s. Run
`python replay/web.py --help` for the options.
"""

from __future__ import annotations

import os

# Windows: without this, opening a USB camera through Media Foundation takes about 14 s instead of 1 s.
# OpenCV reads it when it loads, so it has to be set before anything imports cv2 (see replay.py).
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

import argparse  # noqa: E402
import logging  # noqa: E402
import sys  # noqa: E402
from logging.handlers import RotatingFileHandler  # noqa: E402
from pathlib import Path  # noqa: E402

import uvicorn  # noqa: E402
from options import (  # noqa: E402
    add_camera_options,
    add_shot_options,
    check_camera_options,
    check_shot_options,
    make_feeds,
    shot_settings,
)
from shot_replay import ShotReplay  # noqa: E402
from shots import ShotDetector  # noqa: E402
from webapp import create_app  # noqa: E402

log = logging.getLogger("web")

KEYS = (
    "Esc controls (or move the mouse)   a shot replays   d fixed delay   l live   r replay last shot   "
    "space skip replay   i live inset on/off   f full screen on/off (keys work on the page)"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=f"Keys: {KEYS}")
    add_camera_options(p)
    p.add_argument(
        "--host",
        default="127.0.0.1",
        help="address to listen on: 127.0.0.1 (default) is this PC only, 0.0.0.0 the whole network",
    )
    p.add_argument("--port", type=int, default=8000, help="port to listen on (default 8000)")
    p.add_argument("--log-file", help="log to this file (kept to about 4 MB) instead of the console")
    add_shot_options(p)
    args = p.parse_args(argv)
    check_camera_options(p, args)
    check_shot_options(p, args)
    if not 1 <= args.port <= 65535:
        p.error("--port must be 1 to 65535")
    return args


def setup_logging(log_file: str | None) -> None:
    handlers = None
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers = [RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    # Under pythonw (no console, as on the table PC) there is no stdout or stderr; give libraries somewhere
    # harmless to write.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))  # noqa: SIM115


def main() -> None:
    args = parse_args()
    setup_logging(args.log_file)
    shot, clip = shot_settings(args)
    shots = ShotReplay(ShotDetector(shot), clip, history=args.history)
    table, stroke = make_feeds(args, history=args.history, on_table_frame=shots.on_frame)
    app = create_app(table, stroke, fps=args.fps, jpeg_quality=args.jpeg_quality or 85, shots=shots)
    shown_host = "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host  # noqa: S104
    log.info("Screen at http://%s:%d/screen   Keys: %s", shown_host, args.port, KEYS)
    # log_config=None: uvicorn logs through our handlers (console or file). Streams never end by themselves,
    # so don't wait long for them when stopping.
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_config=None,
        log_level="warning",
        access_log=False,
        timeout_graceful_shutdown=2,
    )


if __name__ == "__main__":
    main()
