"""Self-check and repair: is everything ORION needs working, and if not, what to do about it.

    python -m orion --check      check, then offer to fix what can be fixed
    Ctrl+Alt+F11 (while running) check and say the result

Each check returns OK, WARN (works, but something to know) or FAIL (a feature won't work), with a
plain-language fix. Where ORION can fix it itself (start its brain, download a missing model file),
the check carries a `repair` function.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from orion.config import Config
from orion.paths import MODELS, ROOT


class Status(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass
class Check:
    name: str
    status: Status
    detail: str
    fix: str = ""
    repair: Callable[[], None] | None = field(default=None, repr=False)


LOW_DISK_GB = 5.0
LOW_VRAM_MB = 1500  # ORION not running: it needs about this much free to load its speech model
_RUNNING_LOW_VRAM_MB = 700  # ORION running: same point where it moves speech to the CPU (orion.resources)


def _files_ok(folder: Path, specs) -> list[str]:
    """Names of model files that are missing or the wrong size (checksums are checked when loading)."""
    return [s.name for s in specs if not (folder / s.name).is_file() or (folder / s.name).stat().st_size != s.size]


# -- the checks ---------------------------------------------------------------------


def check_brain(cfg: Config, orion_running: bool = False) -> list[Check]:
    """While ORION runs, its brain must be up. On its own (--check), start the brain briefly to test it."""
    from orion.brain.ollama_server import OllamaServer, find_ollama, is_running

    try:
        find_ollama(cfg.brain.ollama_exe)
    except FileNotFoundError:
        return [Check("Brain (Ollama)", Status.FAIL, "Ollama is not installed.", "Install Ollama from ollama.com.")]
    server = OllamaServer(cfg.brain)
    started_here = False
    if not is_running(cfg.brain):
        if orion_running:
            return [
                Check(
                    "Brain (Ollama)",
                    Status.FAIL,
                    f"ORION's brain is not running on port {cfg.brain.port}.",
                    "Restart the brain.",
                    repair=server.start,
                )
            ]
        try:
            server.start()
            started_here = True
        except Exception as exc:
            return [
                Check("Brain (Ollama)", Status.FAIL, f"ORION's brain would not start: {exc}", "See logs/ollama.log.")
            ]
    try:
        detail = "Starts correctly." if started_here else f"Running on port {cfg.brain.port}."
        out = [Check("Brain (Ollama)", Status.OK, detail)]
        try:
            has = server.has_model()
        except Exception as exc:
            return out + [Check("Brain model", Status.FAIL, f"Could not list models: {exc}", "Restart ORION.")]
        if has:
            out.append(Check("Brain model", Status.OK, f"{cfg.brain.model} is downloaded."))
        else:
            out.append(
                Check(
                    "Brain model",
                    Status.FAIL,
                    f"{cfg.brain.model} is not downloaded.",
                    "Download it (about 5 GB) into models/ollama.",
                    repair=_pull_with(cfg),
                )
            )
        return out
    finally:
        if started_here:
            server.stop()


def _pull_with(cfg: Config) -> Callable[[], None]:
    """Repair: start the brain if needed, download the model, and stop again if it was started here."""

    def pull() -> None:
        from orion.brain.ollama_server import OllamaServer, is_running

        server = OllamaServer(cfg.brain)
        was_running = is_running(cfg.brain)
        server.start()
        try:
            server.pull_model()
        finally:
            if not was_running:
                server.stop()

    return pull


def check_models(cfg: Config) -> list[Check]:
    from orion.audio.models import KOKORO_DIR, KOKORO_FILES, WHISPER_DIR, ensure_kokoro
    from orion.meaning import EMBED_DIR, EMBED_FILES, Embedder

    out = []
    missing = _files_ok(KOKORO_DIR, KOKORO_FILES)
    out.append(
        Check("Voice model (Kokoro)", Status.OK, "Present.")
        if not missing
        else Check(
            "Voice model (Kokoro)",
            Status.FAIL,
            f"Missing or damaged: {', '.join(missing)}.",
            "Download it again (about 350 MB).",
            repair=ensure_kokoro,
        )
    )
    whisper = WHISPER_DIR / cfg.stt.model / "model.bin"
    out.append(
        Check("Speech model (Whisper)", Status.OK, f"{cfg.stt.model} is present.")
        if whisper.is_file()
        else Check(
            "Speech model (Whisper)",
            Status.WARN,
            f"{cfg.stt.model} is not in models/whisper yet.",
            "It downloads on the next voice start (about 1.6 GB).",
        )
    )
    # The smaller CPU model used when GPU memory is low, during games, or on battery.
    cpu_ready = (WHISPER_DIR / cfg.stt.cpu_model / "model.bin").is_file() or any(
        WHISPER_DIR.glob(f"models--*--faster-whisper-{cfg.stt.cpu_model}/snapshots/*/model.bin")
    )
    out.append(
        Check("Backup speech model (CPU)", Status.OK, f"{cfg.stt.cpu_model} is ready for low-memory moments.")
        if cpu_ready
        else Check(
            "Backup speech model (CPU)",
            Status.WARN,
            f"{cfg.stt.cpu_model} isn't downloaded: the first move to the CPU would wait for a download.",
            "Download it now (about 470 MB).",
            repair=lambda: _download_cpu_whisper(cfg),
        )
    )
    out.append(_check_voice_id(cfg))
    missing = _files_ok(EMBED_DIR, EMBED_FILES)
    out.append(
        Check("Meaning model (fast path)", Status.OK, "Present.")
        if not missing
        else Check(
            "Meaning model (fast path)",
            Status.WARN,
            f"Missing: {', '.join(missing)}. Instant commands are off until it is downloaded.",
            "Download it (about 135 MB).",
            repair=Embedder,  # loading it downloads and verifies the files
        )
    )
    return out


def _check_voice_id(cfg: Config) -> Check:
    from orion.audio.voiceid import VOICEID_DIR, VOICEPRINT

    name = "Voice ID"
    if not cfg.voice.enabled:
        return Check(name, Status.WARN, "Switched off: every voice can make ORION act.", "Set [voice] enabled = true.")
    if not (VOICEID_DIR / "embedding_model.ckpt").exists():
        return Check(name, Status.WARN, "The voice model isn't downloaded yet.", "Run: python -m orion --enroll")
    if not VOICEPRINT.exists():
        return Check(
            name,
            Status.WARN,
            "Not set up: every voice is treated as yours, so anyone can make ORION act.",
            "Teach ORION your voice (30 seconds): python -m orion --enroll",
        )
    return Check(name, Status.OK, "Your voice is enrolled: only you can make ORION act or go online.")


def _download_cpu_whisper(cfg: Config) -> None:
    from faster_whisper import WhisperModel

    from orion.audio.models import WHISPER_DIR

    WhisperModel(cfg.stt.cpu_model, device="cpu", compute_type=cfg.stt.cpu_compute_type, download_root=str(WHISPER_DIR))


def check_audio() -> list[Check]:
    try:
        import sounddevice as sd
    except Exception as exc:  # PortAudio missing
        return [Check("Audio", Status.FAIL, f"Audio system unavailable: {exc}", "Reinstall the venv packages.")]
    out = []
    try:
        mic = sd.query_devices(kind="input")
        with sd.InputStream(samplerate=16_000, channels=1, dtype="float32") as stream:
            stream.read(1600)  # 0.1 s: proves the mic can actually be opened
        out.append(Check("Microphone", Status.OK, f"{mic['name'].rstrip(' .')}."))
    except Exception as exc:
        out.append(
            Check(
                "Microphone",
                Status.FAIL,
                f"No usable microphone ({type(exc).__name__}).",
                "Plug one in, or allow microphone access in Windows Settings > Privacy > Microphone.",
            )
        )
    try:
        speaker = sd.query_devices(kind="output")
        out.append(Check("Speakers", Status.OK, f"{speaker['name'].rstrip(' .')}."))
    except Exception:
        out.append(Check("Speakers", Status.FAIL, "No audio output device.", "Plug in speakers or headphones."))
    return out


def check_gpu(gpu_memory=None, low_mb: int = LOW_VRAM_MB) -> list[Check]:
    """While ORION runs, its own brain and speech models use ~6.5 GB, so only warn at the point where
    ORION would itself move speech recognition to the CPU (low_mb from orion.resources)."""
    from orion.resources import gpu_memory as query

    gpu = (gpu_memory or query)()
    if gpu is None:
        return [
            Check(
                "GPU",
                Status.WARN,
                "No NVIDIA GPU found.",
                "ORION still works, with speech recognition on the CPU (slower).",
            )
        ]
    status = Status.OK if gpu.free_mb >= low_mb else Status.WARN
    fix = "" if status == Status.OK else "Close games or GPU-heavy apps; ORION moves speech recognition to the CPU."
    return [
        Check("GPU memory", status, f"{gpu.name}: {gpu.free_mb / 1024:.1f} of {gpu.total_mb / 1024:.1f} GB free.", fix)
    ]


def check_disks(paths: dict[str, Path] | None = None) -> list[Check]:
    # The project drive (models, logs) and C: (Windows' page file grows there when memory runs short).
    paths = paths or {"Project drive": ROOT, "C: drive": Path("C:/")}
    out = []
    seen = set()
    for label, path in paths.items():
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        key = path.anchor.lower()
        if key in seen:
            continue
        seen.add(key)
        free_gb = usage.free / 1024**3
        if free_gb >= LOW_DISK_GB:
            out.append(Check(label, Status.OK, f"{free_gb:.0f} GB free."))
        else:
            out.append(
                Check(
                    label, Status.WARN, f"Only {free_gb:.1f} GB free.", "Free some space; low disk can stall Windows."
                )
            )
    return out


def check_internet(internet_on: bool) -> list[Check]:
    """Respects the internet switch: while it is off, the self-check doesn't go online either."""
    if not internet_on:
        return [Check("Internet", Status.OK, "Switched off: ORION asks before going online (nothing was checked).")]
    import httpx

    from orion.tools.weather import GEOCODE_URL

    try:
        httpx.get(GEOCODE_URL, params={"name": "Delhi", "count": 1}, timeout=5).raise_for_status()
        return [Check("Internet", Status.OK, "Switched on, and the weather service is reachable.")]
    except httpx.HTTPError:
        return [
            Check(
                "Internet",
                Status.WARN,
                "The weather service can't be reached.",
                "Check the internet connection; everything else works offline.",
            )
        ]


def check_google(cfg: Config) -> list[Check]:
    if cfg.tools.mail != "gmail":
        return []
    from orion.mail.google import CLIENT_FILE, GoogleAuth

    status = GoogleAuth().status()
    if not CLIENT_FILE.exists():
        return [Check("Gmail and Calendar", Status.FAIL, status, "See 'Connect your Gmail' in the README.")]
    if status.startswith("Google: connected,"):
        return [Check("Gmail and Calendar", Status.OK, status)]
    return [
        Check(
            "Gmail and Calendar",
            Status.WARN,
            status,
            "Sign in again: tray menu > Connect Google, or python -m orion --connect-google",
        )
    ]


def run_checks(
    cfg: Config, orion_running: bool = False, skip_audio: bool = False, internet_on: bool | None = None
) -> list[Check]:
    internet_on = cfg.tools.internet if internet_on is None else internet_on
    results: list[Check] = []
    for group in (
        lambda: check_brain(cfg, orion_running),
        lambda: check_models(cfg),
        (lambda: []) if skip_audio else check_audio,
        lambda: check_gpu(low_mb=_RUNNING_LOW_VRAM_MB if orion_running else LOW_VRAM_MB),
        check_disks,
        lambda: check_internet(internet_on),
        lambda: check_google(cfg),
    ):
        try:
            results += group()
        except Exception as exc:  # a broken check must not hide the others
            results.append(Check("Self-check", Status.WARN, f"A check failed to run: {exc}"))
    return results


# -- reporting -----------------------------------------------------------------------

_MARK = {Status.OK: "OK  ", Status.WARN: "WARN", Status.FAIL: "FAIL"}


def report(results: list[Check]) -> str:
    lines = []
    for r in results:
        lines.append(f"  [{_MARK[r.status]}] {r.name}: {r.detail}")
        if r.fix and r.status != Status.OK:
            lines.append(f"         -> {r.fix}{'  (ORION can fix this)' if r.repair else ''}")
    return "\n".join(lines)


def spoken_summary(results: list[Check]) -> str:
    fails = [r for r in results if r.status == Status.FAIL]
    warns = [r for r in results if r.status == Status.WARN]
    if not fails and not warns:
        return f"All {len(results)} checks passed, sir. Everything is working."
    parts = []
    if fails:
        parts.append(f"{len(fails)} problem{'s' if len(fails) > 1 else ''}: " + ", ".join(r.name for r in fails))
    if warns:
        parts.append(f"{len(warns)} warning{'s' if len(warns) > 1 else ''}: " + ", ".join(r.name for r in warns))
    return "Self-check done. " + "; ".join(parts) + ". Details are in the terminal."


def repair_all(results: list[Check], say: Callable[[str], None] = print) -> list[str]:
    """Run every available repair. Returns what was fixed."""
    fixed = []
    for r in results:
        if r.status == Status.OK or r.repair is None:
            continue
        say(f"  Fixing: {r.name} ...")
        try:
            r.repair()
            fixed.append(r.name)
        except Exception as exc:
            say(f"  Could not fix {r.name}: {exc}")
    return fixed


def main(cfg: Config) -> int:
    print("ORION self-check\n")
    results = run_checks(cfg)
    print(report(results))
    print("\n" + spoken_summary(results))
    if any(r.repair for r in results if r.status != Status.OK):
        try:
            answer = input("\nFix what ORION can fix now? [y/N] ").strip().lower()
        except EOFError:
            answer = ""
        if answer in ("y", "yes"):
            fixed = repair_all(results)
            print(f"\nFixed: {', '.join(fixed) or 'nothing'}. Run --check again to confirm.")
    return 1 if any(r.status == Status.FAIL for r in results) else 0


__all__ = ["Check", "Status", "run_checks", "report", "spoken_summary", "repair_all", "main", "MODELS"]
