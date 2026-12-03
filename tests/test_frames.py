import cv2
import numpy as np
import pytest
from frames import LENS_CENTRE, LENS_FOCAL, decode, encode, make_transform, parse_crop, straighten_maps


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
    c = np.array(LENS_CENTRE)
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
    cx, cy = LENS_CENTRE
    frame[round(cy) - 1 : round(cy) + 1, round(cx) - 1 : round(cx) + 1] = 255  # the centre of the lens
    out = make_transform(straighten=1.0, crop=(460, 290, 1000, 500))(frame)
    assert out.shape[1] > 1000 and out.shape[0] > 500  # the edges are stretched, not cut off
    ys, xs = np.nonzero(out[:, :, 0])
    # the centre lands where the crop's middle-left/top edges put it, at the same scale
    left = LENS_FOCAL * np.tan((cx - 460) / LENS_FOCAL)
    top = LENS_FOCAL * np.tan((cy - 290) / LENS_FOCAL)
    assert abs(xs.mean() - left) < 1.5 and abs(ys.mean() - top) < 1.5


def tilted_rails(tilt: float, size=(1920, 1080)) -> np.ndarray:
    """Camera image of two parallel lines (like the side cushions), from a camera tilted by `tilt` degrees."""
    w, h = size
    c = np.array(LENS_CENTRE)
    t = -np.radians(tilt)  # the camera looks towards the bottom end, so the top end looks narrower
    img = np.zeros((h, w, 3), np.uint8)
    for x in (-400, 400):
        for y in np.linspace(-350, 350, 200):
            v = np.array([x, y, LENS_FOCAL]) / np.linalg.norm([x, y, LENS_FOCAL])
            cy_, cz = v[1] * np.cos(t) - v[2] * np.sin(t), v[2] * np.cos(t) + v[1] * np.sin(t)
            d = np.array([v[0], cy_])
            p = c + d / np.linalg.norm(d) * LENS_FOCAL * np.arccos(cz)
            cv2.circle(img, tuple(np.round(p).astype(int)), 2, (255, 255, 255), -1)
    return img


def rail_gap(img: np.ndarray) -> tuple[float, float]:
    """Gap between the two lines near the top and near the bottom of the drawn part, in pixels."""
    ys, xs = np.nonzero(img[:, :, 0] > 128)
    y0, y1 = ys.min(), ys.max()

    def gap(y):
        row = xs[np.abs(ys - y) < 3]
        return float(row.max() - row.min())

    return gap(y0 + 0.1 * (y1 - y0)), gap(y1 - 0.1 * (y1 - y0))


def test_tilt_makes_the_rails_parallel_again():
    camera = tilted_rails(5)
    top, bottom = rail_gap(make_transform(straighten=1.0)(camera))
    assert top < bottom - 20  # without --tilt the top of the table looks narrower
    top, bottom = rail_gap(make_transform(straighten=1.0, tilt=5)(camera))
    assert abs(top - bottom) < 4
    top, bottom = rail_gap(make_transform(straighten=1.0, tilt=-5)(tilted_rails(-5)))
    assert abs(top - bottom) < 4


def test_no_tilt_is_the_same_as_before():
    crop = (460, 290, 1040, 740)
    a, b = straighten_maps((1920, 1080), crop), straighten_maps((1920, 1080), crop, tilt=0)
    assert a[0].shape == b[0].shape and np.array_equal(a[0], b[0])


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
