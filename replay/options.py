"""Command-line options: the cameras (shared by the OpenCV window `replay.py` and the web screen `web.py`) and
shot detection (web screen only)."""

from __future__ import annotations

import argparse
from collections.abc import Callable

from feed import Feed
from frames import Frame, make_transform, parse_crop
from shot_replay import ClipSettings
from shots import ShotSettings
from sources import TEST_PATTERN, open_source

FrameWatcher = Callable[[float, Frame], None]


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


def add_shot_options(p: argparse.ArgumentParser) -> None:
    """Add the options for shot detection and the shot replay (defaults: ShotSettings, ClipSettings)."""
    shot, clip = ShotSettings(), ClipSettings()
    g = p.add_argument_group(
        "shot detection", "when the table counts as moving, and which part of a shot is replayed"
    )
    g.add_argument(
        "--shot-motion",
        type=float,
        default=shot.motion,
        help=f"percent of the table picture that must change to count as motion (default {shot.motion:g})",
    )
    g.add_argument(
        "--shot-pixel",
        type=int,
        default=shot.pixel,
        help=f"how much a pixel's brightness (0-255) must change to count (default {shot.pixel})",
    )
    g.add_argument(
        "--shot-still",
        type=float,
        default=shot.still,
        help=f"seconds without motion that end a shot (default {shot.still:g})",
    )
    g.add_argument(
        "--shot-shortest",
        type=float,
        default=shot.shortest,
        help=f"shorter motion is not a shot, in seconds (default {shot.shortest:g})",
    )
    g.add_argument(
        "--shot-longest",
        type=float,
        default=shot.longest,
        help=f"longer motion is not a shot (racking, leaning over), in seconds (default {shot.longest:g})",
    )
    g.add_argument(
        "--shot-width",
        type=int,
        default=shot.width,
        help=f"width in pixels of the small picture motion is measured on (default {shot.width})",
    )
    g.add_argument(
        "--shot-gap",
        type=float,
        default=shot.gap,
        help=f"seconds between the two pictures compared for motion (default {shot.gap:g})",
    )
    g.add_argument(
        "--replay-before",
        type=float,
        default=clip.before,
        help=f"seconds replayed before the motion started (default {clip.before:g})",
    )
    g.add_argument(
        "--replay-after",
        type=float,
        default=clip.after,
        help=f"seconds replayed after the motion stopped (default {clip.after:g})",
    )
    g.add_argument(
        "--replay-longest",
        type=float,
        default=clip.longest,
        help=f"the longest replay in seconds; longer shots show their end (default {clip.longest:g})",
    )
    g.add_argument(
        "--history",
        type=float,
        default=20.0,
        help="seconds of every camera kept in memory to replay shots from (default 20)",
    )


def check_shot_options(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Reject shot options that cannot work (exits with a usage message)."""
    if not 0 < args.shot_motion <= 100:
        p.error("--shot-motion must be more than 0 and at most 100")
    if not 0 <= args.shot_pixel <= 254:
        p.error("--shot-pixel must be 0 to 254")
    if args.shot_width < 16:
        p.error("--shot-width must be at least 16")
    for name in ("shot_still", "shot_gap", "replay_longest"):
        if getattr(args, name) <= 0:
            p.error(f"--{name.replace('_', '-')} must be more than 0")
    for name in ("shot_shortest", "replay_before", "replay_after"):
        if getattr(args, name) < 0:
            p.error(f"--{name.replace('_', '-')} must not be negative")
    if args.shot_longest < args.shot_shortest:
        p.error("--shot-longest must not be less than --shot-shortest")
    # A clip starts playing once the table has been still for --shot-still, and its first frame must still be
    # in memory then (and a little later, for Replay last shot).
    needed = args.replay_longest + args.shot_still
    if args.history < needed:
        p.error(f"--history must be at least --replay-longest + --shot-still ({needed:g} s)")


def shot_settings(args: argparse.Namespace) -> tuple[ShotSettings, ClipSettings]:
    shot = ShotSettings(
        motion=args.shot_motion,
        pixel=args.shot_pixel,
        still=args.shot_still,
        shortest=args.shot_shortest,
        longest=args.shot_longest,
        width=args.shot_width,
        gap=args.shot_gap,
    )
    clip = ClipSettings(before=args.replay_before, after=args.replay_after, longest=args.replay_longest)
    return shot, clip


def make_feed(
    name: str,
    spec: str,
    args: argparse.Namespace,
    rotate: int,
    crop=None,
    history: float = 0.0,
    on_frame: FrameWatcher | None = None,
) -> Feed:
    return Feed(
        name,
        lambda: open_source(spec, args.width, args.height, args.fps),
        args.delay,
        make_transform(rotate, crop),
        args.jpeg_quality,
        history=history,
        on_frame=on_frame,
    )


def make_feeds(
    args: argparse.Namespace, history: float = 0.0, on_table_frame: FrameWatcher | None = None
) -> tuple[Feed, Feed | None]:
    """The table feed and, if `--stroke` was given, the stroke feed. Not started yet.

    Both keep `history` seconds of frames for shot replays; `on_table_frame` sees every table frame.
    """
    table = make_feed("table", args.camera, args, args.rotate, args.crop, history, on_table_frame)
    stroke = None
    if args.stroke:
        stroke = make_feed("stroke", args.stroke, args, args.stroke_rotate, history=history)
    return table, stroke
