import numpy as np
import pytest
from frames import decode, encode, make_transform, parse_crop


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
