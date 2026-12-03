"""Run ORION.

python -m orion            hold the talk key (Right Alt), speak, release
python -m orion --text     type instead of speaking; replies are still spoken
python -m orion --mute     type, and read replies on screen only (no audio)
python -m orion --voices   listen to the voices and pick one

In voice mode, Ctrl+Alt+O quits from anywhere (Ctrl+C is left free for copying).
"""

from __future__ import annotations

# Rule: nothing leaves the project folder. Redirect caches before any other import.
from orion.paths import LOGS, setup_local_env

setup_local_env()

import argparse  # noqa: E402
import csv  # noqa: E402
import queue  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402

from orion import __version__  # noqa: E402
from orion.brain.ollama import BrainError, OllamaBrain  # noqa: E402
from orion.brain.ollama_server import OllamaServer  # noqa: E402
from orion.config import Config, load_config  # noqa: E402
from orion.conversation import Conversation, Timing  # noqa: E402


def _log_latency(mode: str, stt: float | None, timing: Timing) -> None:
    path = LOGS / "latency.csv"
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "mode", "stt_s", "first_text_s", "first_audio_s", "total_s"])
        fmt = lambda v: "" if v is None else f"{v:.3f}"  # noqa: E731
        w.writerow(
            [
                datetime.now().isoformat(timespec="seconds"),
                mode,
                fmt(stt),
                fmt(timing.first_text),
                fmt(timing.first_audio),
                fmt(timing.total),
            ]
        )


def _report_when_spoken(speaker, mode: str, stt: float | None, timing: Timing) -> None:
    def run() -> None:
        speaker.wait()
        if timing.first_audio is not None:
            print(f"  (first audio after {timing.first_audio:.2f}s)")
        _log_latency(mode, stt, timing)

    threading.Thread(target=run, daemon=True).start()


def start_brain(cfg: Config) -> tuple[OllamaServer, OllamaBrain]:
    print(f"Starting the brain ({cfg.brain.model}) ...")
    server = OllamaServer(cfg.brain)
    server.start()
    if not server.has_model():
        print(f"  {cfg.brain.model} is not downloaded yet; downloading into ./models/ollama")
        server.pull_model()
    brain = OllamaBrain(cfg.brain)
    brain.warm_up()
    return server, brain


def text_loop(conv: Conversation, speaker) -> None:
    print("\nType to talk to ORION. Empty line or Ctrl+C to quit.\n")
    while True:
        try:
            line = input("You: ").strip()
        except EOFError:
            break
        if not line:
            break
        print(f"{conv.name}: ", end="", flush=True)
        _, timing = conv.ask(line)
        print()
        if speaker is not None:
            # Let ORION finish speaking before the next question (Ctrl+C interrupts).
            speaker.wait()
            if timing.first_audio is not None:
                print(f"  (first audio after {timing.first_audio:.2f}s)")
        _log_latency("text" if speaker is not None else "mute", None, timing)


_KEY_LABELS = {"alt_r": "Right Alt", "alt_gr": "Right Alt", "ctrl_r": "Right Ctrl", "caps_lock": "Caps Lock"}

# Keys that are the same physical key but which Windows may report under either name.
_KEY_ALIASES = {"alt_r": ("alt_r", "alt_gr"), "alt_gr": ("alt_r", "alt_gr")}


def _parse_keys(name: str) -> set:
    """The pynput key(s) for a talk-key name from the config."""
    from pynput import keyboard

    keys = set()
    for alias in _KEY_ALIASES.get(name, (name,)):
        if hasattr(keyboard.Key, alias):
            keys.add(getattr(keyboard.Key, alias))
        else:
            keys.add(keyboard.KeyCode.from_char(alias))
    return keys


def voice_loop(conv: Conversation, speaker, cfg: Config) -> None:
    from pynput import keyboard

    from orion.audio.stt import Recorder, Transcriber

    print("Loading speech recognition ...")
    transcriber = Transcriber(cfg.stt)
    recorder = Recorder()
    talk_keys = _parse_keys(cfg.input.talk_key)
    events: queue.Queue[tuple[str, float]] = queue.Queue()
    held = threading.Event()
    interrupt = threading.Event()
    quit_now = threading.Event()
    pressed: set = set()
    ctrl_keys = {keyboard.Key.ctrl_l, keyboard.Key.ctrl}
    alt_keys = {keyboard.Key.alt_l, keyboard.Key.alt}  # left Alt only, so the talk key can't trigger it

    def on_press(key) -> None:
        pressed.add(key)
        # Kill switch: Ctrl+Alt+O quits from anywhere (Ctrl+C stays free for copying).
        if getattr(key, "vk", None) == 0x4F and pressed & ctrl_keys and pressed & alt_keys:
            interrupt.set()
            speaker.stop()
            quit_now.set()
            return
        if key in talk_keys and not held.is_set():
            held.set()
            interrupt.set()
            speaker.stop()  # you started talking: ORION stops and never hears itself
            events.put(("start", time.perf_counter()))
        elif key == keyboard.Key.esc and speaker.speaking:
            interrupt.set()
            speaker.stop()

    def on_release(key) -> None:
        pressed.discard(key)
        if key in talk_keys and held.is_set():
            held.clear()
            events.put(("stop", time.perf_counter()))

    listener = keyboard.Listener(on_press=on_press, on_release=on_release)
    listener.start()
    key_label = _KEY_LABELS.get(cfg.input.talk_key, cfg.input.talk_key)
    print(
        f"\nReady ({transcriber.device} speech recognition). Hold {key_label} and speak; "
        "release to send. Esc stops a reply. Ctrl+Alt+O quits.\n"
    )
    try:
        while not quit_now.is_set():
            try:
                # A timeout keeps Ctrl+C working on Windows (a bare get() blocks it).
                kind, at = events.get(timeout=0.5)
            except queue.Empty:
                continue
            if kind == "start":
                recorder.start()
                print("  [listening ...]", end="\r", flush=True)
                continue
            audio = recorder.stop()
            interrupt.clear()
            t0 = time.perf_counter()
            heard = transcriber.transcribe(audio)
            stt_s = time.perf_counter() - t0
            if not heard.text:
                print("  [didn't catch that]       ")
                continue
            print(f"You ({heard.language}): {heard.text}")
            print(f"{conv.name}: ", end="", flush=True)
            _, timing = conv.ask(
                heard.text, turn_ended_at=at, cancelled=lambda: interrupt.is_set() or quit_now.is_set()
            )
            print()
            _report_when_spoken(speaker, "voice", stt_s, timing)
    finally:
        listener.stop()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Hindi text in the Windows console
    parser = argparse.ArgumentParser(prog="orion", description="ORION personal voice assistant")
    parser.add_argument("--text", action="store_true", help="type instead of speaking")
    parser.add_argument("--mute", action="store_true", help="type, and show replies without audio")
    parser.add_argument("--voices", action="store_true", help="listen to the voices and pick one")
    args = parser.parse_args(argv)

    cfg = load_config()
    print(f"ORION {__version__}")
    if args.voices:
        from orion.voices import audition

        try:
            audition(cfg)
        except (KeyboardInterrupt, EOFError):
            print("\nNo change.")
        return 0
    server: OllamaServer | None = None
    speaker = None
    try:
        server, brain = start_brain(cfg)
        if not args.mute:
            from orion.audio.tts import Speaker

            print("Loading voice ...")
            speaker = Speaker(cfg.tts)
            speaker.warm_up()
        conv = Conversation(
            brain=brain,
            voice=speaker,
            name=cfg.assistant.name,
            user_title=cfg.assistant.user_title,
            history_turns=cfg.brain.history_turns,
            on_text=lambda chunk: print(chunk, end="", flush=True),
        )
        if args.text or args.mute:
            text_loop(conv, speaker)
        else:
            voice_loop(conv, speaker, cfg)
    except KeyboardInterrupt:
        pass
    except (BrainError, RuntimeError, TimeoutError, FileNotFoundError) as exc:
        print(f"\nProblem: {exc}")
        return 1
    finally:
        if speaker is not None:
            speaker.close()
        if server is not None:
            server.stop()
        print("\nORION stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
