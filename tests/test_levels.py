import numpy as np

from orion.audio.levels import LevelMeter, rms_level


def test_rms_level_is_zero_for_silence_and_capped_at_one():
    assert rms_level(np.zeros(100, np.float32)) == 0.0
    assert rms_level(np.zeros(0, np.float32)) == 0.0
    assert rms_level(np.ones(100, np.float32)) == 1.0
    assert 0 < rms_level(np.full(100, 0.05, np.float32)) < 1


def test_meter_reports_each_level_only_while_it_is_audible():
    now = {"t": 0.0}
    m = LevelMeter(clock=lambda: now["t"])
    m.push(0.5, start=1.0, seconds=0.05)
    m.push(0.9, start=1.05, seconds=0.05)
    assert m.current() == 0.0  # still in the buffer, not heard yet
    now["t"] = 1.01
    assert m.current() == 0.5
    now["t"] = 1.07
    assert m.current() == 0.9
    now["t"] = 1.2
    assert m.current() == 0.0  # finished


def test_clear_drops_everything():
    now = {"t": 1.0}
    m = LevelMeter(clock=lambda: now["t"])
    m.push(0.7, start=0.9, seconds=1.0)
    m.clear()
    assert m.current() == 0.0
