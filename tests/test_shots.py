import math

import cv2
import numpy as np
import pytest
from shots import MotionMeter, Shot, ShotDetector, ShotSettings, changed_share, small_grey

FPS = 30
CLOTH = (40, 110, 20)


def table(x: float, y: float = 180, noise: float = 0.0, rng=None) -> np.ndarray:
    """A 640x360 table with one ball (radius 9, about a real ball's size in a 1920 wide table picture)."""
    frame = np.zeros((360, 640, 3), np.uint8)
    frame[:] = CLOTH
    cv2.circle(frame, (round(x), round(y)), 9, (245, 245, 245), -1, cv2.LINE_AA)
    if noise:
        frame = np.clip(frame + rng.normal(0, noise, frame.shape), 0, 255).astype(np.uint8)
    return frame


def run(detector: ShotDetector, positions, start: float = 0.0) -> list[tuple[float, Shot]]:
    """Feed one ball position per frame at 30 fps; return (time reported, shot) for every shot."""
    found = []
    for i, x in enumerate(positions):
        t = start + i / FPS
        shot = detector.update(t, table(x))
        if shot is not None:
            found.append((t, shot))
    return found


def still(seconds: float, x: float = 100) -> list[float]:
    return [x] * round(seconds * FPS)


def rolling(seconds: float, x0: float = 100, distance: float = 400) -> list[float]:
    """A ball that slows down evenly and stops after `seconds`."""
    n = round(seconds * FPS)
    return [x0 + distance * (1 - (1 - i / n) ** 2) for i in range(1, n + 1)]


def test_small_grey_shrinks_to_width_and_keeps_shape():
    small = small_grey(table(100), 320)
    assert small.shape == (180, 320) and small.dtype == np.uint8
    assert small_grey(table(100)[:, :100], 320).shape == (360, 100)  # never enlarged


def test_changed_share_counts_pixels_that_changed_enough():
    a = np.zeros((10, 10), np.uint8)
    b = a.copy()
    b[0, :5] = 30
    b[1, :5] = 10
    assert changed_share(a, b, 20) == pytest.approx(5.0)
    assert changed_share(a, b, 5) == pytest.approx(10.0)


def test_meter_compares_with_the_picture_from_gap_seconds_ago():
    meter = MotionMeter(ShotSettings(gap=0.2))
    assert meter.measure(0.0, table(100)) is None  # nothing older yet
    assert meter.measure(0.1, table(100)) is None
    assert meter.measure(0.2, table(100)) == 0.0
    assert meter.measure(0.3, table(300)) > 0.1


def test_still_table_and_camera_noise_are_not_shots():
    rng = np.random.default_rng(1)
    detector = ShotDetector()
    for i in range(2 * FPS):
        assert detector.update(i / FPS, table(100, noise=4, rng=rng)) is None
    assert detector.motion < 0.01 and not detector.moving


def test_a_ball_that_rolls_and_stops_is_one_shot():
    detector = ShotDetector(ShotSettings(still=1.5))
    found = run(detector, still(2) + rolling(3) + still(4, x=500))
    assert len(found) == 1
    reported, shot = found[0]
    assert shot.start == pytest.approx(2.0, abs=0.05)
    assert shot.end == pytest.approx(5.0, abs=0.25)  # the ball crawls at the end; the gap adds up to 0.2 s
    assert reported == pytest.approx(shot.end + 1.5, abs=0.05)


def test_shots_one_after_another():
    detector = ShotDetector()
    positions = still(1) + rolling(2) + still(3, 500) + rolling(2, 500, -300) + still(3, 200)
    assert len(run(detector, positions)) == 2


def test_motion_must_stay_away_for_still_seconds_to_end_a_shot():
    detector = ShotDetector(ShotSettings(still=1.5))
    # The ball stops for 1 s (less than --shot-still), then rolls on: still one shot.
    positions = still(1) + rolling(1) + still(1, 500) + rolling(1, 500, -200) + still(3, 300)
    found = run(detector, positions)
    assert len(found) == 1
    assert found[0][1].duration == pytest.approx(3.0, abs=0.25)


def test_a_flicker_is_not_a_shot():
    detector = ShotDetector(ShotSettings(shortest=0.3))
    positions = still(1) + [400] * 2 + still(3)  # the ball "jumps" for two frames
    assert run(detector, positions) == []


def test_motion_longer_than_longest_is_not_a_shot():
    detector = ShotDetector(ShotSettings(longest=5.0))
    wobble = [100 + 100 * math.sin(i / 5) for i in range(8 * FPS)]  # someone racking for 8 s
    assert run(detector, still(1) + wobble + still(3)) == []


def test_a_gap_in_the_frames_drops_the_shot_under_way():
    detector = ShotDetector()
    run(detector, still(1) + rolling(1))
    assert detector.moving
    # The camera was away for 3 s; it comes back with the ball still.
    assert run(detector, still(4, 500), start=5.0) == []
    assert not detector.moving


@pytest.mark.parametrize("motion", [0.01, 0.05, 0.2])
def test_threshold_decides_what_counts_as_motion(motion):
    detector = ShotDetector(ShotSettings(motion=motion))
    # A slow ball: 20 px/s, about 8 cm/s on a real table.
    slow = [100 + 20 * i / FPS for i in range(3 * FPS)]
    found = run(detector, still(1) + slow + still(3, slow[-1]))
    assert len(found) == (1 if motion <= 0.1 else 0)
