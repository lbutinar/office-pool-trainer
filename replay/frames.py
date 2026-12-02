"""Small image helpers: crop and rotate a camera image, and compress frames for the replay buffer."""

from __future__ import annotations

from collections.abc import Callable

import cv2
import numpy as np

Frame = np.ndarray
Transform = Callable[[Frame], Frame]

_ROTATIONS = {
    0: None,
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def parse_crop(text: str) -> tuple[int, int, int, int]:
    """Parse `x,y,w,h` (pixels in the camera image) into a tuple."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        raise ValueError(f"crop must be x,y,w,h in pixels, got {text!r}")
    x, y, w, h = (int(p) for p in parts)
    if w == 0 or h == 0:
        raise ValueError("crop width and height must be more than 0")
    return x, y, w, h


def make_transform(rotate: int = 0, crop: tuple[int, int, int, int] | None = None) -> Transform:
    """Build a function that crops (in camera-image pixels) and then rotates clockwise by `rotate` degrees."""
    if rotate not in _ROTATIONS:
        raise ValueError(f"rotate must be one of {sorted(_ROTATIONS)}, got {rotate}")
    code = _ROTATIONS[rotate]

    def transform(frame: Frame) -> Frame:
        if crop is not None:
            x, y, w, h = crop
            frame = frame[y : y + h, x : x + w]
        if code is not None:
            frame = cv2.rotate(frame, code)
        return frame

    return transform


def encode(frame: Frame, quality: int) -> Frame | bytes:
    """Compress a frame to JPEG for the buffer. Quality 0 keeps it uncompressed.

    A 1080p frame is about 6 MB raw and about 0.3 MB as JPEG, so 10 s of two cameras fits in well
    under 1 GB instead of several.
    """
    if quality <= 0:
        return frame
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return data.tobytes()


def decode(item: Frame | bytes) -> Frame:
    """Undo `encode`."""
    if isinstance(item, np.ndarray):
        return item
    frame = cv2.imdecode(np.frombuffer(item, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("JPEG decoding failed")
    return frame


def as_jpeg(item: Frame | bytes, quality: int = 85) -> bytes:
    """A buffered frame (see `encode`) as JPEG bytes: as it is if already compressed, else compressed now."""
    if isinstance(item, bytes):
        return item
    return encode(item, max(1, quality))  # type: ignore[return-value]
