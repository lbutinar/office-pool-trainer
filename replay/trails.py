"""Ball trails on the shot replay: the path each ball has rolled so far, the cue ball's in white.

The shot detector finds the balls on every table frame (see shots.py). `Trails.add` links them from frame to
frame into tracks, one per ball. Each track expects its ball where it would be had it rolled on as it was
rolling, and takes a ball found within `MAX_JUMP` ball widths of there, plus as far as it would have rolled
while it was not seen (it may have bounced off a cushion). A track seen only once does not know its ball's
speed yet, so it takes a ball as far away as the fastest ball rolls (a break), or the ball would start a new
track on every frame while it is fast. Where several balls could go with several tracks, the nearest go
together first, a ball of another colour counting as `COLOUR` ball widths further away per unit of whiteness:
so at a collision the cue ball stays the cue ball, even when it stops on the object ball's spot. A ball hidden
for longer than `LOST` seconds starts a new track when it shows again. Positions older than `keep` seconds are
dropped, like the camera pictures (None keeps them all).

A ball rolling fast is blurred into a streak, which is not found as a ball; without the streaks its trail
stopped where it was last found while it was fast, and caught up only where it slowed down (#40). A streak
goes with a track like a ball does, by its middle, but a round ball goes first and its colour does not count
(blurred, it is the cloth's in part). A ball hit hard from where it lay can be further from there in the next
frame than `MAX_JUMP` allows a ball not yet rolling: a streak whose line runs within `ALONG` ball widths of
where a ball lost in the last `HIT` seconds was last found goes on with its track, as far as the fastest ball
rolls.

While a shot is replayed, every picture gets the tracks from the clip's start up to its own moment drawn
over it (`paths`, `draw`). Only balls that rolled at least `MOVED` ball widths get a trail, so the balls that
stayed put and the jitter of finding them get none. The cue ball's trail is white, the others' orange like
the replay's label. Of the balls that rolled and are about as white as the whitest ball on the table (still
ones included), the cue ball is the one that rolled first, since it is hit before the balls it hits: a pale
ball can look as white under a bright lamp, and when the cue ball was not found while it rolled, a stripe does
not get its white trail. A ball lost for a moment (under an arm, or two balls touching) leaves two tracks; a
track that is about as white as the cue ball's and never on the table at the same time as it is the cue ball
too. Which ball is the cue ball is decided once per replay, on the whole clip, so its trail keeps its colour.
"""

from __future__ import annotations

import bisect
import itertools
import threading
from dataclasses import dataclass, field, replace

import cv2
import numpy as np
from frames import Frame
from shots import MAX_JUMP, Balls

FASTEST = 175.0  # ball widths a second (10 m/s, a hard break): no ball rolls faster
LOST = 0.5  # seconds a ball may be hidden and still go on with its track
COLOUR = 10.0  # ball widths that a whiteness difference of 1 counts as, when pairing balls with tracks
STREAK = 0.5  # ball widths a streak counts as further away than a ball, when pairing them with tracks
ALONG = 1.0  # ball widths a ball lost may be from the line of a streak that goes on with its track
HIT = 0.1  # seconds a ball may have been lost for its track to go on with a streak on its line
MOVED = 1.0  # ball widths a ball must roll to get a trail
WHITE_LEAST = 0.4  # the cue ball is at least this white (see shots.whiteness)
WHITE_MARGIN = 0.1  # how much less white than the whitest ball the cue ball, or a piece of its track, may be

CUE_COLOUR = (255, 255, 255)  # BGR: white
OTHER_COLOUR = (0, 170, 255)  # BGR: the screen's replay orange, rgb(255 170 0)
THICKNESS = 0.3  # of a ball's width
OPACITY = 0.75
SUBPIXEL = 4  # bits of sub-pixel precision for drawing


@dataclass
class Track:
    """One ball's positions: times, and points in picture widths (x and y both divided by the width), with
    its whiteness in each frame (None where it was a streak)."""

    times: list[float] = field(default_factory=list)
    points: list[tuple[float, float]] = field(default_factory=list)
    whites: list[float | None] = field(default_factory=list)
    white: float = 0.0  # sum of `whites`
    seen: int = 0  # how many of `whites` are not None
    number: int = 0  # never used again for another track of the same `Trails`

    @property
    def whiteness(self) -> float:
        """How white its ball is, 0 when it was only ever a streak."""
        return self.white / self.seen if self.seen else 0.0

    def add(self, t: float, point: tuple[float, float], white: float | None) -> None:
        self.times.append(t)
        self.points.append(point)
        self.whites.append(white)
        if white is not None:
            self.white += white
            self.seen += 1

    def trim(self, oldest: float) -> None:
        """Forget the positions from before `oldest`."""
        n = bisect.bisect_left(self.times, oldest)
        if n:
            gone = [w for w in self.whites[:n] if w is not None]
            self.white -= sum(gone)
            self.seen -= len(gone)
            del self.times[:n], self.points[:n], self.whites[:n]

    def velocity(self, fastest: float) -> np.ndarray:
        """Picture widths a second, from the last two positions, at most `fastest`."""
        dt = self.times[-1] - self.times[-2] if len(self.times) >= 2 else 0.0
        if dt <= 0:
            return np.zeros(2)
        v = np.subtract(self.points[-1], self.points[-2]) / dt
        speed = float(np.linalg.norm(v))
        return v if speed <= fastest else v * (fastest / speed)


@dataclass(frozen=True)
class Path:
    """A ball's trail: points in picture widths, its first and last time, and whether it is the cue ball's."""

    points: np.ndarray  # shape (n, 2)
    start: float
    end: float
    whiteness: float
    cue: bool = False
    track: int = 0  # which track it comes from, the same for every picture of a replay
    rolled: float = 0.0  # when it had first rolled `MOVED` ball widths from where it was at `start`


class Trails:
    """The tracks of the balls on the table, for drawing their trails on the replay. Thread-safe: frames are
    added on the table feed's reader thread and drawn on the web server's."""

    def __init__(self, keep: float | None = 30.0):
        self.keep = keep  # seconds of positions kept, None for all
        self._lock = threading.Lock()
        self._tracks: list[Track] = []
        self._numbers = itertools.count(1)
        # The numbers of the cue ball's tracks in the replay last shown, by its (start, whole). Read and set
        # whole, without the lock `add` needs.
        self._cue: tuple[tuple[float, float], set[int]] | None = None
        self.ball_width = 0.0  # in picture widths, from the last frame with balls

    def add(self, t: float, balls: Balls) -> None:
        """The balls and streaks found in the frame at time `t`."""
        with self._lock:
            if self.keep is not None:
                for track in self._tracks:
                    track.trim(t - self.keep)
                self._tracks = [tr for tr in self._tracks if tr.times]
            if not balls.picture_width:
                return
            if balls.width:
                self.ball_width = balls.width / balls.picture_width
            width = self.ball_width
            n = len(balls)  # the balls, then the streaks
            points = np.concatenate((balls.centres, balls.streaks)) / balls.picture_width
            if not len(points) or not width:
                return
            whites: list[float | None] = [float(w) for w in balls.whiteness] + [None] * len(balls.streaks)
            colours = np.concatenate((balls.whiteness, np.zeros(len(balls.streaks))))
            extra = np.where(np.arange(len(points)) < n, 0.0, STREAK)
            pairs = []
            for i, track in enumerate(self._tracks):
                hidden = t - track.times[-1]
                if hidden > LOST:
                    continue
                if len(track.times) >= 2:
                    velocity = track.velocity(FASTEST * width)
                    expected = np.asarray(track.points[-1]) + velocity * hidden
                    speed = float(np.linalg.norm(velocity))
                else:  # seen once: its ball may be rolling at any speed, in any direction
                    expected = np.asarray(track.points[-1])
                    speed = FASTEST * width
                reach = width * MAX_JUMP + speed * hidden
                distances = np.linalg.norm(points - expected, axis=1)
                colour = COLOUR * np.abs(colours - track.whiteness) if track.seen else np.zeros(len(points))
                colour[n:] = 0.0  # a streak's colour is partly the cloth's
                costs = distances / width + colour + extra
                pairs += [(costs[j], i, j) for j in np.flatnonzero(distances <= reach)]
            pairs.sort()
            taken_tracks, taken_balls = set(), set()
            for _, i, j in pairs:  # the nearest, of the same colour, balls before streaks
                if i in taken_tracks or j in taken_balls:
                    continue
                taken_tracks.add(i)
                taken_balls.add(j)
                self._tracks[i].add(t, tuple(points[j]), whites[j])
            # A ball hit hard from where it lay: its first streak, on its way, further than MAX_JUMP.
            pairs = []
            for j in range(n, len(points)):
                if j in taken_balls:
                    continue
                for i, track in enumerate(self._tracks):
                    hidden = t - track.times[-1]
                    if i in taken_tracks or hidden > HIT:
                        continue
                    away = points[j] - np.asarray(track.points[-1])
                    distance = float(np.linalg.norm(away))
                    direction = balls.directions[j - n]
                    off_line = abs(float(away[0] * direction[1] - away[1] * direction[0]))
                    if distance <= width * MAX_JUMP + FASTEST * width * hidden and off_line <= ALONG * width:
                        pairs.append((distance, i, j))
            pairs.sort()
            for _, i, j in pairs:  # the nearest first
                if i in taken_tracks or j in taken_balls:
                    continue
                taken_tracks.add(i)
                taken_balls.add(j)
                self._tracks[i].add(t, tuple(points[j]), None)
            for j in range(len(points)):
                if j not in taken_balls:
                    track = Track(number=next(self._numbers))
                    track.add(t, tuple(points[j]), whites[j])
                    self._tracks.append(track)

    def paths(self, start: float, end: float, whole: float | None = None) -> list[Path]:
        """The trails from `start` to `end`: the balls that rolled at least `MOVED` ball widths, cue ball
        last (so it is drawn on top). `whole` is the end of the clip being replayed: which ball is the cue
        ball is then decided on the whole clip, so every picture of a replay has it the same (#44). Decided
        on `start` to `end` only, it can change as the replay goes on, when another ball starts rolling or a
        piece of the cue ball's track comes into the picture."""
        paths, on_table = self._paths(start, end)
        if whole is None or whole <= end:
            return mark_cue_ball(paths, on_table)
        cached = self._cue
        if cached is not None and cached[0] == (start, whole):
            cue = cached[1]
        else:  # once per replay: the same for all its pictures
            cue = {p.track for p in mark_cue_ball(*self._paths(start, whole)) if p.cue}
            self._cue = ((start, whole), cue)
        others = [p for p in paths if p.track not in cue]
        return others + [replace(p, cue=True) for p in paths if p.track in cue]

    def _paths(self, start: float, end: float) -> tuple[list[Path], float]:
        """The trails from `start` to `end`, none of them marked as the cue ball's, and how white the whitest
        ball on the table was (still ones included)."""
        with self._lock:
            width = self.ball_width
            parts = []
            for track in self._tracks:
                first, after = bisect.bisect_left(track.times, start), bisect.bisect_right(track.times, end)
                if after - first >= 2:
                    times = track.times[first:after]
                    parts.append((np.array(track.points[first:after]), times, track.whiteness, track.number))
        paths = []
        for points, times, white, track in parts:
            away = np.linalg.norm(points - points[0], axis=1) >= MOVED * width
            if away.any():
                rolled = times[int(away.argmax())]
                paths.append(Path(points, times[0], times[-1], white, track=track, rolled=rolled))
        return paths, max((white for _, _, white, _ in parts), default=0.0)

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


def mark_cue_ball(paths: list[Path], on_table: float = 0.0) -> list[Path]:
    """`paths` with the cue ball's marked and put last. Of the balls white enough and about as white as the
    whitest ball on the table (`on_table`, still balls included), the cue ball is the one that rolled first:
    it is hit before the balls it hits (a pale ball can look as white as the cue ball under a bright lamp).
    Any other about as white that never was on the table at the same time as it is the cue ball too (the
    same ball, lost for a moment)."""
    white = [p for p in paths if p.whiteness >= max(WHITE_LEAST, on_table - WHITE_MARGIN)]
    if not white:
        return paths
    first = min(white, key=lambda p: (p.rolled, -p.whiteness))
    cue = [first]
    for path in sorted(white, key=lambda p: -p.whiteness):
        if path is first or path.whiteness < first.whiteness - WHITE_MARGIN:
            continue
        if all(path.end < c.start or path.start > c.end for c in cue):
            cue.append(path)
    others = [p for p in paths if not any(p is c for c in cue)]
    return others + [replace(c, cue=True) for c in cue]
