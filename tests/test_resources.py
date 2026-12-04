"""When speech recognition leaves the GPU, and when it comes back."""

from orion.resources import GpuMemory, PowerPlan, ResourceMonitor, Snapshot, decide


def snap(free=6000, busy=0, battery=False, fullscreen=False):
    return Snapshot(GpuMemory(free, 8192, "GPU", busy), battery, fullscreen)


def test_normal_conditions_keep_speech_on_the_gpu():
    plan = decide(snap(), speech_on_cpu_now=False, battery_saver=True)
    assert plan == PowerPlan(False, False, "normal")


def test_low_gpu_memory_moves_speech_to_the_cpu_and_needs_room_to_come_back():
    assert decide(snap(free=500), False, True).speech_on_cpu
    # Once on the CPU, 1.5 GB more is free; it only returns with real room to spare.
    assert decide(snap(free=2000), True, True).speech_on_cpu
    assert not decide(snap(free=3000), True, True).speech_on_cpu


def test_a_game_moves_speech_but_a_fullscreen_video_does_not():
    assert decide(snap(busy=90, fullscreen=True), False, True).reason == "a game is using the GPU"
    assert not decide(snap(busy=10, fullscreen=True), False, True).speech_on_cpu


def test_battery_saver():
    on = decide(snap(battery=True), False, battery_saver=True)
    assert on.speech_on_cpu and on.slow_animation
    off = decide(snap(battery=True), False, battery_saver=False)
    assert not off.speech_on_cpu and not off.slow_animation


def test_no_nvidia_gpu_means_no_vram_rule():
    assert not decide(Snapshot(None, False, False), False, True).speech_on_cpu


def test_monitor_waits_before_switching_back():
    readings = iter([snap(free=500), snap(free=6000), snap(free=6000)])
    now = {"t": 0.0}
    changes = []
    mon = ResourceMonitor(changes.append, read=lambda: next(readings), min_dwell=60, clock=lambda: now["t"])
    assert mon.check_once().speech_on_cpu  # low memory: moves at once
    now["t"] = 30
    assert mon.check_once().speech_on_cpu  # recovered, but only 30 s ago: stays put
    now["t"] = 90
    assert not mon.check_once().speech_on_cpu  # a minute later: back to the GPU
    assert [c.speech_on_cpu for c in changes] == [True, False]


def test_a_failed_reading_changes_nothing():
    def broken():
        raise OSError("nvidia-smi crashed")

    mon = ResourceMonitor(lambda _p: None, read=broken)
    assert mon.check_once() == PowerPlan(False, False, "normal")
