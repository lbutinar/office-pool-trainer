"""Stage 1: instant replay. Shows the table camera (and optionally a stroke camera) a few seconds late.

Run `python replay/replay.py --help` for the options. Without any camera, try `--camera test` (a generated
test pattern) or `--camera some-clip.mp4` (played in real time and looped).
"""

from __future__ import annotations

import os

# Windows: without this, opening a USB camera through Media Foundation takes about 14 s instead of 1 s
# (measured with the table camera), at every start and every reconnect. OpenCV reads it when it loads,
# so it has to be set before anything imports cv2.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

import argparse  # noqa: E402
import logging  # noqa: E402
import time  # noqa: E402

import cv2  # noqa: E402
from feed import Feed  # noqa: E402
from frames import make_transform, parse_crop  # noqa: E402
from screen import compose, screen_panels  # noqa: E402
from sources import TEST_PATTERN, open_source  # noqa: E402

WINDOW = "pool"
KEYS = "q/Esc quit   d replay   l live   i live inset on/off   f full screen on/off"


def parse_size(text: str) -> tuple[int, int]:
    """Parse `1920x1080` into (width, height)."""
    w, sep, h = text.lower().partition("x")
    if not sep or not w.isdigit() or not h.isdigit() or int(w) == 0 or int(h) == 0:
        raise argparse.ArgumentTypeError(f"expected WIDTHxHEIGHT like 1920x1080, got {text!r}")
    return int(w), int(h)


def crop_arg(text: str) -> tuple[int, int, int, int]:
    try:
        return parse_crop(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=f"Keys: {KEYS}")
    p.add_argument(
        "--camera",
        default="0",
        help=f"table camera: device index, stream URL, video file, or '{TEST_PATTERN}'",
    )
    p.add_argument("--stroke", help="optional stroke camera (phone): device index, stream URL or video file")
    p.add_argument("--delay", type=float, default=10.0, help="replay delay in seconds (default 10)")
    # 1080p at 30 fps: the table camera's only mode that shows the whole 180 degree view. Its 720p 60 fps
    # mode crops the sensor, and 720p at 30 fps falls back to 9 fps.
    p.add_argument("--width", type=int, default=1920, help="camera width to ask for (default 1920)")
    p.add_argument("--height", type=int, default=1080, help="camera height to ask for (default 1080)")
    p.add_argument("--fps", type=int, default=30, help="camera frame rate to ask for (default 30)")
    p.add_argument("--rotate", type=int, default=0, choices=[0, 90, 180, 270], help="turn the table image")
    p.add_argument("--crop", type=crop_arg, help="cut the table image to x,y,w,h (camera pixels)")
    p.add_argument(
        "--stroke-rotate", type=int, default=0, choices=[0, 90, 180, 270], help="turn the stroke image"
    )
    p.add_argument("--screen", type=parse_size, default=(1920, 1080), help="screen size (default 1920x1080)")
    p.add_argument("--fullscreen", action="store_true", help="start in full screen")
    p.add_argument(
        "--jpeg-quality",
        type=int,
        default=85,
        help="compress buffered frames (1-100) to save memory; 0 = off",
    )
    args = p.parse_args(argv)
    if args.delay <= 0:
        p.error("--delay must be more than 0")
    if not 0 <= args.jpeg_quality <= 100:
        p.error("--jpeg-quality must be 0 to 100")
    return args


def make_feed(name: str, spec: str, args: argparse.Namespace, rotate: int, crop=None) -> Feed:
    return Feed(
        name,
        lambda: open_source(spec, args.width, args.height, args.fps),
        args.delay,
        make_transform(rotate, crop),
        args.jpeg_quality,
    )


def set_fullscreen(on: bool) -> None:
    cv2.setWindowProperty(WINDOW, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN if on else cv2.WINDOW_NORMAL)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()
    table = make_feed("table", args.camera, args, args.rotate, args.crop)
    stroke = make_feed("stroke", args.stroke, args, args.stroke_rotate) if args.stroke else None
    feeds = [f for f in (table, stroke) if f is not None]
    for f in feeds:
        f.start()

    width, height = args.screen
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, width // 2, height // 2)
    fullscreen = args.fullscreen
    set_fullscreen(fullscreen)
    replay, show_inset = True, True
    frame_seconds = 1.0 / max(1, args.fps)
    logging.info("Keys: %s", KEYS)
    try:
        while True:
            started = time.monotonic()
            main_panel, side, inset = screen_panels(table, stroke, replay, show_inset, started)
            cv2.imshow(WINDOW, compose(width, height, main_panel, side, inset))
            wait_ms = max(1, int((frame_seconds - (time.monotonic() - started)) * 1000))
            key = cv2.waitKey(wait_ms) & 0xFF
            if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key == ord("d"):
                replay = True
            elif key == ord("l"):
                replay = False
            elif key == ord("i"):
                show_inset = not show_inset
            elif key == ord("f"):
                fullscreen = not fullscreen
                set_fullscreen(fullscreen)
    finally:
        for f in feeds:
            f.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
