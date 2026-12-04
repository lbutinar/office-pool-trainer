"""Shot detection on the table camera: a ball starts moving, then every ball is still again.

Only the balls count. People walking round the table, a cue being lined up, an arm over the cloth or its
shadow are not balls, so they never start or extend a shot. On every frame:

1. Find the table: the cloth's colour is the typical colour of the middle of the picture, allowing for shadows
   and for the cloth looking a little different towards the edges.
2. Find the balls: blobs on the table whose colour stands out from the cloth around them (not from one cloth
   colour for the whole table: the lamp lights the cloth unevenly, and the camera's exposure changes),
   ball-sized for this table, round or oval, and not on the cushions. Pockets and rails touch the table's
   edge, specks of light on the cushions are too close to it, and an arm or a cue reaching in is too big or
   too thin. The table is cut to the box it usually fills, so something of the cloth's colour touching it
   (jeans against the rail) does not make it bigger.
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

MAX_FRAME_GAP = 1.0  # seconds without frames (a camera reconnecting) that start detection afresh
MAX_JUMP = (
    2.0  # ball widths: a ball further than this from where it was is not the same ball (3 m/s at 30 fps)
)
TABLE_MEMORY = 60.0  # seconds of the table's outline the box it usually fills is taken from
TABLE_SAMPLE = 0.5  # seconds between the outlines kept for that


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
    white each one is (for the cue ball's trail, see trails.py) and the small picture's width."""

    centres: np.ndarray  # shape (n, 2)
    width: float  # median ball width in pixels, 0 when no ball was found
    whiteness: np.ndarray = field(default_factory=lambda: np.zeros(0))  # shape (n,), 0 to 1
    picture_width: int = 0
    # The box (x, y, width, height) of the largest patch of cloth, before it is cut to the usual box; None
    # when no cloth was found.
    cloth_box: tuple[int, int, int, int] | None = None

    def __len__(self) -> int:
        return len(self.centres)


NO_BALLS = Balls(np.zeros((0, 2)), 0.0)


def shrink(frame: Frame, width: int) -> Frame:
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(frame, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)


def cloth_mask(hsv: np.ndarray, s: ShotSettings) -> np.ndarray:
    """Pixels that look like the cloth: the hue of the middle of the picture, maybe in shadow."""
    h, w = hsv.shape[:2]
    middle = hsv[h // 4 : 3 * h // 4 : 2, w // 4 : 3 * w // 4 : 2].reshape(-1, 3)
    hue, sat, val = np.median(middle, axis=0)
    diff = np.abs(hsv[..., 0].astype(np.int16) - int(hue))
    diff = np.minimum(diff, 180 - diff)  # hue goes round: 179 is next to 0
    cloth = (
        (diff <= s.cloth_hue)
        & (hsv[..., 1] >= sat * s.cloth_saturation)
        & (hsv[..., 2] >= val * s.cloth_shadow)
    )
    return cloth.astype(np.uint8) * 255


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


def find_balls(frame: Frame, s: ShotSettings, usual: tuple[int, int, int, int] | None = None) -> Balls:
    """The balls on the cloth in one camera picture. `usual` is the box (x, y, width, height) the cloth
    usually fills: the table is cut to it, grown by `edge`, so something of a colour close to the cloth's
    touching the table (jeans or a shirt against the rail, a blue mat) does not join it."""
    small = shrink(frame, s.width)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    cloth = cloth_mask(hsv, s)
    contours, _ = cv2.findContours(cloth, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return NO_BALLS
    table = max(contours, key=cv2.contourArea)
    outline = tuple(int(v) for v in cv2.boundingRect(table))
    inside = np.zeros_like(cloth)
    cv2.drawContours(inside, [table], -1, 255, -1)
    cloth_width = outline[2]
    if usual is not None:
        x, y, w, h = usual
        grow = round(s.edge * w)
        keep = np.zeros_like(inside)
        keep[max(0, y - grow) : y + h + grow, max(0, x - grow) : x + w + grow] = 255
        inside = cv2.bitwise_and(inside, keep)
        cloth_width = min(cloth_width, w + 2 * grow)
    # Whatever lies on the table and stands out from the cloth around it. Closing fills in balls whose colour
    # is partly close to the cloth's (a blue ball on blue cloth).
    holes = cv2.bitwise_and(inside, stands_out(small, inside, s))
    kernel = np.ones((3, 3), np.uint8)
    holes = cv2.morphologyEx(cv2.morphologyEx(holes, cv2.MORPH_CLOSE, kernel), cv2.MORPH_OPEN, kernel)
    from_edge = cv2.distanceTransform(inside, cv2.DIST_L2, 3)
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(holes)
    smallest, largest = s.ball_min * cloth_width, s.ball_max * cloth_width
    centres, widths, white = [], [], []
    for i in range(1, count):
        bx, by, bw, bh, area = stats[i]
        width = float(np.sqrt(4 * area / np.pi))  # of a circle with the same area
        if (
            smallest <= width <= largest
            and max(bw, bh) <= s.aspect * min(bw, bh)
            and area >= s.roundness * bw * bh
            and from_edge[round(centroids[i][1]), round(centroids[i][0])] >= s.edge * cloth_width
        ):
            centres.append(centroids[i])
            widths.append(width)
            box = (slice(by, by + bh), slice(bx, bx + bw))
            white.append(whiteness(hsv[box][labels[box] == i]))
    if not centres:
        return Balls(NO_BALLS.centres, 0.0, picture_width=hsv.shape[1], cloth_box=outline)
    return Balls(np.array(centres), float(np.median(widths)), np.array(white), hsv.shape[1], outline)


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

    def __init__(self, settings: ShotSettings):
        self.settings = settings
        # Each recent picture: its time, its balls and where the balls that did not move in it lay.
        self._recent: collections.deque[tuple[float, Balls, np.ndarray]] = collections.deque()
        # The cloth's box every TABLE_SAMPLE seconds over the last TABLE_MEMORY seconds, for the box it
        # usually fills.
        self._boxes: collections.deque[tuple[float, tuple[int, int, int, int]]] = collections.deque()

    def reset(self) -> None:
        self._recent.clear()
        self._boxes.clear()

    def usual_box(self) -> tuple[int, int, int, int] | None:
        """The box the cloth usually fills: the median of each edge over the boxes kept. Someone of the
        cloth's colour leaning on the table for a while doesn't move it; the camera being moved does, within
        TABLE_MEMORY / 2 seconds."""
        if not self._boxes:
            return None
        boxes = np.array([b for _, b in self._boxes], float)
        left, top = np.median(boxes[:, 0]), np.median(boxes[:, 1])
        right, bottom = np.median(boxes[:, 0] + boxes[:, 2]), np.median(boxes[:, 1] + boxes[:, 3])
        return round(left), round(top), round(right - left), round(bottom - top)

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
            self.reset()  # the camera was away: older pictures don't compare, and it may have been moved
        balls = find_balls(frame, s, self.usual_box())
        boxes = self._boxes
        if balls.cloth_box is not None and (not boxes or t - boxes[-1][0] >= TABLE_SAMPLE):
            boxes.append((t, balls.cloth_box))
            while boxes[0][0] < t - TABLE_MEMORY:
                boxes.popleft()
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

    def __init__(self, settings: ShotSettings | None = None):
        self.settings = settings or ShotSettings()
        self._tracker = BallTracker(self.settings)
        self._start: float | None = None  # first frame with a moving ball of the shot under way
        self._last_motion = 0.0  # last frame with a moving ball of the shot under way
        self.found = NO_BALLS  # the balls in the last frame (for the trails, see trails.py)
        self.balls = 0  # balls found in the last frame, for tuning (shown in /api/status)
        self.moving_balls = 0  # balls that moved in the last frame, for tuning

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
