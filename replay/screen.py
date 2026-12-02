"""Lays out what the table screen shows: the main view, an optional stroke-camera view and a live inset."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np
from frames import Frame

REPLAY_COLOR = (0, 170, 255)  # orange (BGR)
LIVE_COLOR = (60, 220, 60)  # green
MUTED_COLOR = (150, 150, 150)  # grey
SIDE_SHARE = 1 / 3  # part of the width the stroke camera gets
INSET_SHARE = 0.28  # inset width as part of the main view's width


@dataclass
class Panel:
    """One picture on the screen with its caption. `frame=None` shows `message` instead."""

    frame: Frame | None
    caption: str
    color: tuple[int, int, int] = MUTED_COLOR
    message: str = "NO SIGNAL"


def fit(frame: Frame, width: int, height: int) -> Frame:
    """Scale `frame` to fit inside width x height, keeping its shape, centred on black."""
    out = np.zeros((height, width, 3), np.uint8)
    h, w = frame.shape[:2]
    scale = min(width / w, height / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    resized = cv2.resize(frame, (nw, nh), interpolation=interp)
    x, y = (width - nw) // 2, (height - nh) // 2
    out[y : y + nh, x : x + nw] = resized
    return out


def put_label(
    img: Frame, text: str, origin: tuple[int, int], color: tuple[int, int, int], scale: float
) -> None:
    """Draw `text` with a dark box behind it so it reads on any background. `origin` is the top-left.

    The text shrinks if needed so it fits inside the image.
    """
    font, x, y = cv2.FONT_HERSHEY_SIMPLEX, origin[0], origin[1]
    while True:
        thickness, pad = max(1, round(2 * scale)), max(4, round(8 * scale))
        (tw, th), base = cv2.getTextSize(text, font, scale, thickness)
        if x + tw + 2 * pad <= img.shape[1] - x or scale <= 0.3:
            break
        scale *= 0.9
    cv2.rectangle(img, (x, y), (x + tw + 2 * pad, y + th + base + 2 * pad), (0, 0, 0), -1)
    cv2.putText(img, text, (x + pad, y + pad + th), font, scale, color, thickness, cv2.LINE_AA)


def render_panel(panel: Panel, width: int, height: int) -> Frame:
    scale = max(0.5, height / 720)
    if panel.frame is None:
        img = np.zeros((height, width, 3), np.uint8)
        font, thickness = cv2.FONT_HERSHEY_SIMPLEX, max(1, round(2 * scale))
        (tw, th), _ = cv2.getTextSize(panel.message, font, scale, thickness)
        org = ((width - tw) // 2, (height + th) // 2)
        cv2.putText(img, panel.message, org, font, scale, MUTED_COLOR, thickness, cv2.LINE_AA)
    else:
        img = fit(panel.frame, width, height)
    if panel.caption:
        margin = round(16 * scale)
        put_label(img, panel.caption, (margin, margin), panel.color, scale)
    return img


def compose(
    width: int, height: int, main: Panel, side: Panel | None = None, inset: Panel | None = None
) -> Frame:
    """Build the full screen image.

    Without a side panel the main view fills the screen. With one, the main view (overhead camera) takes
    the left two thirds and the side view (stroke camera) the right third. The inset (live view) sits in
    the bottom-right corner of the main view.
    """
    screen = np.zeros((height, width, 3), np.uint8)
    main_w = width if side is None else round(width * (1 - SIDE_SHARE))
    screen[:, :main_w] = render_panel(main, main_w, height)
    if side is not None:
        gap = max(2, width // 400)
        screen[:, main_w + gap :] = render_panel(side, width - main_w - gap, height)
    if inset is not None:
        iw = round(main_w * INSET_SHARE)
        ih = round(iw * 9 / 16)
        margin = max(8, height // 60)
        x, y = main_w - iw - margin, height - ih - margin
        border = max(2, height // 360)
        cv2.rectangle(
            screen, (x - border, y - border), (x + iw + border - 1, y + ih + border - 1), inset.color, -1
        )
        screen[y : y + ih, x : x + iw] = render_panel(inset, iw, ih)
    return screen


class FeedView(Protocol):
    """What the screen needs from a camera feed (see feed.Feed)."""

    name: str
    delay: float
    error: str | None

    def live(self) -> Frame | None: ...

    def delayed(self, now: float) -> Frame | None: ...

    def buffered_seconds(self, now: float) -> float: ...


def feed_panel(feed: FeedView, replay: bool, now: float, prefix: str = "") -> Panel:
    """The panel for one feed: its replay, its live picture while the replay fills up, or NO SIGNAL."""
    live = feed.live()
    if live is None:
        return Panel(None, prefix.strip(), message="NO SIGNAL")
    if not replay:
        return Panel(live, f"{prefix}LIVE", LIVE_COLOR)
    delayed = feed.delayed(now)
    if delayed is not None:
        return Panel(delayed, f"{prefix}REPLAY -{feed.delay:g} s", REPLAY_COLOR)
    remaining = max(1, math.ceil(feed.delay - feed.buffered_seconds(now)))
    return Panel(live, f"{prefix}LIVE - replay starts in {remaining} s", LIVE_COLOR)


def screen_panels(
    table: FeedView, stroke: FeedView | None, replay: bool, show_inset: bool, now: float
) -> tuple[Panel, Panel | None, Panel | None]:
    """Choose the main, side and inset panels for the current mode.

    In replay mode the inset shows the table live, so players can line up the next shot while
    watching the last one.
    """
    main = feed_panel(table, replay, now)
    side = feed_panel(stroke, replay, now, prefix="STROKE  ") if stroke is not None else None
    inset = None
    live = table.live()
    if replay and show_inset and live is not None and table.delayed(now) is not None:
        inset = Panel(live, "LIVE", LIVE_COLOR)
    return main, side, inset
