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


# The table camera's 180 degree lens: how many pixels from the centre of a 1920-wide image one radian of view
# angle lands (an "equidistant" fisheye, which most of these lenses roughly are). Fitted on 3 December 2026 so
# that the cushions come out straight, with the centre of the lens at the centre of the image.
LENS_FOCAL = 528.0
LENS_FOCAL_WIDTH = 1920
# Show the view up to this angle from the centre at most: straight lines need the far edges of a 180 degree
# view stretched without limit. The table, cropped, reaches about 60 degrees.
_MAX_ANGLE = np.radians(65)


def straighten_maps(
    size: tuple[int, int],
    region: tuple[int, int, int, int] | None = None,
    strength: float = 1.0,
    focal: float = LENS_FOCAL,
) -> tuple[np.ndarray, np.ndarray]:
    """Maps for `cv2.remap` that take the fisheye curve out of a camera image of `size` (width, height).

    `region` (x, y, w, h in camera pixels, as `--crop`; default the whole image) is the part to show: the
    straightened picture reaches as far as the middle of each of its sides, up to 65 degrees from the
    centre. `strength` 1 makes straight lines straight; less keeps some of the curve, which also stretches
    the edges less (0.5 is a "stereographic" view, where balls stay round). `focal` is for a 1920-wide
    image and is scaled to the real width.
    """
    if not 0 < strength <= 1:
        raise ValueError(f"straighten strength must be more than 0 and at most 1, got {strength}")
    width, height = size
    f = focal * width / LENS_FOCAL_WIDTH
    cx, cy = (width - 1) / 2, (height - 1) / 2
    x, y, w, h = region if region is not None else (0, 0, width, height)

    def out_offset(dist: float) -> float:  # distance from the centre on one axis, camera -> straightened
        theta = min(abs(dist) / f, _MAX_ANGLE)  # view angle
        return float(np.sign(dist) * f * np.tan(strength * theta) / strength)

    left, right = out_offset(x - cx), out_offset(x + w - 1 - cx)
    top, bottom = out_offset(y - cy), out_offset(y + h - 1 - cy)
    xs, ys = np.meshgrid(
        np.arange(round(right - left) + 1, dtype=np.float32) + np.float32(left),
        np.arange(round(bottom - top) + 1, dtype=np.float32) + np.float32(top),
    )
    r_out = np.hypot(xs, ys)
    theta = np.arctan(r_out * strength / f) / strength
    scale = np.divide(f * theta, r_out, out=np.ones_like(r_out), where=r_out > 0)
    return cv2.convertMaps(xs * scale + np.float32(cx), ys * scale + np.float32(cy), cv2.CV_16SC2)


def make_transform(
    rotate: int = 0,
    crop: tuple[int, int, int, int] | None = None,
    straighten: float | None = None,
    focal: float = LENS_FOCAL,
) -> Transform:
    """Build a function that crops (in camera-image pixels) and then rotates clockwise by `rotate` degrees.

    With `straighten` (a strength, see `straighten_maps`) the crop is also taken out of the fisheye curve.
    """
    if rotate not in _ROTATIONS:
        raise ValueError(f"rotate must be one of {sorted(_ROTATIONS)}, got {rotate}")
    if straighten is not None:
        straighten_maps((16, 16), None, straighten, focal)  # a bad strength fails now, not later
    code = _ROTATIONS[rotate]
    maps: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}  # per camera image size

    def transform(frame: Frame) -> Frame:
        if straighten is not None:
            size = (frame.shape[1], frame.shape[0])
            if size not in maps:
                maps.clear()
                maps[size] = straighten_maps(size, crop, straighten, focal)
            frame = cv2.remap(frame, *maps[size], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        elif crop is not None:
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
