"""Where frames come from: a USB camera, a phone stream, a video file or a generated test pattern.

Every source has `read()` (the next frame, or None when it has nothing) and `close()`. Video files and the
test pattern are paced to real time, so the replay behaves the same as with a real camera. That is what
lets us develop and test without the table camera.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

Frame = np.ndarray
Clock = Callable[[], float]
Sleep = Callable[[float], None]

TEST_PATTERN = "test"


class Source(Protocol):
    def read(self) -> Frame | None: ...

    def close(self) -> None: ...


class Pacer:
    """Waits between frames so they come out at `fps`, like a camera would deliver them."""

    def __init__(self, fps: float, clock: Clock = time.monotonic, sleep: Sleep = time.sleep):
        self.interval = 1.0 / fps
        self._clock = clock
        self._sleep = sleep
        self._due: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._due is None or now - self._due > self.interval:
            # First frame, or we fell behind: restart the schedule instead of bursting to catch up.
            self._due = now
        elif self._due > now:
            self._sleep(self._due - now)
        self._due += self.interval


class CameraSource:
    """A live camera (device index) or a stream URL, for example a phone running an IP camera app."""

    def __init__(self, target: int | str, width: int, height: int, fps: int):
        self._cap = cv2.VideoCapture(target)
        if isinstance(target, int):
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            self._cap.set(cv2.CAP_PROP_FPS, fps)
        if not self._cap.isOpened():
            self._cap.release()
            raise OSError(f"cannot open camera {target!r}")

    def read(self) -> Frame | None:
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
        self._cap.release()


class FileSource:
    """A video file played in real time and looped, so it can stand in for a camera."""

    def __init__(self, path: str, clock: Clock = time.monotonic, sleep: Sleep = time.sleep):
        self._cap = cv2.VideoCapture(path)
        if not self._cap.isOpened():
            self._cap.release()
            raise OSError(f"cannot open video file {path!r}")
        fps = self._cap.get(cv2.CAP_PROP_FPS)
        self._pacer = Pacer(fps if 1 <= fps <= 240 else 30.0, clock, sleep)

    def read(self) -> Frame | None:
        self._pacer.wait()
        ok, frame = self._cap.read()
        if not ok:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
        self._cap.release()


class TestPatternSource:
    """A generated table with a moving ball and a running clock, for testing without any camera or clip.

    Compare the clock in the replay with the clock in the live inset to see the delay.
    """

    __test__ = False  # not a pytest test class

    def __init__(
        self,
        width: int,
        height: int,
        fps: int,
        clock: Clock = time.monotonic,
        sleep: Sleep = time.sleep,
        wall_clock: Clock = time.time,
    ):
        self.width, self.height = width, height
        self._pacer = Pacer(fps, clock, sleep)
        self._clock = clock
        self._wall_clock = wall_clock
        self._start = clock()
        self._count = 0

    def read(self) -> Frame | None:
        self._pacer.wait()
        t = self._clock() - self._start
        w, h = self.width, self.height
        frame = np.zeros((h, w, 3), np.uint8)
        frame[:] = (40, 110, 20)  # cloth green (BGR)
        cv2.rectangle(frame, (0, 0), (w - 1, h - 1), (20, 50, 90), max(4, h // 30))  # cushions
        r = max(4, h // 40)
        x = int(r + (w - 2 * r) * (0.5 + 0.5 * math.sin(t * 1.3)))
        y = int(r + (h - 2 * r) * (0.5 + 0.5 * math.sin(t * 0.9 + 1.0)))
        cv2.circle(frame, (x, y), r, (245, 245, 245), -1, cv2.LINE_AA)
        wall = self._wall_clock()
        stamp = time.strftime("%H:%M:%S", time.localtime(wall)) + f".{int(wall * 10) % 10}"
        scale = h / 360
        cv2.putText(
            frame, stamp, (int(20 * scale), h - int(24 * scale)), cv2.FONT_HERSHEY_SIMPLEX, scale,
            (255, 255, 255), max(1, int(2 * scale)), cv2.LINE_AA,
        )  # fmt: skip
        cv2.putText(
            frame, f"frame {self._count}", (int(20 * scale), int(40 * scale)), cv2.FONT_HERSHEY_SIMPLEX,
            0.6 * scale, (200, 200, 200), max(1, int(scale)), cv2.LINE_AA,
        )  # fmt: skip
        self._count += 1
        return frame

    def close(self) -> None:
        pass


def open_source(spec: str, width: int = 1280, height: int = 720, fps: int = 30) -> Source:
    """Open a source from a command-line value.

    `spec` is a camera index (`0`), a stream URL (`http://...`, `rtsp://...`), a video file path, or
    `test` for the generated test pattern. Raises OSError when it cannot be opened.
    """
    if spec == TEST_PATTERN:
        return TestPatternSource(width, height, fps)
    if spec.isdigit():
        return CameraSource(int(spec), width, height, fps)
    if "://" in spec:
        return CameraSource(spec, width, height, fps)
    if not Path(spec).is_file():
        raise OSError(f"{spec!r} is not a camera index, a stream URL, a video file or '{TEST_PATTERN}'")
    return FileSource(spec)
