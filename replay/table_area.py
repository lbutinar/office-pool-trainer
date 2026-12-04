"""Where the table is in the picture: learnt once, then locked in place (#50).

The camera hangs fixed from the lamp and `--crop` cuts its picture, so the table is always in the same place.
Finding it again from the cloth's colour on every frame made it wobble with the lamp, the camera's exposure
and anything blue touching the rail. So it is learnt once: for `LEARN_SECONDS` the cloth's pixels
(`cloth_mask`) are taken every `LEARN_STEP` seconds, a pixel that was cloth in at least half of them is cloth,
and the largest patch of those is the table as the camera sees it. Its edge is ragged where the cloth's colour
is off (the dark line where the cloth meets a cushion, a lamp's reflection), so the table is made what a pool
table is: four straight sides, each a line fitted along the patch's edge away from the pockets, meeting at the
corners, with a pocket cut out at each corner and halfway along each long side. From then on it does not move:
balls are looked for only on it (shots.py), and the virtual table draws it (layout.py).

It is saved in a file (`table.json` in the `--data` folder) with the size of the small picture the balls are
found on and the camera options that shape the picture, and used again on the next start, so a restart or a
deploy doesn't learn it again. If any of those change, it is learnt again by itself. If the camera itself is
moved, delete the file: the app learns the table again when it next starts.

Until the table is learnt (the first `LEARN_SECONDS` ever, or after a change), the balls are found on the
table as it looks in each frame, as before.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np

if TYPE_CHECKING:
    from shots import ShotSettings

log = logging.getLogger("table")

LEARN_SECONDS = 10.0  # seconds of pictures the table is learnt from
LEARN_STEP = 0.5  # seconds between the pictures taken for that
# The share of the picture a table fills: at the table about 0.65. Less than the smallest is no table; more
# than the largest is a picture of one colour all over (a dark or covered camera), where all looks like cloth.
SMALLEST_TABLE = 0.2
LARGEST_TABLE = 0.9
# The stretches of each side, as shares of its length, that its straight line is fitted to: away from the
# pockets in the corners and halfway along.
SIDE_SPANS = ((0.1, 0.4), (0.6, 0.9))
LEAST_FIT = 0.9  # the straight table must cover this share of the patch, and the patch this share of it
NOTCH = 1.5  # pixels: edge points further inside a side's line than this are a notch, not the side
# A pocket's radius, as a share of the table's width: cut out of where balls are looked for. At the table the
# middle pockets' mouths are about 6 % of the width across and the corners' a little wider.
POCKET = 0.035


def cloth_mask(hsv: np.ndarray, s: ShotSettings) -> np.ndarray:
    """Pixels that look like the cloth (255): the hue of the middle of the picture, maybe in shadow."""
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


def largest_patch(mask: np.ndarray) -> np.ndarray | None:
    """The outline (contour points, shape (n, 1, 2)) of the largest patch of `mask`, or None."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return max(contours, key=cv2.contourArea) if contours else None


class TableArea:
    """The table in the small picture: its outline, filled in as a mask (less the pockets, given their
    radius `pocket` in pixels and a four-cornered outline), how far each pixel of it is from its edge, and its
    bounding box (x, y, width, height)."""

    def __init__(self, outline: np.ndarray, size: tuple[int, int], pocket: float = 0.0):
        self.outline = np.asarray(outline, np.int32).reshape(-1, 1, 2)
        self.size = (int(size[0]), int(size[1]))  # the small picture's width and height
        self.pocket = float(pocket)
        w, h = self.size
        self.mask = np.zeros((h, w), np.uint8)
        cv2.drawContours(self.mask, [self.outline], -1, 255, -1)
        self.box = tuple(int(v) for v in cv2.boundingRect(self.outline))
        if self.pocket > 0 and len(self.outline) == 4:
            for x, y in pockets(self.outline.reshape(4, 2)):
                cv2.circle(self.mask, (round(x), round(y)), round(self.pocket), 0, -1)
        self.from_edge = cv2.distanceTransform(self.mask, cv2.DIST_L2, 3)

    @classmethod
    def of_frame(cls, hsv: np.ndarray, s: ShotSettings) -> TableArea | None:
        """The table as it looks in one picture: the largest patch of cloth. None when there is no cloth."""
        outline = largest_patch(cloth_mask(hsv, s))
        return None if outline is None else cls(outline, (hsv.shape[1], hsv.shape[0]))

    def fits(self, picture: np.ndarray) -> bool:
        return (picture.shape[1], picture.shape[0]) == self.size

    def to_json(self, camera: str) -> dict:
        return {
            "camera": camera,
            "size": list(self.size),
            "outline": self.outline.reshape(-1, 2).tolist(),
            "pocket": self.pocket,
            "learnt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    @classmethod
    def from_json(cls, data: dict) -> TableArea:
        return cls(np.array(data["outline"], np.int32), tuple(data["size"]), float(data.get("pocket", 0.0)))


def pockets(corners: np.ndarray) -> list[tuple[float, float]]:
    """Where the six pockets are on a table with these four corners (in order round it): the corners, and
    halfway along the two long sides."""
    c = [(float(x), float(y)) for x, y in corners]
    sides = [(c[i], c[(i + 1) % 4]) for i in range(4)]
    length = [np.hypot(b[0] - a[0], b[1] - a[1]) for a, b in sides]
    long_sides = (0, 2) if length[0] + length[2] >= length[1] + length[3] else (1, 3)
    middles = [
        ((sides[i][0][0] + sides[i][1][0]) / 2, (sides[i][0][1] + sides[i][1][1]) / 2) for i in long_sides
    ]
    return c + middles


def side_points(patch: np.ndarray) -> list[np.ndarray]:
    """Points along the edge of `patch` (a filled mask) on each side, top, right, bottom and left, taken only
    along the stretches `SIDE_SPANS`, away from the pockets."""
    x, y, w, h = cv2.boundingRect(patch)
    top, right, bottom, left = [], [], [], []
    for a, b in SIDE_SPANS:
        for c in range(x + round(a * w), x + round(b * w)):
            rows = np.flatnonzero(patch[y : y + h, c])
            if len(rows):
                top.append((c, y + rows[0]))
                bottom.append((c, y + rows[-1]))
        for r in range(y + round(a * h), y + round(b * h)):
            cols = np.flatnonzero(patch[r, x : x + w])
            if len(cols):
                left.append((x + cols[0], r))
                right.append((x + cols[-1], r))
    return [np.array(p, np.float32).reshape(-1, 2) for p in (top, right, bottom, left)]


def crossing(p: np.ndarray, q: np.ndarray) -> tuple[float, float] | None:
    """Where two lines (vx, vy, x0, y0, as cv2.fitLine gives them) cross; None when they are parallel."""
    vx1, vy1, x1, y1 = (float(v) for v in p)
    vx2, vy2, x2, y2 = (float(v) for v in q)
    det = vx1 * vy2 - vy1 * vx2
    if abs(det) < 1e-6:
        return None
    t = ((x2 - x1) * vy2 - (y2 - y1) * vx2) / det
    return x1 + t * vx1, y1 + t * vy1


def fit_line(points: np.ndarray) -> np.ndarray | None:
    return cv2.fitLine(points, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel() if len(points) >= 10 else None


def outward_of(line: np.ndarray, points: np.ndarray, axis: int, outward: int) -> np.ndarray:
    """How far each point lies outside `line`, in pixels across the side (negative: inside)."""
    along = 1 - axis
    v, p0 = line[:2], line[2:]
    on_line = p0[axis] + (points[:, along] - p0[along]) * v[axis] / v[along]
    return (points[:, axis] - on_line) * outward


def outer_line(points: np.ndarray, axis: int, outward: int) -> np.ndarray | None:
    """A straight line along the outer edge of one side's `points`, taken along its two stretches
    (`SIDE_SPANS`). A notch or a dark line only ever cuts into the cloth, never out of it, and can cut along a
    whole stretch (the line where the cloth meets the cushion, between two pockets). So lines are fitted to
    each stretch and to both, the one with the fewest points more than `NOTCH` pixels outside it is the edge,
    and it is fitted again to the points on it. `axis` is the coordinate across the side (1 for top and
    bottom, 0 for left and right) and `outward` +1 or -1, the way out of the table along it."""
    along = 1 - axis
    if len(points) < 10 or np.ptp(points[:, along]) < 1:
        return None
    split = points[:, along] < np.median(points[:, along])
    candidates = [line for line in map(fit_line, (points, points[split], points[~split])) if line is not None]
    candidates = [line for line in candidates if abs(line[along]) > 0.5]  # along the side, not across it
    if not candidates:
        return None
    best = min(candidates, key=lambda line: int((outward_of(line, points, axis, outward) > NOTCH).sum()))
    on_it = points[np.abs(outward_of(best, points, axis, outward)) <= NOTCH]
    return fit_line(on_it) if len(on_it) >= 10 else best


def straight_table(patch: np.ndarray) -> np.ndarray | None:
    """The four corners (top left, top right, bottom right, bottom left) of the table in `patch`, a filled
    mask of the cloth as the camera sees it: a straight line fitted along the outer edge of each side, where
    they cross. None if a side can't be fitted."""
    top, right, bottom, left = side_points(patch)
    lines = [
        outer_line(top, 1, -1),
        outer_line(right, 0, 1),
        outer_line(bottom, 1, 1),
        outer_line(left, 0, -1),
    ]
    if any(line is None for line in lines):
        return None
    top, right, bottom, left = lines
    corners = [crossing(top, left), crossing(top, right), crossing(bottom, right), crossing(bottom, left)]
    if any(c is None for c in corners):
        return None
    return np.array(corners, np.float32)


class TableLearner:
    """Learns the table from pictures taken every `step` seconds over `seconds`: the pixels that were cloth in
    at least half of them, the largest patch, made straight (`straight_table`) with its pockets cut out.
    Someone leaning over the table for a moment, or blue jeans against the rail, are in too few of them to
    count."""

    def __init__(self, settings: ShotSettings, seconds: float = LEARN_SECONDS, step: float = LEARN_STEP):
        self.settings = settings
        self._needed = max(1, round(seconds / step))
        self._step = step
        self._votes: np.ndarray | None = None
        self._count = 0
        self._last: float | None = None

    def reset(self) -> None:
        self._votes = None
        self._count = 0
        self._last = None

    def add(self, t: float, small: np.ndarray) -> TableArea | None:
        """Take `small` (the small picture, BGR) if it is time for the next one; the table once learnt."""
        if self._last is not None and t - self._last < self._step:
            return None
        if self._votes is not None and self._votes.shape != small.shape[:2]:
            self.reset()  # the picture changed size: start again
        cloth = cloth_mask(cv2.cvtColor(small, cv2.COLOR_BGR2HSV), self.settings) > 0
        if self._votes is None:
            self._votes = np.zeros(cloth.shape, np.uint16)
        self._votes += cloth
        self._count += 1
        self._last = t
        if self._count < self._needed:
            return None
        mostly = (self._votes * 2 >= self._count).astype(np.uint8) * 255
        self.reset()
        outline = largest_patch(mostly)
        if outline is None or not SMALLEST_TABLE <= cv2.contourArea(outline) / mostly.size <= LARGEST_TABLE:
            log.info("table: not found yet, looking again")
            return None
        patch = np.zeros_like(mostly)
        cv2.drawContours(patch, [outline], -1, 255, -1)
        corners = straight_table(patch)
        fit = 0.0 if corners is None else cv2.contourArea(corners) / cv2.contourArea(outline)
        if not LEAST_FIT <= fit <= 1 / LEAST_FIT:
            log.info("table: its sides are not straight, looking again")
            return None
        width = float(np.hypot(*(corners[1] - corners[0])))
        return TableArea(np.round(corners), (mostly.shape[1], mostly.shape[0]), POCKET * width)


class TableLock:
    """The table, locked in place: loaded from `path` if it was learnt with the same `camera` options, else
    learnt from the first pictures and saved there. Without `path` (a clip, a test) it is only learnt."""

    def __init__(self, settings: ShotSettings, path: Path | None = None, camera: str = ""):
        self.path = path
        self.camera = camera
        self._learner = TableLearner(settings)
        self.area: TableArea | None = self._load()

    def _load(self) -> TableArea | None:
        if self.path is None or not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("camera") != self.camera:
                log.info(
                    "table: the camera options changed since %s was saved; learning the table again",
                    self.path,
                )
                return None
            area = TableArea.from_json(data)
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("table: cannot read %s (%s); learning the table again", self.path, e)
            return None
        log.info("table: locked in place as saved in %s, box %s", self.path, area.box)
        return area

    def _save(self, area: TableArea) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part = self.path.with_suffix(".part")
            part.write_text(json.dumps(area.to_json(self.camera)), encoding="utf-8")
            os.replace(part, self.path)
        except OSError as e:
            log.warning("table: cannot save %s (%s); it will be learnt again on the next start", self.path, e)

    def update(self, t: float, small: np.ndarray) -> TableArea | None:
        """The locked table for the small picture `small`, or None while it is being learnt."""
        area = self.area
        if area is not None:
            if area.fits(small):
                return area
            log.info("table: the picture is now %dx%d, not %dx%d; learning the table again",
                     small.shape[1], small.shape[0], *area.size)  # fmt: skip
            self.area = None
        area = self._learner.add(t, small)
        if area is not None:
            self.area = area
            self._save(area)
            where = f", saved in {self.path} (delete it if the camera is moved)" if self.path else ""
            log.info("table: learnt and locked in place, box %s%s", area.box, where)
        return self.area
