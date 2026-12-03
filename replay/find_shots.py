"""Lists the shots the detector finds in a video file, to tune the shot options on clips filmed at the table.

Reads the clip as fast as it can (not in real time) with the same options as `web.py`, and prints each shot
and how much of the picture moved. Example:

    python replay/find_shots.py table-clip.mp4 --crop 200,40,1520,1000 --shot-motion 0.08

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
    add_shot_options(p)
    args = p.parse_args(argv)
    check_shot_options(p, args)
    return args


def find_shots(frames, fps: float, settings: ShotSettings) -> tuple[list[tuple[float, Shot]], list[float]]:
    """Run the detector over `frames` at `fps`: (time found, shot) for every shot, and every motion value."""
    detector = ShotDetector(settings)
    shots, motion = [], []
    for i, frame in enumerate(frames):
        t = i / fps
        shot = detector.update(t, frame)
        motion.append(detector.motion)
        if shot is not None:
            shots.append((t, shot))
    return shots, motion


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


def report(shots: list[tuple[float, Shot]], motion: list[float], clip: ClipSettings, threshold: float) -> str:
    lines = []
    for n, (reported, shot) in enumerate(shots, start=1):
        c = clip_for(shot, n, clip)
        lines.append(
            f"shot {n}: motion {shot.start:.1f}-{shot.end:.1f} s ({shot.duration:.1f} s), found at "
            f"{reported:.1f} s, replay {c.start:.1f}-{c.end:.1f} s"
        )
    if not shots:
        lines.append("no shots found")
    if motion:
        q = np.percentile(motion, [50, 90, 99, 100])
        lines.append(
            f"motion in % of the picture (threshold {threshold:g}): median {q[0]:.3f}, 90% {q[1]:.3f}, "
            f"99% {q[2]:.3f}, max {q[3]:.3f}"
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
        shots, motion = find_shots(
            read_frames(args.clip, make_transform(args.rotate, args.crop)), fps, settings
        )
    except OSError as e:
        sys.exit(str(e))
    print(report(shots, motion, clip, settings.motion))


if __name__ == "__main__":
    main()
