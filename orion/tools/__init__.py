"""ORION's tools, registered with their risk tier: Tier 0 (read-only) and Tier 1 volume control."""

from __future__ import annotations

from pathlib import Path

from orion.config import ToolsConfig
from orion.paths import CONFIG, DATA, LOGS, MODELS, ROOT
from orion.safety import Tier, ToolRegistry
from orion.tools.calc import calculate
from orion.tools.files import FileReader, default_folders
from orion.tools.pc import pc_status, running_apps
from orion.tools.screen import read_screen
from orion.tools.volume import mute, set_volume, unmute, volume_down, volume_status, volume_up
from orion.tools.weather import WeatherService


def build_registry(
    cfg: ToolsConfig,
    registry: ToolRegistry | None = None,
    protected: list[Path] | None = None,
) -> ToolRegistry:
    """All tools. `protected`: folders never read (default: ORION's own project, data, logs, models, config)."""
    registry = registry or ToolRegistry()
    registry.tool(Tier.READ, activity="checking your PC")(pc_status)
    registry.tool(Tier.READ, activity="looking at open apps")(running_apps)
    registry.tool(Tier.READ, activity="reading your screen", untrusted_output=True)(read_screen)
    # Volume: local and reversible (Tier 1), so it runs right away and is logged.
    registry.tool(Tier.READ, activity="checking the volume")(volume_status)
    for fn in (volume_up, volume_down, mute, unmute):
        registry.tool(Tier.LOCAL, activity="adjusting the volume")(fn)
    registry.tool(
        Tier.LOCAL,
        activity="adjusting the volume",
        param_docs={"percent": "Volume from 0 to 100."},
    )(set_volume)
    registry.tool(
        Tier.READ,
        activity="calculating",
        param_docs={"expression": "A maths expression using numbers, + - * / ^ % and sqrt(), e.g. '0.18*2450'."},
    )(calculate)

    # Weather goes online: while the internet switch is off, the gatekeeper refuses it and ORION asks you.
    registry.tool(
        Tier.READ,
        name="weather",
        description=(
            "Current weather and today's and tomorrow's forecast for a city. Use it for every weather question; "
            "never guess the weather. If the user named no city, don't call it: just ask which city."
        ),
        activity="checking the weather",
        needs_internet=True,
        param_docs={"city": "City name, e.g. 'Pune' or 'Delhi'."},
    )(WeatherService().weather)

    folders = [Path(f).expanduser() for f in cfg.read_folders] or default_folders()
    reader = FileReader(folders, protected=[ROOT, DATA, LOGS, MODELS, CONFIG] if protected is None else protected)
    path_doc = {"path": "Like 'Documents/notes.txt' or 'Downloads'. Only Documents, Downloads and Desktop."}
    registry.tool(
        Tier.READ,
        name="read_file",
        description=reader.read_file.__doc__ or "",
        guard=reader.guard,
        activity="reading a file",
        untrusted_output=True,
        param_docs=path_doc,
    )(reader.read_file)
    registry.tool(
        Tier.READ,
        name="list_folder",
        description=reader.list_folder.__doc__ or "",
        guard=reader.guard,
        activity="looking in a folder",
        untrusted_output=True,
        param_docs=path_doc,
    )(reader.list_folder)
    return registry
