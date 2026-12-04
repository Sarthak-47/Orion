import numpy as np

from orion.ui.orb_math import AMBER, ICE, OrbAnimator, fibonacci_sphere
from orion.ui.presence import Look


def run(anim, look, level=0.0, frames=60, dt=1 / 30):
    frame = None
    for _ in range(frames):
        frame = anim.step(look, level, dt)
    return frame


def test_sphere_points_are_on_the_unit_sphere_and_spread_out():
    pts = fibonacci_sphere(300)
    assert pts.shape == (300, 3)
    assert np.allclose(np.linalg.norm(pts, axis=1), 1.0)
    assert abs(pts.mean(axis=0)).max() < 0.05  # evenly spread, centred


def test_idle_frame_stays_inside_the_window():
    f = run(OrbAnimator(), Look.IDLE)
    assert np.abs(f.xy).max() < 1.4
    assert f.depth.min() >= 0 and f.depth.max() <= 1
    assert f.rings == []


def test_listening_makes_rings_that_grow_and_fade():
    f = run(OrbAnimator(), Look.LISTENING, level=0.8)
    assert f.rings
    radii = [r for r, _ in f.rings]
    assert max(radii) <= 1.7 and min(radii) >= 1.0
    assert all(0 <= a <= 1 for _, a in f.rings)


def test_speaking_loudly_moves_the_points_more_than_silence():
    quiet = run(OrbAnimator(), Look.SPEAKING, level=0.0)
    loud = run(OrbAnimator(), Look.SPEAKING, level=1.0)
    spread = lambda f: np.linalg.norm(f.xy, axis=1).std()  # noqa: E731
    assert spread(loud) > spread(quiet)


def test_colour_moves_towards_the_state_colour():
    anim = OrbAnimator()
    f = run(anim, Look.CONFIRM, frames=90)
    assert np.allclose(f.color, AMBER, atol=2)
    f = run(anim, Look.IDLE, frames=90)
    assert np.allclose(f.color, ICE, atol=2)


def test_idle_redraws_less_often_than_an_active_orb():
    anim = OrbAnimator()
    assert anim.frame_interval(Look.IDLE) > anim.frame_interval(Look.SPEAKING)
    assert anim.frame_interval(Look.QUIET) > anim.frame_interval(Look.IDLE)
