import asyncio

import numpy as np
import pytest
from fastapi.testclient import TestClient
from frames import as_jpeg, decode
from web import parse_args
from webapp import create_app, mjpeg, mjpeg_part, pick_item


class FakeFeed:
    def __init__(self, name: str, delay: float = 10.0):
        self.name, self.delay, self.error = name, delay, None
        self.live: bytes | None = None
        self.delayed: bytes | None = None
        self.buffered = 0.0
        self.started = self.stopped = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def live_item(self):
        return self.live

    def delayed_item(self, now: float):
        return self.delayed

    def buffered_seconds(self, now: float) -> float:
        return self.buffered


def test_pick_item_follows_the_screen_rules():
    feed = FakeFeed("table")
    assert pick_item(feed, "replay", 0) is None  # no signal
    feed.live = b"live"
    assert pick_item(feed, "replay", 0) == b"live"  # still buffering: live, the page shows a countdown
    feed.delayed = b"old"
    assert pick_item(feed, "replay", 0) == b"old"
    assert pick_item(feed, "live", 0) == b"live"
    feed.live = None
    assert pick_item(feed, "replay", 0) is None  # camera gone: no stale replay


def test_mjpeg_sends_each_new_frame_once():
    a, b = b"jpeg-a", b"jpeg-b"
    items = iter([a, a, None, a, b])

    async def no_wait(_: float) -> None:
        pass

    async def first_two():
        stream = mjpeg(lambda: next(items, b), 0.01, sleep=no_wait)
        return [await anext(stream), await anext(stream)]

    assert asyncio.run(first_two()) == [mjpeg_part(a), mjpeg_part(b)]


def test_mjpeg_part_format():
    assert mjpeg_part(b"xyz") == b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 3\r\n\r\nxyz\r\n"


def test_as_jpeg_compresses_raw_frames_and_passes_jpeg_through():
    frame = np.full((16, 16, 3), 120, np.uint8)
    jpeg = as_jpeg(frame)
    assert jpeg[:2] == b"\xff\xd8" and abs(int(decode(jpeg).mean()) - 120) <= 2
    assert as_jpeg(jpeg) is jpeg


@pytest.fixture
def feeds():
    return FakeFeed("table", delay=5.0), FakeFeed("stroke", delay=5.0)


def test_status_reports_each_feed(feeds):
    table, stroke = feeds
    table.live, table.buffered = b"x", 2.04
    with TestClient(create_app(table, stroke)) as client:
        status = client.get("/api/status").json()
    assert status["delay"] == 5.0 and status["started"]
    expected = {"connected": True, "buffered": 2.0, "replay_ready": False, "error": None}
    assert status["feeds"]["table"] == expected
    assert status["feeds"]["stroke"]["connected"] is False


def test_status_without_stroke_camera(feeds):
    with TestClient(create_app(feeds[0])) as client:
        assert list(client.get("/api/status").json()["feeds"]) == ["table"]


def test_feeds_start_and_stop_with_the_server(feeds):
    table, stroke = feeds
    with TestClient(create_app(table, stroke)):
        assert table.started and stroke.started
    assert table.stopped and stroke.stopped


def test_pages_are_served_without_caching(feeds):
    with TestClient(create_app(*feeds)) as client:
        assert client.get("/", follow_redirects=False).headers["location"] == "/screen"
        page = client.get("/screen")
        assert page.status_code == 200 and "screen.js" in page.text
        assert page.headers["cache-control"] == "no-cache"
        assert client.get("/static/screen.js").status_code == 200


@pytest.mark.parametrize(
    "path", ["/static/nope.js", "/static/..%2Fwebapp.py", "/stream/nope/live", "/stream/table/sideways"]
)
def test_unknown_paths_are_not_found(feeds, path):
    with TestClient(create_app(*feeds)) as client:
        assert client.get(path).status_code == 404


def test_web_args():
    args = parse_args(["--camera", "test", "--port", "8001"])
    assert (args.host, args.port, args.log_file, args.delay) == ("127.0.0.1", 8001, None, 10)
    with pytest.raises(SystemExit):
        parse_args(["--port", "0"])


class FakeWindow:
    def __init__(self, available: bool = True, found: int = 1):
        self.available, self.found = available, found
        self.calls: list[str] = []

    def minimise(self) -> int:
        self.calls.append("minimise")
        return self.found

    def close(self) -> int:
        self.calls.append("close")
        return self.found


LOCAL = ("127.0.0.1", 50000)
CONTROL = {"X-Screen-Control": "1"}


@pytest.mark.parametrize("action", ["minimise", "close"])
def test_window_buttons_minimise_and_close_the_screen(feeds, action):
    window = FakeWindow()
    with TestClient(create_app(*feeds, window=window), client=LOCAL) as client:
        response = client.post(f"/api/window/{action}", headers=CONTROL)
    assert response.status_code == 200 and response.json() == {"windows": 1}
    assert window.calls == [action]


@pytest.mark.parametrize(
    ("client_addr", "headers", "action", "code"),
    [
        (("192.168.1.20", 50000), CONTROL, "close", 403),  # another computer on the network
        (LOCAL, {}, "close", 403),  # another web page: browsers can't add the header without asking first
        (LOCAL, CONTROL, "maximise", 404),
    ],
)
def test_window_actions_are_refused_from_elsewhere(feeds, client_addr, headers, action, code):
    window = FakeWindow()
    with TestClient(create_app(*feeds, window=window), client=client_addr) as client:
        assert client.post(f"/api/window/{action}", headers=headers).status_code == code
    assert window.calls == []


def test_window_actions_say_when_they_cannot_work(feeds):
    with TestClient(create_app(*feeds, window=FakeWindow(available=False)), client=LOCAL) as client:
        assert client.post("/api/window/close", headers=CONTROL).status_code == 501
        assert client.get("/api/status").json()["window_controls"] is False
    with TestClient(create_app(*feeds, window=FakeWindow(found=0)), client=LOCAL) as client:
        assert client.post("/api/window/close", headers=CONTROL).status_code == 404
        assert client.get("/api/status").json()["window_controls"] is True
