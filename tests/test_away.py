from pd75m import away


def test_tick_wraparound():
    assert away.elapsed(5000, 2000) == 3000
    assert away.elapsed(1000, 0xFFFFFFFF - 999) == 2000


def test_idle_time_is_sane():
    first = away.idle_seconds()
    assert 0 <= first < 50 * 86400


def test_lock_state_is_readable():
    assert away.is_locked() in (True, False)
