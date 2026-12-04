"""Shot detection on the table camera: a ball starts moving, then every ball is still again.

Only the balls count. People walking round the table, a cue being lined up, an arm over the cloth or its
shadow are not balls, so they never start or extend a shot. On every frame:

1. The table: learnt once from the cloth's colour and then locked in place, since the camera doesn't move
   (table_area.py). Until it is learnt, the table as it looks in each frame.
2. Find the balls: blobs on the table whose colour stands out from the cloth around them (not from one cloth
   colour for the whole table: the lamp lights the cloth unevenly, and the camera's exposure changes),
   ball-sized for this table, round or oval, and not on the cushions: on the locked table only the playing
   surface inside the cushions' noses counts, so a cushion's face and the dark line under its nose can't join
   a ball lying against it. An arm or a cue reaching in is too big or too thin. A ball rolling fast is
   blurred into a streak along its way, too long or too thin for a ball: such streaks are found apart from
   the balls, for the trails only (see trails.py), and do not count for shots.
3. Match every ball with the nearest ball a frame ago and `gap` seconds ago (only when each is the other's
   nearest, so a ball that reappears from under a hand is not taken for a moving one). A ball has moved if
   it is `move` ball widths or more from its match, and from every spot a ball was found on in the `jitter`
   seconds before that: a still ball found a few pixels off, back and forth, keeps coming back to them.
   Comparing with a moment ago as well as the last frame also sees a ball that is only creeping.

A shot starts with the first frame in which a ball moved and ends once no ball has moved for `still`
seconds. Ball movement that is too short (a nudge) or too long (racking) is not a shot. All thresholds are
settings, tuned on clips filmed at the table with `find_shots.py`. This runs on a small copy of the picture
and costs a few milliseconds per frame.
"""

from __future__ import annotations

import collections
from dataclasses import dataclass, field

import cv2
import numpy as np
from frames import Frame
from table_area import TableArea, TableLock

MAX_FRAME_GAP = 1.0  # seconds without frames (a camera reconnecting) that start detection afresh
MAX_JUMP = (
    2.0  # ball widths: a ball further than this from where it was is not the same ball (3 m/s at 30 fps)
)
# A ball rolling fast, blurred along its way (#40). The faster it rolls the longer and thinner its streak:
# what stands out of it gets thinner as each spot sees the ball for less of the camera's exposure.
STREAK_ACROSS = (0.5, 1.15)  # how wide a streak is across, in ball widths: not a cue, not an arm
STREAK_LONGEST = 6.0  # ball widths: the longest streak (a ball rolls about this far in 1/30 s of a break)
STREAK_FILL = 0.75  # the least share of its box, turned along it, that a streak fills


@dataclass(frozen=True)
class ShotSettings:
    """When balls count as moving, and when that makes a shot. Command-line options in `options.py`."""

    still: float = 1.5  # seconds without a ball moving that end a shot
    shortest: float = 0.5  # seconds (with `gap` included): shorter ball movement is not a shot (a nudge)
    longest: float = 20.0  # seconds: longer ball movement is not a shot (racking)
    width: int = 520  # width of the small picture the balls are found on, in pixels
    gap: float = 0.3  # seconds back to the second picture a ball is compared with
    move: float = 0.15  # how far a ball must move to count, in ball widths
    jitter: float = 1.0  # seconds before `gap` of spots a ball must have left to count as moving
    cloth_hue: int = 12  # how far a colour's hue (0-179) may be from the cloth's to count as cloth
    cloth_shadow: float = 0.35  # how dark the cloth may get in a shadow, as a share of its brightness
    cloth_saturation: float = 0.4  # how grey the cloth may get, as a share of its colour strength
    ball_min: float = 0.015  # the smallest ball, as a share of the cloth's width
    ball_max: float = 0.045  # the largest ball, as a share of the cloth's width
    roundness: float = 0.6  # the least share of its bounding box a ball fills (a circle fills 0.79)
    # How many times wider than tall (or taller than wide) a ball may look. --straighten stretches the picture
    # towards its edges, so balls near the cushions look like ovals up to about 1.8 times as wide as tall.
    aspect: float = 2.2
    edge: float = 0.02  # how far a ball's centre must be from the cloth's edge, as a share of its width
    # On the table locked in place, the playing surface inside the cushions' noses (table_area.py): how far
    # inside the noses a ball's centre must be, as a share of the surface's width. A ball against a cushion
    # lies partly under its nose as the camera sees it, its centre some 4 pixels in on the small picture.
    nose: float = 0.006
    contrast: float = 35.0  # how far a ball's colour is from the cloth around it (CIELAB distance, 0-255)
    surround: float = 0.06  # how far around a spot the cloth's colour is taken from, as a share of the width


@dataclass(frozen=True)
class Shot:
    """One shot: when the first ball started moving and when the last one stopped (feed clock seconds)."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class Balls:
    """The balls found in one picture: their centres (pixels in the small picture), their usual width, how
    white each one is (for the cue ball's trail, see trails.py) and the small picture's width. Also the
    streaks of balls rolling too fast to look round, for the trails: their middles and which way each runs
    (a unit vector, either way along it). They are not in `centres` or `len`, so they never make a shot."""

    centres: np.ndarray  # shape (n, 2)
    width: float  # median ball width in pixels, 0 when no ball was found
    whiteness: np.ndarray = field(default_factory=lambda: np.zeros(0))  # shape (n,), 0 to 1
    picture_width: int = 0
    streaks: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))  # shape (m, 2)
    directions: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))  # shape (m, 2)

    def __len__(self) -> int:
        return len(self.centres)


# On the playing surface, the outermost pixels (this many, on the small picture) are left out of what stands
# out: the dark line under a cushion's nose blurs a pixel or so into it, and where two sides meet at a corner
# jaw that line was thick enough to be found as a ball. A ball against the cushion keeps nearly all of itself.
SURFACE_RIM = 1.5
NO_BALLS = Balls(np.zeros((0, 2)), 0.0)


def shrink(frame: Frame, width: int) -> Frame:
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(frame, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)


def whiteness(hsv: np.ndarray) -> float:
    """How white some pixels are, 0 to 1: bright and without colour. The cue ball is the whitest ball."""
    pixels = hsv.reshape(-1, 3).astype(np.float32) / 255
    return float(np.mean(pixels[:, 2] * (1 - pixels[:, 1])))


def stands_out(small: Frame, inside: np.ndarray, s: ShotSettings) -> np.ndarray:
    """Pixels whose colour is at least `contrast` from the typical colour around them (the median of a square
    `surround` wide, much bigger than a ball, so it is the cloth's colour there). 255 where it stands out.

    Outside the table (`inside` is 0) counts as the cloth's average colour: near a cushion or a pocket the
    square is half rail or more, and its median would make the cloth along the edge stand out, joined to any
    ball lying against the cushion."""
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
    filled = lab.copy()
    filled[inside == 0] = cv2.mean(lab, mask=inside)[:3]
    # The cloth changes colour only slowly across the table, so it is taken on a picture a quarter the size
    # (a median over a big square costs a lot more than the rest of finding the balls) and scaled back up.
    h, w = lab.shape[:2]
    tiny = cv2.resize(filled, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    size = max(3, round(s.surround * tiny.shape[1]) // 2 * 2 + 1)  # odd, as medianBlur needs
    around = cv2.resize(cv2.medianBlur(tiny, size), (w, h), interpolation=cv2.INTER_LINEAR)
    diff = cv2.absdiff(lab, around).astype(np.float32)
    squared = cv2.transform(cv2.multiply(diff, diff), np.ones((1, 3), np.float32))  # summed over L, a and b
    return (squared >= s.contrast**2).astype(np.uint8) * 255


def streak(pixels: np.ndarray, area: int, width: float) -> np.ndarray | None:
    """Which way a blob runs (a unit vector), if it is a ball's streak, else None. `pixels` (shape (k, 2), x
    and y) are the blob's, `area` how many there are and `width` a ball's width in this picture."""
    points = pixels.astype(np.float64)
    points -= points.mean(axis=0)
    _, axes = np.linalg.eigh(points.T @ points)
    along, across = axes[:, 1], axes[:, 0]  # eigh sorts them shortest way first
    length = float(np.ptp(points @ along)) + 1
    breadth = float(np.ptp(points @ across)) + 1
    if (
        STREAK_ACROSS[0] * width <= breadth <= STREAK_ACROSS[1] * width
        and length <= STREAK_LONGEST * width
        and area >= STREAK_FILL * length * breadth
    ):
        return along
    return None


def find_balls(
    frame: Frame, s: ShotSettings, table: TableArea | None = None, ball_width: float = 0.0
) -> Balls:
    """The balls on the cloth in one camera picture. `table` is the table locked in place (table_area.py);
    without it, or when it was learnt on a picture of another size, the table is the largest patch of cloth
    in this picture. Streaks are measured against the balls found in it, or against `ball_width` (pixels in
    the small picture) when it has none."""
    small = shrink(frame, s.width)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    if table is None or not table.fits(small):
        table = TableArea.of_frame(hsv, s)
        if table is None:
            return NO_BALLS
    inside, from_edge, cloth_width = table.mask, table.from_edge, table.box[2]
    margin = (s.nose if table.surface else s.edge) * cloth_width
    # Whatever lies on the table and stands out from the cloth around it. Closing fills in balls whose colour
    # is partly close to the cloth's (a blue ball on blue cloth).
    holes = cv2.bitwise_and(inside, stands_out(small, inside, s))
    if table.surface:
        holes[from_edge < SURFACE_RIM] = 0
    kernel = np.ones((3, 3), np.uint8)
    holes = cv2.morphologyEx(cv2.morphologyEx(holes, cv2.MORPH_CLOSE, kernel), cv2.MORPH_OPEN, kernel)
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(holes)
    smallest, largest = s.ball_min * cloth_width, s.ball_max * cloth_width
    centres, widths, white, others = [], [], [], []
    for i in range(1, count):
        bx, by, bw, bh, area = stats[i]
        if from_edge[round(centroids[i][1]), round(centroids[i][0])] < margin:
            continue
        width = float(np.sqrt(4 * area / np.pi))  # of a circle with the same area
        if (
            smallest <= width <= largest
            and max(bw, bh) <= s.aspect * min(bw, bh)
            and area >= s.roundness * bw * bh
        ):
            centres.append(centroids[i])
            widths.append(width)
            box = (slice(by, by + bh), slice(bx, bx + bw))
            white.append(whiteness(hsv[box][labels[box] == i]))
        elif max(bw, bh) <= STREAK_LONGEST * largest:
            others.append(i)  # maybe a ball's streak
    usual = float(np.median(widths)) if widths else 0.0
    streaks, directions = [], []
    for i in others if usual or ball_width else ():
        bx, by, bw, bh, area = stats[i]
        ys, xs = np.nonzero(labels[by : by + bh, bx : bx + bw] == i)
        direction = streak(np.column_stack((xs, ys)), area, usual or ball_width)
        if direction is not None:
            streaks.append(centroids[i])
            directions.append(direction)
    return Balls(
        np.array(centres).reshape(-1, 2),
        usual,
        np.array(white),
        hsv.shape[1],
        np.array(streaks).reshape(-1, 2),
        np.array(directions).reshape(-1, 2),
    )


def moved_balls(now: Balls, before: Balls, move: float) -> set[int]:
    """Indexes of the balls in `now` that moved since `before`: matched with their nearest ball (each the
    other's nearest, at most MAX_JUMP ball widths away) and at least `move` ball widths from it."""
    if not len(now) or not len(before):
        return set()
    width = now.width
    dist = np.linalg.norm(now.centres[:, None, :] - before.centres[None, :, :], axis=2)
    nearest_before = dist.argmin(axis=1)
    nearest_now = dist.argmin(axis=0)
    moved = set()
    for i, j in enumerate(nearest_before):
        d = dist[i, j]
        if nearest_now[j] == i and move * width <= d <= MAX_JUMP * width:
            moved.add(i)
    return moved


def on_earlier_spots(now: Balls, spots: list[np.ndarray], move: float) -> set[int]:
    """Indexes of the balls in `now` that are less than `move` ball widths from any of `spots` (arrays of
    points, shape (n, 2))."""
    spots = [points for points in spots if len(points)]
    if not len(now) or not spots:
        return set()
    dist = np.linalg.norm(now.centres[:, None, :] - np.concatenate(spots)[None, :, :], axis=2)
    return set(np.flatnonzero(dist.min(axis=1) < move * now.width).tolist())


class BallTracker:
    """Finds the balls in each frame and counts the ones that moved."""

    def __init__(self, settings: ShotSettings, table: TableLock | None = None):
        self.settings = settings
        self.table = table or TableLock(settings)
        # Each recent picture: its time, its balls and where the balls that did not move in it lay.
        self._recent: collections.deque[tuple[float, Balls, np.ndarray]] = collections.deque()
        self._ball_width = 0.0  # in the last picture with balls, for the streaks in one without

    def reset(self) -> None:
        """Forget the recent pictures (the table stays locked)."""
        self._recent.clear()

    def measure(self, t: float, frame: Frame) -> tuple[Balls, int | None]:
        """The balls in `frame` and how many of them moved; None until there are `gap` + `jitter` seconds
        of pictures to compare with (at the start, and after a gap in the frames).

        A ball lying still can be found a few pixels off from frame to frame (a shadow beside it that counts
        as cloth in one frame and not in the next), which looks like a move. It jumps back and forth between
        the same few spots, though, while a rolling ball leaves its spots behind. So a ball counts as moving
        only if it is also `move` ball widths from every spot a still ball was found on in the `jitter`
        seconds before `gap` ago. Only still balls' spots: a ball rolling slowly along the line another ball
        rolled along a moment before would otherwise sit on one of its spots in every frame."""
        s = self.settings
        recent = self._recent
        if recent and t - recent[-1][0] > MAX_FRAME_GAP:
            self.reset()  # the camera was away: older pictures don't compare
        small = shrink(frame, s.width)
        balls = find_balls(small, s, self.table.update(t, small), self._ball_width)
        if balls.width:
            self._ball_width = balls.width
        # Keep the newest picture that is at least `gap` + `jitter` old, and everything after it.
        while len(recent) > 1 and recent[1][0] <= t - s.gap - s.jitter:
            recent.popleft()
        older = [(b, still) for tb, b, still in recent if tb <= t - s.gap]  # oldest first, the last `gap` ago
        moved = None
        if recent and recent[0][0] <= t - s.gap - s.jitter:
            moved = moved_balls(balls, recent[-1][1], s.move)  # since the last frame
            moved |= moved_balls(balls, older[-1][0], s.move)  # since `gap` ago
            if s.jitter > 0:
                moved -= on_earlier_spots(balls, [still for _, still in older], s.move)
        still = np.delete(balls.centres, sorted(moved or ()), axis=0)
        recent.append((t, balls, still))
        return balls, None if moved is None else len(moved)


class ShotDetector:
    """Feed it every table frame with `update`; it returns a `Shot` once a shot has ended."""

    def __init__(self, settings: ShotSettings | None = None, table: TableLock | None = None):
        """`table` keeps the table locked in place (and in which file); by default it is learnt from the
        first frames and kept in memory only."""
        self.settings = settings or ShotSettings()
        self._tracker = BallTracker(self.settings, table)
        self._start: float | None = None  # first frame with a moving ball of the shot under way
        self._last_motion = 0.0  # last frame with a moving ball of the shot under way
        self.found = NO_BALLS  # the balls in the last frame (for the trails, see trails.py)
        self.balls = 0  # balls found in the last frame, for tuning (shown in /api/status)
        self.moving_balls = 0  # balls that moved in the last frame, for tuning

    @property
    def table(self) -> TableLock:
        return self._tracker.table

    @property
    def moving(self) -> bool:
        """Whether a shot (or other ball movement) is under way."""
        return self._start is not None

    def update(self, t: float, frame: Frame) -> Shot | None:
        balls, moved = self._tracker.measure(t, frame)
        self.found = balls
        self.balls = len(balls)
        if moved is None:  # nothing to compare with: start afresh
            self._start = None
            self.moving_balls = 0
            return None
        self.moving_balls = moved
        s = self.settings
        if moved:
            if self._start is None:
                self._start = t
            self._last_motion = t
            return None
        if self._start is None or t - self._last_motion < s.still:
            return None
        shot = Shot(self._start, self._last_motion)
        self._start = None
        return shot if s.shortest <= shot.duration <= s.longest else None
