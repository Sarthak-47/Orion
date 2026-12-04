from pathlib import Path

from orion.resources import GpuMemory
from orion.selfcheck import Check, Status, check_disks, check_gpu, repair_all, report, spoken_summary


def test_gpu_ok_low_and_missing():
    ok = check_gpu(lambda: GpuMemory(6000, 8192, "Test GPU"))[0]
    assert ok.status == Status.OK and "5.9 of 8.0 GB free" in ok.detail
    low = check_gpu(lambda: GpuMemory(800, 8192, "Test GPU"))[0]
    assert low.status == Status.WARN and "CPU" in low.fix
    none = check_gpu(lambda: None)[0]
    assert none.status == Status.WARN and "No NVIDIA GPU" in none.detail


def test_disk_check_reports_free_space(tmp_path):
    results = check_disks({"Test drive": Path(tmp_path)})
    assert len(results) == 1 and results[0].name == "Test drive" and "GB free" in results[0].detail


def test_summary_and_report():
    good = [Check("A", Status.OK, "fine"), Check("B", Status.OK, "fine")]
    assert spoken_summary(good) == "All 2 checks passed, sir. Everything is working."
    mixed = good + [
        Check("Brain", Status.FAIL, "down", "Restart it.", repair=lambda: None),
        Check("GPU memory", Status.WARN, "low", "Close games."),
    ]
    summary = spoken_summary(mixed)
    assert "1 problem: Brain" in summary and "1 warning: GPU memory" in summary
    text = report(mixed)
    assert "[FAIL] Brain: down" in text and "(ORION can fix this)" in text and "-> Close games." in text


def test_repair_runs_only_failed_checks_and_survives_errors():
    ran = []

    def boom():
        raise RuntimeError("no network")

    results = [
        Check("A", Status.OK, "", repair=lambda: ran.append("A")),
        Check("B", Status.FAIL, "", repair=lambda: ran.append("B")),
        Check("C", Status.WARN, "", repair=boom),
        Check("D", Status.FAIL, ""),
    ]
    said = []
    fixed = repair_all(results, say=said.append)
    assert ran == ["B"] and fixed == ["B"]
    assert any("Could not fix C" in s for s in said)


def test_internet_check_stays_offline_when_the_switch_is_off():
    from orion.selfcheck import check_internet

    result = check_internet(internet_on=False)[0]
    assert result.status == Status.OK and "nothing was checked" in result.detail


def test_gpu_warning_threshold_while_orion_runs():
    low_but_normal = lambda: GpuMemory(1200, 8192, "GPU")  # noqa: E731  (ORION's own models use most of it)
    assert check_gpu(low_but_normal, low_mb=700)[0].status == Status.OK
    assert check_gpu(low_but_normal)[0].status == Status.WARN  # before ORION loads its models
