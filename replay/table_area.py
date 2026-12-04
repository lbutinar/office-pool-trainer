"""Where the table is in the picture: learnt once, then locked in place (#50).

The camera hangs fixed from the lamp and `--crop` cuts its picture, so the table is always in the same place.
Finding it again from the cloth's colour on every frame made it wobble with the lamp, the camera's exposure
and anything blue touching the rail. So it is learnt once: for `LEARN_SECONDS` the cloth's pixels
(`cloth_mask`) are taken every `LEARN_STEP` seconds, a pixel that was cloth in at least half of them is cloth,
and the largest patch of those, filled in, is the table. From then on it does not move: balls are looked for
only on it (shots.py), and the virtual table draws it (layout.py).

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
# Gaps in the cloth this narrow, as a share of the picture's width, are closed: the dark line where the cloth
# meets a cushion is too dark for cloth and cut a slit along the cushion from a pocket (1-2 px at the table).
# The pockets' notches are far wider (about 5 % of the width), so they stay.
CLOSE_GAP = 0.012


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
    """The table in the small picture: its outline, filled in as a mask, how far each pixel of it is from its
    edge, and its bounding box (x, y, width, height)."""

    def __init__(self, outline: np.ndarray, size: tuple[int, int]):
        self.outline = np.asarray(outline, np.int32).reshape(-1, 1, 2)
        self.size = (int(size[0]), int(size[1]))  # the small picture's width and height
        w, h = self.size
        self.mask = np.zeros((h, w), np.uint8)
        cv2.drawContours(self.mask, [self.outline], -1, 255, -1)
        self.from_edge = cv2.distanceTransform(self.mask, cv2.DIST_L2, 3)
        self.box = tuple(int(v) for v in cv2.boundingRect(self.outline))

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
            "learnt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    @classmethod
    def from_json(cls, data: dict) -> TableArea:
        return cls(np.array(data["outline"], np.int32), tuple(data["size"]))


class TableLearner:
    """Learns the table from pictures taken every `step` seconds over `seconds`: the pixels that were cloth in
    at least half of them, the largest patch, filled in. Someone leaning over the table for a moment, or
    blue jeans against the rail, are in too few of them to count."""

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
        size = max(3, round(CLOSE_GAP * mostly.shape[1]) // 2 * 2 + 1)  # odd
        mostly = cv2.morphologyEx(
            mostly, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        )
        self.reset()
        outline = largest_patch(mostly)
        if outline is None or not SMALLEST_TABLE <= cv2.contourArea(outline) / mostly.size <= LARGEST_TABLE:
            log.info("table: not found yet, looking again")
            return None
        return TableArea(outline, (mostly.shape[1], mostly.shape[0]))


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
