from delay_buffer import DelayBuffer


def test_returns_none_while_buffering():
    b = DelayBuffer(10)
    b.push(0.0, "f0")
    assert b.delayed(5.0) is None


def test_returns_frame_from_delay_seconds_ago():
    b = DelayBuffer(10)
    for t in range(0, 25):
        b.push(float(t), f"f{t}")
    assert b.delayed(24.0) == "f14"


def test_memory_is_bounded():
    b = DelayBuffer(2)
    for t in range(1000):
        b.push(float(t), t)
    assert len(b._frames) <= 4


def test_frame_pushed_during_redraw_does_not_restart_buffering():
    b = DelayBuffer(1.0)
    for i in range(18):  # 0 .. 2.125 s, every 0.125 s
        b.push(i * 0.125, i)
    # The screen read now=2.0625, then the camera thread pushed the 2.125 frame before delayed() ran.
    # That push dropped the 1.0 frame; the 1.125 frame is the right one to show, not "still buffering".
    assert b.delayed(2.0625) == 9


def test_clear_starts_buffering_again():
    b = DelayBuffer(1.0)
    for t in range(5):
        b.push(float(t), t)
    b.clear()
    b.push(5.0, 5)
    assert b.delayed(5.5) is None


def test_newest():
    buf = DelayBuffer(1.0)
    assert buf.newest() is None
    buf.push(0.0, "a")
    buf.push(0.5, "b")
    assert buf.newest() == "b"
