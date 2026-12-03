import pytest
from window import ScreenWindow, is_screen_window

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


@pytest.mark.parametrize(
    ("title", "program", "expected"),
    [
        (
            "Pool trainer - [InPrivate] - Microsoft\u200b Edge",
            EDGE,
            True,
        ),  # the kiosk window, as Edge titles it
        ("Pool trainer - [InPrivate] - Microsoft\u200b Edge", r"C:\Tools\notepad.exe", False),
        ("Pool trainer - Profile 1 - Microsoft\u200b Edge", EDGE, False),  # someone's own Edge window
        ("Pool trainer and 2 more pages - [InPrivate] - Microsoft\u200b Edge", EDGE, False),
        ("Pool trainer notes - [InPrivate] - Microsoft\u200b Edge", EDGE, False),
        ("Starting the pool trainer… - [InPrivate] - Microsoft\u200b Edge", EDGE, False),
    ],
)
def test_only_the_kiosk_screen_window_is_matched(title, program, expected):
    assert is_screen_window(title, program) is expected


def test_screen_window_does_nothing_where_unavailable():
    window = ScreenWindow()
    window.available = False
    assert window.minimise() == 0 and window.close() == 0
