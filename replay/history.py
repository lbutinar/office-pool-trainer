"""The last few seconds of a camera's frames, so a shot can be played back from them."""

from __future__ import annotations

import bisect
import collections
from typing import Generic, TypeVar

T = TypeVar("T")


class FrameHistory(Generic[T]):
    """Keeps the frames of the last `seconds` seconds and finds the one shown at a given moment."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._frames: collections.deque[tuple[float, T]] = collections.deque()  # (timestamp, frame)

    def push(self, timestamp: float, frame: T) -> None:
        self._frames.append((timestamp, frame))
        while self._frames and self._frames[0][0] < timestamp - self.seconds:
            self._frames.popleft()

    def at(self, t: float) -> T | None:
        """The frame that was the newest at time `t`, or None if `t` is before the oldest frame kept."""
        i = bisect.bisect_right(self._frames, t, key=lambda item: item[0])
        return self._frames[i - 1][1] if i else None

    def clear(self) -> None:
        self._frames.clear()

    def __len__(self) -> int:
        return len(self._frames)
