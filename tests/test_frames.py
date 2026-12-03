import cv2
import numpy as np
import pytest
from frames import LENS_FOCAL, decode, encode, make_transform, parse_crop


def test_parse_crop():
    assert parse_crop("10, 20,300,400") == (10, 20, 300, 400)
    for bad in ("1,2,3", "a,b,c,d", "0,0,0,10", "-1,0,5,5"):
        with pytest.raises(ValueError):
            parse_crop(bad)


def test_transform_crops_then_rotates():
    frame = np.zeros((100, 200, 3), np.uint8)
    frame[10, 20] = 255  # top-left corner of the crop
    out = make_transform(90, (20, 10, 50, 30))(frame)
    assert out.shape == (50, 30, 3)
    assert out[0, 29].tolist() == [255, 255, 255]  # top-left moves to top-right when turned clockwise


def test_transform_rejects_odd_angles():
    with pytest.raises(ValueError):
        make_transform(45)


def fisheye_line(y_world: float, size=(1920, 1080)) -> np.ndarray:
    """A camera image of a straight horizontal line, as the table lens bends it (dots every few pixels)."""
    w, h = size
    c = np.array([(w - 1) / 2, (h - 1) / 2])
    img = np.zeros((h, w, 3), np.uint8)
    for x_world in np.linspace(-700, 700, 300):
        r = np.hypot(x_world, y_world)
        d = np.array([x_world, y_world]) / r * LENS_FOCAL * np.arctan(r / LENS_FOCAL)
        cv2.circle(img, tuple(np.round(c + d).astype(int)), 2, (255, 255, 255), -1)
    return img


def line_bend(img: np.ndarray) -> float:
    """How far the middle of the drawn line strays from a straight line, in pixels."""
    ys, xs = np.nonzero(img[:, :, 0] > 128)
    columns = np.unique(xs)
    middles = np.array([ys[xs == x].mean() for x in columns])  # dots stretched at the edges don't count
    fit = np.polyval(np.polyfit(columns, middles, 1), columns)
    return float(np.abs(middles - fit).max())


def test_straighten_makes_lines_straight():
    camera = fisheye_line(300)
    assert line_bend(camera) > 30  # the lens bends it a lot
    assert line_bend(make_transform(straighten=1.0)(camera)) < 3
    assert line_bend(make_transform(straighten=0.5)(camera)) > 10  # half strength keeps some of the curve


def test_straighten_keeps_the_middle_and_shows_the_crop():
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[539:541, 959:961] = 255  # the centre of the lens
    out = make_transform(straighten=1.0, crop=(460, 290, 1000, 500))(frame)
    assert out.shape[1] > 1000 and out.shape[0] > 500  # the edges are stretched, not cut off
    ys, xs = np.nonzero(out[:, :, 0])
    # the centre lands where the crop's middle-left/top edges put it, at the same scale
    left = LENS_FOCAL * np.tan((959.5 - 460) / LENS_FOCAL)
    top = LENS_FOCAL * np.tan((539.5 - 290) / LENS_FOCAL)
    assert abs(xs.mean() - left) < 1.5 and abs(ys.mean() - top) < 1.5


@pytest.mark.parametrize("strength", [0, -1, 1.5])
def test_straighten_rejects_bad_strength(strength):
    with pytest.raises(ValueError):
        make_transform(straighten=strength)


def test_jpeg_round_trip_is_close_and_smaller():
    ramp = np.linspace(0, 255, 160, dtype=np.uint8)
    frame = np.dstack([np.tile(ramp, (90, 1))] * 3)  # smooth, like a photo of cloth
    data = encode(frame, 90)
    assert isinstance(data, bytes) and len(data) < frame.nbytes
    back = decode(data)
    assert back.shape == frame.shape
    assert np.abs(back.astype(int) - frame.astype(int)).mean() < 3


def test_quality_zero_keeps_raw_frame():
    frame = np.zeros((4, 4, 3), np.uint8)
    assert decode(encode(frame, 0)) is frame
