"""Ball trails on the shot replay: the path each ball has rolled so far, the cue ball's in white.

The shot detector finds the balls on every table frame (see shots.py). `Trails.add` links them from frame to
frame into tracks, one per ball: every ball goes with the nearest track that could have rolled there since it
was last seen (at most `MAX_JUMP` ball widths a frame, `FASTEST` ball widths a second); a ball hidden for
longer than `LOST` seconds starts a new track when it shows again. Tracks older than `keep` seconds are
dropped, like the camera pictures.

While a shot is replayed, every picture gets the tracks from the clip's start up to its own moment drawn
over it (`paths`, `draw`). Only balls that rolled at least `MOVED` ball widths get a trail, so the balls that
stayed put and the jitter of finding them get none. The cue ball's trail is white, the others' orange like the
replay's label. The cue ball is the whitest ball that rolled. A ball lost for a moment (under an arm, or two
balls touching) leaves two tracks; a track that is about as white as the cue ball's and never on the table at
the same time as it is the cue ball too.
"""

from __future__ import annotations

import bisect
import threading
from dataclasses import dataclass, field

import cv2
import numpy as np
from frames import Frame
from shots import MAX_JUMP, Balls

FASTEST = 60.0  # ball widths a second (3.4 m/s): how far a hidden ball can have rolled
LOST = 0.5  # seconds a ball may be hidden and still go on with its track
MOVED = 1.0  # ball widths a ball must roll to get a trail
WHITE_LEAST = 0.4  # the cue ball is at least this white (see shots.whiteness)
WHITE_MARGIN = 0.1  # how much less white than the cue ball's another piece of its track may be

CUE_COLOUR = (255, 255, 255)  # BGR: white
OTHER_COLOUR = (0, 170, 255)  # BGR: the screen's replay orange, rgb(255 170 0)
THICKNESS = 0.3  # of a ball's width
OPACITY = 0.75
SUBPIXEL = 4  # bits of sub-pixel precision for drawing


@dataclass
class Track:
    """One ball's positions: times, and points in picture widths (x and y both divided by the width)."""

    times: list[float] = field(default_factory=list)
    points: list[tuple[float, float]] = field(default_factory=list)
    white: float = 0.0  # sum of its whiteness in every frame

    @property
    def whiteness(self) -> float:
        return self.white / len(self.times)

    def add(self, t: float, point: tuple[float, float], white: float) -> None:
        self.times.append(t)
        self.points.append(point)
        self.white += white


@dataclass(frozen=True)
class Path:
    """A ball's trail: points in picture widths, its first and last time, and whether it is the cue ball's."""

    points: np.ndarray  # shape (n, 2)
    start: float
    end: float
    whiteness: float
    cue: bool = False


class Trails:
    """The tracks of the balls on the table, for drawing their trails on the replay. Thread-safe: frames are
    added on the table feed's reader thread and drawn on the web server's."""

    def __init__(self, keep: float = 30.0):
        self.keep = keep  # seconds of tracks kept
        self._lock = threading.Lock()
        self._tracks: list[Track] = []
        self.ball_width = 0.0  # in picture widths, from the last frame with balls

    def add(self, t: float, balls: Balls) -> None:
        """The balls found in the frame at time `t`."""
        with self._lock:
            self._tracks = [tr for tr in self._tracks if tr.times[-1] >= t - self.keep]
            if not len(balls) or not balls.picture_width:
                return
            points = balls.centres / balls.picture_width
            width = balls.width / balls.picture_width
            self.ball_width = width
            pairs = []
            for i, track in enumerate(self._tracks):
                hidden = t - track.times[-1]
                if hidden > LOST:
                    continue
                reach = width * max(MAX_JUMP, FASTEST * hidden)
                distances = np.linalg.norm(points - track.points[-1], axis=1)
                pairs += [(distances[j], i, j) for j in np.flatnonzero(distances <= reach)]
            pairs.sort()
            taken_tracks, taken_balls = set(), set()
            for _, i, j in pairs:  # the nearest first
                if i in taken_tracks or j in taken_balls:
                    continue
                taken_tracks.add(i)
                taken_balls.add(j)
                self._tracks[i].add(t, tuple(points[j]), float(balls.whiteness[j]))
            for j in range(len(points)):
                if j not in taken_balls:
                    track = Track()
                    track.add(t, tuple(points[j]), float(balls.whiteness[j]))
                    self._tracks.append(track)

    def paths(self, start: float, end: float) -> list[Path]:
        """The trails from `start` to `end`: the balls that rolled at least `MOVED` ball widths, cue ball
        last (so it is drawn on top)."""
        with self._lock:
            width = self.ball_width
            parts = []
            for track in self._tracks:
                first, after = bisect.bisect_left(track.times, start), bisect.bisect_right(track.times, end)
                if after - first >= 2:
                    times = (track.times[first], track.times[after - 1])
                    parts.append((np.array(track.points[first:after]), times, track.whiteness))
        paths = []
        for points, (first, last), white in parts:
            if np.linalg.norm(points - points[0], axis=1).max() >= MOVED * width:
                paths.append(Path(points, first, last, white))
        return mark_cue_ball(paths)

    def draw(self, frame: Frame, paths: list[Path]) -> Frame:
        """A copy of `frame` with `paths` drawn over it."""
        if not paths:
            return frame
        w = frame.shape[1]
        thickness = max(2, round(self.ball_width * THICKNESS * w))
        lines = frame.copy()
        for path in paths:
            points = np.round(path.points * w * (1 << SUBPIXEL)).astype(np.int32)
            colour = CUE_COLOUR if path.cue else OTHER_COLOUR
            cv2.polylines(lines, [points], False, colour, thickness, cv2.LINE_AA, SUBPIXEL)
        return cv2.addWeighted(lines, OPACITY, frame, 1 - OPACITY, 0)


def mark_cue_ball(paths: list[Path]) -> list[Path]:
    """`paths` with the cue ball's marked and put last: the whitest, if it is white enough, and any other
    about as white that never was on the table at the same time as it (the same ball, lost for a moment)."""
    if not paths:
        return paths
    whitest = max(paths, key=lambda p: p.whiteness)
    if whitest.whiteness < WHITE_LEAST:
        return paths
    cue = [whitest]
    for path in sorted(paths, key=lambda p: -p.whiteness):
        if path is whitest or path.whiteness < whitest.whiteness - WHITE_MARGIN:
            continue
        if all(path.end < c.start or path.start > c.end for c in cue):
            cue.append(path)
    others = [p for p in paths if not any(p is c for c in cue)]
    return others + [Path(c.points, c.start, c.end, c.whiteness, cue=True) for c in cue]
