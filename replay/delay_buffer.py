"""Frame buffer that hands back frames a fixed number of seconds late."""

import collections


class DelayBuffer:
    def __init__(self, delay: float):
        self.delay = delay
        self._frames = collections.deque()  # (timestamp, frame), oldest first
        self._newest = float("-inf")  # timestamp of the last push

    def push(self, timestamp: float, frame) -> None:
        self._frames.append((timestamp, frame))
        self._newest = max(self._newest, timestamp)
        # Drop frames we will never show: keep only the newest one that is already old enough.
        while len(self._frames) > 1 and self._frames[1][0] <= timestamp - self.delay:
            self._frames.popleft()

    def delayed(self, now: float):
        """Return the frame from about `delay` seconds ago, or None while still buffering."""
        # A frame pushed (on the camera thread) just after the screen read `now` may already have dropped
        # the frame that was exactly old enough. Its replacement is old enough relative to that push, so
        # measure from whichever is later rather than briefly reporting "still buffering".
        if self._frames and self._frames[0][0] <= max(now, self._newest) - self.delay:
            return self._frames[0][1]
        return None

    def newest(self):
        """The frame pushed last, or None when empty."""
        return self._frames[-1][1] if self._frames else None

    def buffered_seconds(self, now: float) -> float:
        return now - self._frames[0][0] if self._frames else 0.0

    def clear(self) -> None:
        """Forget all frames, for example after the camera reconnects."""
        self._frames.clear()
        self._newest = float("-inf")
