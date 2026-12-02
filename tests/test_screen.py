import numpy as np
from screen import LIVE_COLOR, REPLAY_COLOR, Panel, compose, feed_panel, fit, screen_panels


class FakeFeed:
    name = "t"
    error = None

    def __init__(self, live=None, delayed=None, buffered=0.0, delay=10.0) -> None:
        self._live, self._delayed, self._buffered, self.delay = live, delayed, buffered, delay

    def live(self):
        return self._live

    def delayed(self, now):
        return self._delayed

    def buffered_seconds(self, now):
        return self._buffered


FRAME = np.full((72, 128, 3), 200, np.uint8)


def test_fit_keeps_shape_and_letterboxes():
    out = fit(np.full((100, 100, 3), 255, np.uint8), 200, 100)
    assert out.shape == (100, 200, 3)
    assert out[50, 10].tolist() == [0, 0, 0]  # black bar at the side
    assert out[50, 100].tolist() == [255, 255, 255]


def test_compose_fills_the_screen_in_every_layout():
    main = Panel(FRAME, "REPLAY")
    for side, inset in ((None, None), (Panel(FRAME, "S"), None), (Panel(None, "S"), Panel(FRAME, "LIVE"))):
        assert compose(640, 360, main, side, inset).shape == (360, 640, 3)


def test_panel_shows_replay_when_ready():
    p = feed_panel(FakeFeed(live=FRAME, delayed=FRAME), replay=True, now=0)
    assert p.color == REPLAY_COLOR and "REPLAY -10 s" in p.caption


def test_panel_counts_down_while_buffering():
    p = feed_panel(FakeFeed(live=FRAME, buffered=3.2), replay=True, now=0)
    assert p.color == LIVE_COLOR and "replay starts in 7 s" in p.caption


def test_panel_shows_no_signal_without_camera():
    p = feed_panel(FakeFeed(), replay=True, now=0)
    assert p.frame is None and p.message == "NO SIGNAL"


def test_live_inset_only_during_replay():
    table = FakeFeed(live=FRAME, delayed=FRAME)
    _, side, inset = screen_panels(table, None, replay=True, show_inset=True, now=0)
    assert side is None and inset is not None
    _, _, inset = screen_panels(table, None, replay=False, show_inset=True, now=0)
    assert inset is None
    _, side, _ = screen_panels(table, FakeFeed(live=FRAME), replay=False, show_inset=True, now=0)
    assert side.caption == "STROKE  LIVE"
