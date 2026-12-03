from datetime import datetime, timedelta

from orion.safety.audit import AuditLog, mask_numbers, redact_args
from orion.watchdog import Health, Watchdog


def test_mask_numbers_hides_phones_cards_and_otps():
    assert mask_numbers("call 9876543210 now") == "call [number] now"
    assert mask_numbers("card 4111 1111 1111 1111") == "card [number]"
    assert mask_numbers("OTP 482913") == "OTP [number]"
    assert mask_numbers("room 42, year 2026") == "room 42, year 2026"


def test_redact_args_keeps_only_length_of_private_fields():
    out = redact_args({"body": "hello", "to": "x@y.com", "n": 3}, private_args={"body"})
    assert out == {"body": "[5 chars]", "to": "x@y.com", "n": 3}


def test_audit_masks_numbers_in_any_field(tmp_path):
    log = AuditLog(folder=tmp_path)
    log.record("note", detail="user said 9876543210")
    assert log.entries()[0]["detail"] == "user said [number]"


def test_audit_prune_deletes_only_old_files(tmp_path):
    now = datetime(2026, 12, 4, 10, 0)
    log = AuditLog(folder=tmp_path, retention_days=90, clock=lambda: now)
    old = tmp_path / f"audit-{(now - timedelta(days=91)).date()}.jsonl"
    recent = tmp_path / f"audit-{(now - timedelta(days=89)).date()}.jsonl"
    other = tmp_path / "notes.txt"
    for p in (old, recent, other):
        p.write_text("{}\n", encoding="utf-8")
    assert log.prune() == [old]
    assert not old.exists() and recent.exists() and other.exists()


def test_audit_writes_one_file_per_day(tmp_path):
    day = {"t": datetime(2026, 12, 4, 23, 59)}
    log = AuditLog(folder=tmp_path, clock=lambda: day["t"])
    log.record("a")
    day["t"] = datetime(2026, 12, 5, 0, 1)
    log.record("b")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["audit-2026-12-04.jsonl", "audit-2026-12-05.jsonl"]


# -- watchdog --------------------------------------------------------------


class FakeBrain:
    def __init__(self, healthy=True, restart_works=True):
        self.healthy = healthy
        self.restart_works = restart_works
        self.restarts = 0

    def restart(self):
        self.restarts += 1
        if not self.restart_works:
            raise RuntimeError("port in use")
        self.healthy = True


def make(brain):
    events = []
    dog = Watchdog(lambda: brain.healthy, brain.restart, on_event=lambda s, d: events.append(s))
    return dog, events


def test_watchdog_does_nothing_when_healthy():
    brain = FakeBrain()
    dog, events = make(brain)
    assert dog.check_once() == Health.OK
    assert brain.restarts == 0 and events == []


def test_watchdog_restarts_a_dead_brain_and_says_so():
    brain = FakeBrain(healthy=False)
    dog, events = make(brain)
    assert dog.check_once() == Health.RECOVERED
    assert brain.restarts == 1
    assert events == ["down", "recovered"]


def test_watchdog_reports_failed_restart():
    brain = FakeBrain(healthy=False, restart_works=False)
    dog, events = make(brain)
    assert dog.check_once() == Health.FAILED
    assert events == ["down", "failed"]
