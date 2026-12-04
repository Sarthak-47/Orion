from orion.ui.presence import ERROR_FLASH, SPEAKING_HOLD, Look, Presence


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def make(**kw):
    clock = Clock()
    state = {"speaking": False, "quiet": False}
    p = Presence(
        speaking=lambda: state["speaking"],
        quiet=lambda: state["quiet"],
        voice_level=lambda: 0.6,
        mic_level=lambda: 0.3,
        clock=clock,
        **kw,
    )
    return p, state, clock


def test_starts_idle_and_follows_the_mode():
    p, _, _ = make()
    assert p.look() is Look.IDLE
    p.set(Look.LISTENING)
    assert p.look() is Look.LISTENING
    p.set(Look.THINKING)
    assert p.look() is Look.THINKING


def test_voice_playing_means_speaking_and_holds_through_short_gaps():
    p, state, clock = make()
    p.set(Look.THINKING)
    state["speaking"] = True
    assert p.look() is Look.SPEAKING
    p.set(Look.IDLE)  # the reply text is done but audio still plays
    assert p.look() is Look.SPEAKING
    state["speaking"] = False  # gap between two sentences
    clock.now += SPEAKING_HOLD / 2
    assert p.look() is Look.SPEAKING
    clock.now += SPEAKING_HOLD
    assert p.look() is Look.IDLE


def test_listening_wins_over_leftover_speech():
    p, state, _ = make()
    state["speaking"] = True
    p.set(Look.LISTENING)
    assert p.look() is Look.LISTENING


def test_error_flashes_then_returns_to_idle():
    p, _, clock = make()
    p.set(Look.THINKING)
    p.flash_error()
    assert p.look() is Look.ERROR
    clock.now += ERROR_FLASH + 0.01
    assert p.look() is Look.IDLE


def test_quiet_mode_overrides_everything():
    p, state, _ = make()
    state["quiet"] = True
    state["speaking"] = True
    p.set(Look.LISTENING)
    assert p.look() is Look.QUIET


def test_level_comes_from_the_mic_or_the_voice():
    p, _, _ = make()
    assert p.level(Look.LISTENING) == 0.3
    assert p.level(Look.SPEAKING) == 0.6
    assert p.level(Look.IDLE) == 0.0


def test_caption_follows_the_look_and_notes_show_for_a_while():
    p, _, clock = make()
    assert p.caption(Look.IDLE) == ""
    assert p.caption(Look.LISTENING) == "listening"
    p.note("online", seconds=2)
    assert p.caption(Look.IDLE) == "online"
    clock.now += 2.1
    assert p.caption(Look.IDLE) == ""
