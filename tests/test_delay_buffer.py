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
