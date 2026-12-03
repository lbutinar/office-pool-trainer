"""Web screen: the instant replay as a web page, for a full-screen browser (Edge kiosk mode on the table PC).

Shows the same picture as `replay.py`, which it is replacing: the table camera a few seconds late, a live
inset, and the stroke camera on the right. Open http://localhost:8000/screen once it runs. Without any
camera, try `--camera test`. Run `python replay/web.py --help` for the options.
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
from options import add_camera_options, check_camera_options, make_feeds  # noqa: E402
from webapp import create_app  # noqa: E402

log = logging.getLogger("web")

KEYS = (
    "Esc controls (or move the mouse)   d replay   l live   i live inset on/off   f full screen on/off"
    " (keys work on the page)"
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
    args = p.parse_args(argv)
    check_camera_options(p, args)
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
    table, stroke = make_feeds(args)
    app = create_app(table, stroke, fps=args.fps, jpeg_quality=args.jpeg_quality or 85)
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
