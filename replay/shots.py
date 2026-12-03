"""Shot detection on the table camera: motion on the cloth, then the table still again.

The motion is measured on a small, blurred, grey copy of the table picture: the share of pixels that changed
compared with the picture from a moment earlier (`gap`). Comparing with a picture a fifth of a second old
rather than the previous frame still sees a ball that is only creeping. This costs about a millisecond per
frame, so it runs on every frame of the table camera (decision record 0002, point 6).

A shot starts with the first frame that has motion and ends once the table has been still for `still`
seconds. Motion that is too short (a flicker, a hand passing the edge) or too long (racking, someone leaning
on the table) is not a shot. All thresholds are settings, to be tuned on clips filmed at the table (see
`find_shots.py`).
"""

from __future__ import annotations

import collections
from dataclasses import dataclass

import cv2
import numpy as np
from frames import Frame

MAX_FRAME_GAP = 1.0  # seconds without frames (a camera reconnecting) that start detection afresh


@dataclass(frozen=True)
class ShotSettings:
    """When motion counts, and when it makes a shot. Command-line options in `options.py`."""

    motion: float = 0.05  # percent of the picture that must change for the table to count as moving
    pixel: int = 20  # how much a pixel's grey level (0-255) must change to count as changed
    still: float = 1.5  # seconds without motion that end a shot
    shortest: float = 0.3  # seconds: shorter motion is not a shot
    longest: float = 20.0  # seconds: longer motion is not a shot (racking, someone leaning on the table)
    width: int = 320  # width of the small picture motion is measured on, in pixels
    gap: float = 0.2  # seconds between the two pictures that are compared


@dataclass(frozen=True)
class Shot:
    """One shot: when the motion started and when it stopped (seconds on the feed's clock)."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def small_grey(frame: Frame, width: int) -> np.ndarray:
    """The picture as a small, blurred, grey image, so camera noise and JPEG blocks don't count as motion."""
    grey = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    h, w = grey.shape
    if w > width:
        grey = cv2.resize(grey, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(grey, (5, 5), 0)


def changed_share(a: np.ndarray, b: np.ndarray, pixel: int) -> float:
    """Percent of pixels whose grey level differs by more than `pixel` between two small pictures."""
    return 100.0 * np.count_nonzero(cv2.absdiff(a, b) > pixel) / a.size


class MotionMeter:
    """Measures how much of the picture moved, frame by frame."""

    def __init__(self, settings: ShotSettings):
        self.settings = settings
        self._recent: collections.deque[tuple[float, np.ndarray]] = collections.deque()

    def reset(self) -> None:
        self._recent.clear()

    def measure(self, t: float, frame: Frame) -> float | None:
        """Percent of the picture that changed in the last `gap` seconds; None until there is an older picture
        to compare with (at the start, and after a gap in the frames)."""
        small = small_grey(frame, self.settings.width)
        recent = self._recent
        if recent and (t - recent[-1][0] > MAX_FRAME_GAP or recent[-1][1].shape != small.shape):
            recent.clear()  # the camera was away or changed size: older pictures don't compare
        # Keep only the newest picture that is at least `gap` old, and everything after it.
        while len(recent) > 1 and recent[1][0] <= t - self.settings.gap:
            recent.popleft()
        reference = recent[0][1] if recent and recent[0][0] <= t - self.settings.gap else None
        recent.append((t, small))
        return None if reference is None else changed_share(reference, small, self.settings.pixel)


class ShotDetector:
    """Feed it every table frame with `update`; it returns a `Shot` once a shot has ended."""

    def __init__(self, settings: ShotSettings | None = None):
        self.settings = settings or ShotSettings()
        self._meter = MotionMeter(self.settings)
        self._start: float | None = None  # first frame with motion of the shot under way
        self._last_motion = 0.0  # last frame with motion of the shot under way
        self.motion = 0.0  # the last measurement, in percent, for tuning (shown in /api/status)

    @property
    def moving(self) -> bool:
        """Whether a shot (or other motion) is under way."""
        return self._start is not None

    def update(self, t: float, frame: Frame) -> Shot | None:
        measured = self._meter.measure(t, frame)
        if measured is None:  # nothing to compare with: start afresh
            self._start = None
            self.motion = 0.0
            return None
        self.motion = measured
        s = self.settings
        if measured >= s.motion:
            if self._start is None:
                self._start = t
            self._last_motion = t
            return None
        if self._start is None or t - self._last_motion < s.still:
            return None
        shot = Shot(self._start, self._last_motion)
        self._start = None
        return shot if s.shortest <= shot.duration <= s.longest else None
