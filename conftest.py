"""Test setup: temp files stay inside the project (.tmp/pytest), as the project rules require."""

from pathlib import Path


def pytest_configure(config) -> None:  # noqa: ARG001
    # --basetemp=.tmp/pytest needs its parent to exist (a fresh CI checkout has no .tmp).
    (Path(__file__).parent / ".tmp").mkdir(exist_ok=True)
