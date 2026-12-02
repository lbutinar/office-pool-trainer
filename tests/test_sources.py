import cv2
import numpy as np
import pytest
from sources import FileSource, Pacer, TestPatternSource, open_source


class FakeTime:
    """A clock that only moves when someone sleeps."""

    def __init__(self) -> None:
        self.now = 0.0
        self.slept = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.slept += seconds


def test_pacer_spaces_frames_at_fps():
    t = FakeTime()
    pacer = Pacer(30, t.clock, t.sleep)
    for _ in range(31):
        pacer.wait()
    assert t.now == pytest.approx(1.0)


def test_pacer_does_not_burst_after_falling_behind():
    t = FakeTime()
    pacer = Pacer(10, t.clock, t.sleep)
    pacer.wait()
    t.now += 5.0  # a long stall
    pacer.wait()
    assert t.slept == 0.0
    pacer.wait()
    assert t.slept == pytest.approx(0.1)


def test_test_pattern_has_requested_size_and_changes():
    t = FakeTime()
    src = TestPatternSource(320, 180, 30, t.clock, t.sleep, wall_clock=lambda: 0.0)
    first, second = src.read(), src.read()
    assert first.shape == (180, 320, 3)
    assert not np.array_equal(first, second)


@pytest.fixture
def clip(tmp_path):
    path = str(tmp_path / "clip.avi")
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(5):
        writer.write(np.full((48, 64, 3), i * 50, np.uint8))
    writer.release()
    return path


def test_file_source_plays_in_real_time_and_loops(clip):
    t = FakeTime()
    src = FileSource(clip, t.clock, t.sleep)
    frames = [src.read() for _ in range(7)]
    src.close()
    assert all(f is not None and f.shape == (48, 64, 3) for f in frames)
    assert t.now == pytest.approx(0.6)  # 7 frames at 10 fps
    assert abs(int(frames[5].mean()) - int(frames[0].mean())) < 5  # frame 6 is frame 1 again


def test_open_source_picks_the_kind(clip):
    assert isinstance(open_source("test", 64, 48, 30), TestPatternSource)
    src = open_source(clip)
    assert isinstance(src, FileSource)
    src.close()


def test_open_source_rejects_unknown_value(tmp_path):
    with pytest.raises(OSError):
        open_source(str(tmp_path / "missing.mp4"))
