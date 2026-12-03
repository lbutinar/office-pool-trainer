"""Camera options shared by both screens: the OpenCV window (`replay.py`) and the web screen (`web.py`)."""

from __future__ import annotations

import argparse

from feed import Feed
from frames import make_transform, parse_crop
from sources import TEST_PATTERN, open_source


def crop_arg(text: str) -> tuple[int, int, int, int]:
    try:
        return parse_crop(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e


def add_camera_options(p: argparse.ArgumentParser) -> None:
    """Add the options for the cameras, the delay and the replay buffer."""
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
    p.add_argument(
        "--jpeg-quality",
        type=int,
        default=85,
        help="compress buffered frames (1-100) to save memory; 0 = off",
    )


def check_camera_options(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject values argparse cannot check by itself (exits with a usage message)."""
    if args.delay <= 0:
        p.error("--delay must be more than 0")
    if not 0 <= args.jpeg_quality <= 100:
        p.error("--jpeg-quality must be 0 to 100")


def make_feed(name: str, spec: str, args: argparse.Namespace, rotate: int, crop=None) -> Feed:
    return Feed(
        name,
        lambda: open_source(spec, args.width, args.height, args.fps),
        args.delay,
        make_transform(rotate, crop),
        args.jpeg_quality,
    )


def make_feeds(args: argparse.Namespace) -> tuple[Feed, Feed | None]:
    """The table feed and, if `--stroke` was given, the stroke feed. Not started yet."""
    table = make_feed("table", args.camera, args, args.rotate, args.crop)
    stroke = make_feed("stroke", args.stroke, args, args.stroke_rotate) if args.stroke else None
    return table, stroke
