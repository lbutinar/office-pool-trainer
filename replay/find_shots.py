"""Lists the shots the detector finds in a video file, to tune the shot options on clips filmed at the table.

Reads the clip as fast as it can (not in real time) with the same options as `web.py`, and prints each shot
and how many balls it found. With `--moves` it also lists every second in which a ball moved. Example:

    python replay/find_shots.py table-clip.mp4 --crop 460,290,1040,740 --shot-move 0.2

Then pass the options that work to `web.py`.
"""

from __future__ import annotations

import argparse
import sys

import cv2
import numpy as np
from frames import make_transform
from options import add_shot_options, check_shot_options, crop_arg, shot_settings
from shot_replay import ClipSettings, clip_for
from shots import Shot, ShotDetector, ShotSettings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("clip", help="video file filmed by the table camera")
    p.add_argument("--rotate", type=int, default=0, choices=[0, 90, 180, 270], help="turn the table image")
    p.add_argument("--crop", type=crop_arg, help="cut the table image to x,y,w,h (camera pixels)")
    p.add_argument("--moves", action="store_true", help="also list every second in which a ball moved")
    add_shot_options(p)
    args = p.parse_args(argv)
    check_shot_options(p, args)
    return args


def find_shots(
    frames, fps: float, settings: ShotSettings
) -> tuple[list[tuple[float, Shot]], list[tuple[int, int]]]:
    """Run the detector over `frames` at `fps`: (time found, shot) for every shot, and for every frame the
    number of balls found and of balls that moved."""
    detector = ShotDetector(settings)
    shots, counts = [], []
    for i, frame in enumerate(frames):
        t = i / fps
        shot = detector.update(t, frame)
        counts.append((detector.balls, detector.moving_balls))
        if shot is not None:
            shots.append((t, shot))
    return shots, counts


def read_frames(path: str, transform):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise OSError(f"cannot open video file {path!r}")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                return
            yield transform(frame)
    finally:
        cap.release()


def report(
    shots: list[tuple[float, Shot]],
    counts: list[tuple[int, int]],
    clip: ClipSettings,
    fps: float = 30.0,
    moves: bool = False,
) -> str:
    lines = []
    for n, (reported, shot) in enumerate(shots, start=1):
        c = clip_for(shot, n, clip)
        lines.append(
            f"shot {n}: balls moved {shot.start:.1f}-{shot.end:.1f} s ({shot.duration:.1f} s), found at "
            f"{reported:.1f} s, replay {c.start:.1f}-{c.end:.1f} s"
        )
    if not shots:
        lines.append("no shots found")
    if moves:
        # One line per second in which a ball moved: the most balls moving at once, and how many frames.
        per_second: dict[int, list[int]] = {}
        for i, (_, moving) in enumerate(counts):
            if moving:
                per_second.setdefault(int(i / fps), []).append(moving)
        for second, moving in sorted(per_second.items()):
            lines.append(f"  {second} s: up to {max(moving)} balls moving, in {len(moving)} frames")
    if counts:
        found = [balls for balls, _ in counts]
        lines.append(
            f"balls found per frame: median {int(np.median(found))}, fewest {min(found)}, most {max(found)}"
        )
    return "\n".join(lines)


def main() -> None:
    args = parse_args()
    cap = cv2.VideoCapture(args.clip)
    fps = cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    fps = fps if 1 <= fps <= 240 else 30.0
    settings, clip = shot_settings(args)
    try:
        shots, counts = find_shots(
            read_frames(args.clip, make_transform(args.rotate, args.crop)), fps, settings
        )
    except OSError as e:
        sys.exit(str(e))
    print(report(shots, counts, clip, fps, args.moves))


if __name__ == "__main__":
    main()
