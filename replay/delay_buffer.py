"""Frame buffer that hands back frames a fixed number of seconds late."""

import collections


class DelayBuffer:
    def __init__(self, delay: float):
        self.delay = delay
        self._frames = collections.deque()  # (timestamp, frame), oldest first

    def push(self, timestamp: float, frame) -> None:
        self._frames.append((timestamp, frame))
        # Drop frames we will never show: keep only the newest one that is already old enough.
        while len(self._frames) > 1 and self._frames[1][0] <= timestamp - self.delay:
            self._frames.popleft()

    def delayed(self, now: float):
        """Return the frame from about `delay` seconds ago, or None while still buffering."""
        if self._frames and self._frames[0][0] <= now - self.delay:
            return self._frames[0][1]
        return None

    def buffered_seconds(self, now: float) -> float:
        return now - self._frames[0][0] if self._frames else 0.0
