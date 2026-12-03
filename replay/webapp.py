"""The web screen's server: camera pictures as MJPEG streams, their status as JSON, and the screen page.

The page (`static/screen.html`) asks `/api/status` several times a second and decides what to show. Pictures
come from `/stream/<feed>/<view>`: an MJPEG stream, which a browser shows in a plain `<img>` and keeps
updating. The buffers already hold JPEG frames, so they are sent as they are. The views are `live`, `replay`
(the fixed delay of stage 1) and `shot` (the shot being replayed, see `shot_replay.py`, in step on every
camera).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from frames import Frame, as_jpeg
from shot_replay import ShotReplay

STATIC = Path(__file__).parent / "static"
BOUNDARY = "frame"
VIEWS = ("live", "replay", "shot")
NO_CACHE = {"Cache-Control": "no-cache"}  # pick up new page code right after a deploy

Item = Frame | bytes


class StreamFeed(Protocol):
    """What the web screen needs from a camera feed (see feed.Feed)."""

    name: str
    delay: float
    error: str | None

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def live_item(self) -> Item | None: ...

    def delayed_item(self, now: float) -> Item | None: ...

    def item_at(self, t: float) -> Item | None: ...

    def buffered_seconds(self, now: float) -> float: ...


def pick_item(feed: StreamFeed, view: str, now: float, shot_time: float | None = None) -> Item | None:
    """The frame to send for `view`, or None when the camera has nothing (NO SIGNAL).

    `live` is the newest frame. `replay` is the frame from `delay` seconds ago, or the newest one while the
    replay buffer fills up, so the picture never freezes; the page shows a countdown meanwhile. `shot` is the
    frame from `shot_time` (the moment of the shot replay being shown), or the newest one when no shot is
    being replayed or that moment is no longer kept.
    """
    live = feed.live_item()
    if live is None or view == "live":
        return live
    if view == "shot":
        old = None if shot_time is None else feed.item_at(shot_time)
    else:
        old = feed.delayed_item(now)
    return live if old is None else old


def mjpeg_part(jpeg: bytes) -> bytes:
    head = f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n"
    return head.encode() + jpeg + b"\r\n"


async def mjpeg(
    next_item: Callable[[], Item | None],
    interval: float,
    jpeg_quality: int = 85,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> AsyncIterator[bytes]:
    """Endless MJPEG stream: every `interval` seconds, send the current frame if it is a new one."""
    last: Item | None = None
    while True:
        item = next_item()
        if item is not None and item is not last:
            last = item
            yield mjpeg_part(as_jpeg(item, jpeg_quality))
        await sleep(interval)


def feed_status(feed: StreamFeed, now: float) -> dict:
    return {
        "connected": feed.live_item() is not None,
        "buffered": round(feed.buffered_seconds(now), 1),
        "replay_ready": feed.delayed_item(now) is not None,
        "error": feed.error,
    }


def create_app(
    table: StreamFeed,
    stroke: StreamFeed | None = None,
    fps: int = 30,
    jpeg_quality: int = 85,
    clock: Callable[[], float] = time.monotonic,
    shots: ShotReplay | None = None,
) -> FastAPI:
    """Build the web app. The feeds are started when the server starts and stopped when it stops.

    `shots` replays the shots detected on the table feed; it must be watching that feed's frames (see
    `web.py`). Without it, no shots are replayed.
    """
    shots = shots or ShotReplay(clock=clock)
    feeds = {f.name: f for f in (table, stroke) if f is not None}
    started = uuid.uuid4().hex  # changes on every restart, so the page knows to reload itself
    static_files = {p.name for p in STATIC.iterdir() if p.is_file()}
    interval = 1.0 / (2 * max(1, fps))  # look twice per camera frame, so frames go out with little delay

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for f in feeds.values():
            f.start()
        yield
        for f in feeds.values():
            f.stop()

    app = FastAPI(title="Office pool trainer", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.get("/", include_in_schema=False)
    def home() -> RedirectResponse:
        return RedirectResponse("/screen")

    @app.get("/screen", include_in_schema=False)
    def screen() -> FileResponse:
        return FileResponse(STATIC / "screen.html", headers=NO_CACHE)

    @app.get("/static/{name}", include_in_schema=False)
    def static(name: str) -> FileResponse:
        if name not in static_files:
            raise HTTPException(404)
        return FileResponse(STATIC / name, headers=NO_CACHE)

    @app.get("/api/status")
    def status() -> dict:
        now = clock()
        return {
            "started": started,
            "delay": table.delay,
            "feeds": {name: feed_status(f, now) for name, f in feeds.items()},
            "shots": shots.status(now),
        }

    @app.post("/api/shots/replay")
    def replay_last_shot() -> dict:
        """Play the last shot again (for a missed or skipped replay)."""
        return {"replaying": shots.replay_last()}

    @app.post("/api/shots/skip")
    def skip_replay() -> dict:
        """Stop the shot replay and go back to live (for a wrong detection)."""
        return {"skipped": shots.skip()}

    @app.get("/stream/{name}/{view}")
    def stream(name: str, view: str) -> StreamingResponse:
        feed = feeds.get(name)
        if feed is None or view not in VIEWS:
            raise HTTPException(404)

        def next_item() -> Item | None:
            now = clock()
            return pick_item(feed, view, now, shots.frame_time(now))

        frames = mjpeg(next_item, interval, jpeg_quality)
        return StreamingResponse(
            frames, media_type=f"multipart/x-mixed-replace; boundary={BOUNDARY}", headers=NO_CACHE
        )

    return app
