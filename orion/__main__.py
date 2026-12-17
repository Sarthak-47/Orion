"""Run ORION.

python -m orion            hold the talk key (Right Alt), speak, release
python -m orion --text     type instead of speaking; replies are still spoken
python -m orion --mute     type, and read replies on screen only (no audio)
python -m orion --voices   listen to the voices and pick one
python -m orion --no-orb   voice mode without the orb window
python -m orion --check    self-check: is everything working? (offers to fix it)
python -m orion --enroll   teach ORION your voice (only your voice can then make it act)

In voice mode (from anywhere, Ctrl+C is left free for copying):
    Esc           stop the current reply
    Ctrl+Alt+J    type to ORION instead of speaking (with the orb)
    Ctrl+Alt+W    "what's on my screen?"
    Ctrl+Alt+F11  self-check (also: python -m orion --check)
    Ctrl+Alt+F12  "What ORION sees": what the brain got for the last question (with the orb)
    Ctrl+Alt+B    show or hide the orb (ORION keeps listening)
    Ctrl+Alt+P    drag a box on screen, then ask about it
    Ctrl+Alt+Z    Quiet mode on/off (ORION stops talking and ignores the talk key)
    Ctrl+Alt+K    kill switch: stop everything and quit
(Shortcuts can be changed in config/orion.toml.)
"""

from __future__ import annotations

# Rule: nothing leaves the project folder. Redirect caches before any other import.
from orion.paths import LOGS, setup_local_env

setup_local_env()

import argparse  # noqa: E402
import csv  # noqa: E402
import os  # noqa: E402
import queue  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402

from orion import __version__  # noqa: E402
from orion.app import OrionApp  # noqa: E402
from orion.brain.ollama import BrainError  # noqa: E402
from orion.brain.persona import NAME  # noqa: E402
from orion.config import Config, load_config  # noqa: E402
from orion.conversation import Timing  # noqa: E402
from orion.hotkeys import GlobalHotkeys, parse_hotkey  # noqa: E402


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


def text_loop(app: OrionApp) -> None:
    print("\nType to talk to ORION. Empty line or Ctrl+C to quit.\n")
    speaker = app.speaker
    while True:
        try:
            line = input("You: ").strip()
        except EOFError:
            break
        if not line:
            break
        print(f"{NAME}: ", end="", flush=True)
        result = app.ask(line)
        print()
        if result is None:
            continue
        _, timing = result
        if speaker is not None:
            # Let ORION finish speaking before the next question (Ctrl+C interrupts).
            speaker.wait()
            if timing.first_audio is not None:
                print(f"  (first audio after {timing.first_audio:.2f}s)")
        _log_latency("text" if speaker is not None else "mute", None, timing)


SCREEN_QUESTION = "What's on my screen? Tell me briefly."

_checking = threading.Lock()


def _self_check_in_background(app: OrionApp, cfg: Config, show) -> None:
    """Ctrl+Alt+F11: run the self-check without blocking ORION, then report it."""

    def run() -> None:
        if not _checking.acquire(blocking=False):
            return  # one check at a time
        try:
            from orion.selfcheck import report, run_checks, spoken_summary

            show.note("running a self-check", 30.0)
            results = run_checks(cfg, orion_running=True, internet_on=app.internet)
            print(f"\n  [Self-check]\n{report(results)}")
            show.note("self-check done", 3.0)
            app.say(spoken_summary(results))
        finally:
            _checking.release()

    threading.Thread(target=run, daemon=True, name="self-check").start()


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


class _NoPresence:
    """Stand-in when there is no orb."""

    def set(self, mode) -> None:  # noqa: ARG002
        pass

    def flash_error(self) -> None:
        pass

    def note(self, text: str, seconds: float = 2.5) -> None:
        pass


def voice_loop(
    app: OrionApp,
    cfg: Config,
    quit_now: threading.Event,
    recorder=None,
    presence=None,
    ui=None,
    events: queue.Queue | None = None,
) -> None:
    from pynput import keyboard

    from orion.audio.stt import Recorder, Transcriber
    from orion.ui.presence import Look

    show = presence or _NoPresence()
    speaker = app.speaker
    # While a tool runs, the orb's pill says what ORION is doing ("checking the weather").
    from orion.ui.capsule_model import CapsuleModel

    capsule: CapsuleModel = ui.capsule_model if ui is not None else CapsuleModel()

    def activity(what: str) -> None:
        show.note(what, 4.0)  # the orb's pill
        capsule.set_activity(what)  # the capsule at the top of the screen

    app.tools.on_activity = activity
    app.on_note = activity  # internet on/off, "may I go online?", reminders
    if presence is not None and hasattr(presence, "mood"):
        app.on_mood = lambda mood: setattr(presence, "mood", mood)  # the orb's ambient colour
    printing = app.conv.on_text
    app.conv.on_text = lambda chunk: (printing(chunk), capsule.add_reply(chunk))
    show.set(Look.THINKING)
    print("Loading speech recognition ...")
    transcriber = Transcriber(cfg.stt)
    app.speech_device = f"GPU ({cfg.stt.model})" if transcriber.device != "cpu" else f"CPU ({cfg.stt.cpu_model})"
    recorder = recorder or Recorder()

    # Low GPU memory, a game, or battery: speech recognition moves to the CPU (and back when it can).
    from orion.resources import ResourceMonitor

    def on_power(plan) -> None:
        if presence is not None:
            presence.low_power = plan.slow_animation
        if plan.small_brain != app.on_small_brain:
            name = cfg.brain.small_model if plan.small_brain else cfg.brain.model

            def swap() -> None:
                if app.use_small_brain(plan.small_brain, "GPU memory is low" if plan.small_brain else "room again"):
                    why = "GPU memory is low" if plan.small_brain else "there's room again"
                    print(f"\n  [Brain switched to {name}: {why}]")
                    show.note(f"brain: {name} ({why})", 4.0)

            threading.Thread(target=swap, daemon=True, name="brain-swap").start()
        if transcriber.use_cpu(plan.speech_on_cpu):
            app.speech_device = (
                f"CPU ({cfg.stt.cpu_model}): {plan.reason}" if plan.speech_on_cpu else f"GPU ({cfg.stt.model})"
            )
            where = "CPU" if plan.speech_on_cpu else "GPU"
            print(f"\n  [Speech recognition moved to the {where}: {plan.reason}]")
            show.note(f"speech on {where.lower()}: {plan.reason}", 4.0)

    monitor = ResourceMonitor(
        on_power,
        battery_saver=cfg.power.battery_saver,
        brain_vram=app.brain.loaded_vram_mb,
        small_ok=app.small_brain_ready(),
    )
    monitor.check_once()
    monitor.start()

    # Voice ID loads in the background (a few seconds); until then every voice counts as yours.
    voice_id: dict = {}

    def load_voice_id() -> None:
        from orion.audio.voiceid import VoiceId, load_voiceprint

        if load_voiceprint() is None:
            print("\n  [Voice ID is not set up: every voice is treated as yours. Run: python -m orion --enroll]")
            return
        try:
            voice_id["model"] = VoiceId(threshold=cfg.voice.threshold)
        except Exception as exc:
            print(f"\n  [Voice ID unavailable ({exc}); every voice is treated as yours]")

    if cfg.voice.enabled:
        threading.Thread(target=load_voice_id, daemon=True, name="voice-id").start()
    talk_keys = _parse_keys(cfg.input.talk_key)
    kill_key = parse_hotkey(cfg.input.kill_hotkey)
    quiet_key = parse_hotkey(cfg.input.quiet_hotkey)
    events = events if events is not None else queue.Queue()
    held = threading.Event()
    interrupt = threading.Event()

    def on_kill() -> None:
        interrupt.set()
        app.kill()
        print("\n  [Kill switch: stopping everything]")
        quit_now.set()
        if ui is not None:
            ui.quit()

    def on_quiet() -> None:
        interrupt.set()
        on = app.toggle_quiet()
        print(f"\n  [Quiet mode {'ON: ORION is silent and not listening' if on else 'OFF: listening again'}]")

    # Real Windows hotkeys: the keys go only to ORION, never typed into your app.
    hotkeys = {kill_key: on_kill, quiet_key: on_quiet}
    if ui is not None:
        type_key = parse_hotkey(cfg.input.type_hotkey)
        hotkeys[type_key] = ui.open_type_box
        hotkeys[parse_hotkey(cfg.input.debug_hotkey)] = ui.toggle_debug
        hotkeys[parse_hotkey(cfg.input.toggle_hotkey)] = ui.toggle_orb
        hotkeys[parse_hotkey(cfg.input.area_hotkey)] = ui.open_area_picker
    screen_key = parse_hotkey(cfg.input.screen_hotkey)
    hotkeys[screen_key] = lambda: events.put(("typed", SCREEN_QUESTION))
    hotkeys[parse_hotkey(cfg.input.briefing_hotkey)] = lambda: events.put(("typed", "brief me"))
    hotkeys[parse_hotkey(cfg.input.desk_hotkey)] = app.open_desk
    hotkeys[parse_hotkey(cfg.input.list_hotkey)] = app.show_list
    hotkeys[parse_hotkey(cfg.input.memory_hotkey)] = lambda: threading.Thread(
        target=app.open_memory_viewer, daemon=True
    ).start()
    hotkeys[parse_hotkey(cfg.input.selfcheck_hotkey)] = lambda: _self_check_in_background(app, cfg, show)
    hands_free = _hands_free(app, cfg, transcriber, voice_id, events, interrupt, show)
    hotkeys[parse_hotkey(cfg.input.hands_free_hotkey)] = lambda: _toggle_hands_free(app, show)
    if ui is not None and hasattr(ui, "toggle_pen"):
        hotkeys[parse_hotkey(cfg.input.pen_hotkey)] = ui.toggle_pen
    shortcuts = GlobalHotkeys(hotkeys)
    for taken in shortcuts.start():
        print(f"  Warning: {taken.label} is already used by another program; change it in config/orion.toml.")

    def on_press(key) -> None:
        if key in talk_keys and not held.is_set():
            if app.quiet:
                return
            app.user_active()  # ORION doesn't speak up on its own while you talk
            held.set()
            interrupt.set()
            speaker.stop()  # you started talking: ORION stops and never hears itself
            hands_free.pause(True)
            if ui is not None and hasattr(ui, "start_circle"):
                ui.start_circle()  # you may circle something while you talk
            events.put(("start", time.perf_counter()))
        elif key == keyboard.Key.esc and speaker.speaking:
            interrupt.set()
            speaker.stop()
        elif key == keyboard.Key.esc and ui is not None and hasattr(ui, "clear_cards"):
            ui.clear_cards()  # Esc while ORION is quiet: put the cards away

    def on_release(key) -> None:
        if key in talk_keys and held.is_set():
            held.clear()
            hands_free.pause(False)
            if ui is not None and hasattr(ui, "finish_circle") and ui.finish_circle():
                app.expect_circle()  # the question waits for the circled text
            events.put(("stop", time.perf_counter()))

    def reply(text: str, at: float, speak: bool = True, verified: bool = True) -> None:
        show.set(Look.THINKING)
        print(f"{NAME}: ", end="", flush=True)
        result = app.ask(
            text,
            turn_ended_at=at,
            cancelled=lambda: interrupt.is_set() or quit_now.is_set(),
            speak=speak,
            verified=verified,
        )
        print()
        show.set(Look.IDLE)
        if result is None:
            show.flash_error()
        elif speak:
            _report_when_spoken(speaker, "voice", stt_s, result[1])

    listener = keyboard.Listener(on_press=on_press, on_release=on_release)
    listener.start()
    app.start_background()
    show.set(Look.IDLE)
    show.note("orion online", 3.0)
    key_label = _KEY_LABELS.get(cfg.input.talk_key, cfg.input.talk_key)
    typing = f" {parse_hotkey(cfg.input.type_hotkey).label}: type instead." if ui is not None else ""
    print(
        f"\nReady ({transcriber.device} speech recognition). Hold {key_label} and speak; release to send.{typing}\n"
        f"Esc stops a reply. {screen_key.label}: what's on my screen? {quiet_key.label}: Quiet mode. "
        f"{kill_key.label}: stop and quit.\n"
    )
    stt_s: float | None = None
    try:
        while not quit_now.is_set():
            try:
                # A timeout keeps the loop responsive to the kill switch and Ctrl+C.
                kind, value = events.get(timeout=0.5)
            except queue.Empty:
                continue
            if kind == "spoken":
                # Hands-free: a request in your (verified) voice that said "Orion".
                interrupt.set()
                speaker.stop()
                interrupt.clear()
                stt_s = None
                print(f"You (hands-free): {value}")
                capsule.new_turn(value)
                reply(value, time.perf_counter(), speak=not app.quiet)
                continue
            if kind == "typed":
                # Typed questions work in Quiet mode too; the reply is then shown, not spoken.
                interrupt.set()
                speaker.stop()
                interrupt.clear()
                stt_s = None
                print(f"You (typed): {value}")
                capsule.new_turn(value)
                reply(value, time.perf_counter(), speak=not app.quiet)
                continue
            if kind == "start":
                recorder.start()
                capsule.new_turn("")
                show.set(Look.LISTENING)
                print("  [listening ...]", end="\r", flush=True)
                continue
            audio = recorder.stop()
            show.set(Look.THINKING)
            interrupt.clear()
            # Whose voice is it? Checked on the CPU while Whisper transcribes, so it adds no delay.
            voice_check: dict = {}
            checker = None
            if voice_id.get("model") is not None:
                checker = threading.Thread(
                    target=lambda out=voice_check, clip=audio: out.update(v=voice_id["model"].verify(clip)),
                    daemon=True,
                )
                checker.start()
            t0 = time.perf_counter()
            heard = transcriber.transcribe(audio)
            stt_s = time.perf_counter() - t0
            if checker is not None:
                checker.join(timeout=3)
            if not heard.text:
                show.set(Look.IDLE)
                show.note("didn't catch that")
                print("  [didn't catch that]       ")
                continue
            verdict = voice_check.get("v")
            verified = True if verdict is None else verdict.verified
            note = "" if verified else ", not your voice: can chat, can't act"
            print(f"You ({heard.language}{note}): {heard.text}")
            capsule.new_turn(heard.text)
            if not verified:
                show.note("voice not recognised", 3.0)
            reply(heard.text, value, verified=verified)
    finally:
        hands_free.stop()
        monitor.stop()
        listener.stop()
        shortcuts.stop()


def _hands_free(app: OrionApp, cfg: Config, transcriber, voice_id: dict, events, interrupt, show):
    """The hands-free runner (Phase 7a): built now, started now only if [listen] hands_free is on."""
    from orion.audio.echo import NoEcho, make_echo
    from orion.audio.listen import MicListener
    from orion.handsfree import ACK, HandsFreeRunner

    speaker = app.speaker
    echo = make_echo(speaker.output_latency) if cfg.listen.echo_cancellation else NoEcho()
    speaker.on_played = echo.played

    def verify(audio):
        model = voice_id.get("model")
        return None if model is None else model.verify(audio).verified  # not loaded yet: nothing counts

    def ask(text: str) -> None:
        interrupt.set()  # a reply in progress stops: you've moved on
        events.put(("spoken", text))

    def stop() -> None:
        interrupt.set()
        speaker.stop()

    runner = HandsFreeRunner(
        verify=verify,
        transcribe=lambda audio: transcriber.transcribe(audio).text,
        on_ask=ask,
        on_stop=stop,
        on_ack=lambda: speaker.cue(ACK),
        speaking=lambda: speaker.speaking,
        quiet=lambda: app.quiet,
        note=lambda text: show.note(text, 2.0),
        audit=app.audit.record,
        listener_factory=lambda on_speech: MicListener(on_speech, echo=echo),
        follow_up=cfg.listen.follow_up_seconds,
        overheard=app.registry.services.get("overheard"),
    )
    speaker.prepare_cues([ACK])
    app.hands_free = runner
    if cfg.listen.hands_free:
        threading.Thread(target=lambda: _toggle_hands_free(app, show, on=True), daemon=True).start()
    return runner


def _toggle_hands_free(app: OrionApp, show, on: bool | None = None) -> None:
    from orion.audio.voiceid import VOICEPRINT

    runner = app.hands_free
    if runner is None:
        return
    turn_on = (not runner.on) if on is None else on
    if turn_on and not VOICEPRINT.exists():
        app.say("Hands-free needs to know your voice first, sir. Run python -m orion --enroll once.")
        return
    result = runner.start() if turn_on else runner.stop()
    show.note("hands-free on" if runner.on else "hands-free off", 3.0)
    print(f"\n  [{result}]")


def voice_with_orb(app: OrionApp, cfg: Config) -> None:
    """Voice mode with the orb. The windows run in a process of their own (orion.ui.host), so they
    stay smooth however busy speech recognition, the voice and the brain keep this one."""
    from orion.audio.stt import Recorder
    from orion.trace_view import format_trace
    from orion.ui.link import UiClient, UiSide

    speaker = app.speaker
    recorder = Recorder()
    events: queue.Queue = queue.Queue()
    quit_now = threading.Event()
    holder: dict = {}

    def quit_orion() -> None:
        app.kill()
        quit_now.set()
        holder["ui"].quit()

    def open_output() -> None:
        from orion.paths import OUTPUT

        OUTPUT.mkdir(parents=True, exist_ok=True)
        os.startfile(OUTPUT)  # noqa: S606 (ORION's own output folder)

    side = UiSide(
        on_typed=lambda text: events.put(("typed", text)),
        on_area=app.set_area,
        on_circle=app.set_circle,
        on_tray={
            "toggle_quiet": app.toggle_quiet,
            # The tray needs someone at the mouse, so it counts as the owner (like typing).
            "toggle_internet": lambda: app.set_internet(not app.internet),
            "self_check": lambda: _self_check_in_background(app, cfg, holder["ui"].presence),
            "open_output": open_output,
            "google_sign_in": app.google_sign_in,
            "open_desk": app.open_desk,
            "toggle_hands_free": lambda: _toggle_hands_free(app, holder["ui"].presence),
            "open_memory": lambda: threading.Thread(target=app.open_memory_viewer, daemon=True).start(),
            "quit": quit_orion,
        },
        on_ui=app.handle_ui,
        levels=lambda: (speaker.speaking, speaker.level, recorder.level, app.quiet),
        status=app.status_text,
        states=lambda: {
            "quiet": app.quiet,
            "internet": app.internet,
            "hands_free": app.hands_free is not None and app.hands_free.on,
            "listening_in": "overheard" in app.registry.services and app.registry.services["overheard"].joined,
        },
        trace_text=lambda: format_trace(app.conv.last_trace),
    )
    ui = UiClient(cfg.ui, side)
    holder["ui"] = ui
    app.on_card = ui.show_card
    app.on_desk = ui.show_desk
    app.on_memory_view = ui.show_memory
    app.on_scene = ui.show_scene
    app.use_confirm_cards(ui.show_confirm, ui.close_confirm)
    try:
        ui.run(lambda: voice_loop(app, cfg, quit_now, recorder=recorder, presence=ui.presence, ui=ui, events=events))
    finally:
        quit_now.set()


def _get_small_brain(cfg: Config) -> int:
    """Download the small brain (stands in while GPU memory is low) into the project's own Ollama folder."""
    from orion.brain.ollama_server import OllamaServer

    name = cfg.brain.small_model
    if not name:
        print('The small brain is off ([brain] small_model = "" in config/orion.toml).')
        return 1
    server = OllamaServer(cfg.brain)
    server.start()
    try:
        if server.has_model(name):
            print(f"{name} is already downloaded.")
        else:
            print(f"Downloading {name} into models/ollama ...")
            server.pull_model(name)
            print("Done.")
    finally:
        server.stop()
    return 0


def _get_vision(cfg: Config) -> int:
    """Download the vision model into the project's own Ollama folder (models/ollama)."""
    from orion.brain.ollama_server import OllamaServer

    name = cfg.tools.vision_model
    if not name:
        print('Vision is off ([tools] vision_model = "" in config/orion.toml).')
        return 1
    server = OllamaServer(cfg.brain)
    server.start()
    try:
        if server.has_model(name):
            print(f"{name} is already downloaded.")
        else:
            print(f"Downloading {name} into models/ollama ...")
            server.pull_model(name)
            print("Done.")
    finally:
        server.stop()
    return 0


def _pin_command(set_it: bool) -> int:
    """Set or remove the PIN asked on confirmation cards (typed hidden, twice; only a hash is kept)."""
    from getpass import getpass

    from orion.safety.confirm import Pin

    pin = Pin()
    if not set_it:
        print(pin.clear())
        return 0
    first = getpass("New PIN (4 to 8 digits, hidden): ")
    if getpass("Same PIN again: ") != first:
        print("The two PINs differ. Nothing changed.")
        return 1
    result = pin.set(first)
    print(result)
    return 0 if result.startswith("PIN set") else 1


def _memory_command(export: bool) -> int:
    """Export everything (a zip in ORION's output folder), or delete all memory after typed confirmation."""
    from orion.memory import MemoryStore, MemoryTools
    from orion.memory.tools import delete_memory

    store = MemoryStore()
    try:
        if export:
            print(MemoryTools(store).export_everything())
            return 0
        facts, turns = len(store.facts()), len(store.turns(limit=1_000_000))
        print(f"This deletes {facts} memories, {turns} past conversations and every memory backup. It can't be undone.")
        if input("Type DELETE to go ahead: ").strip() != "DELETE":
            print("Nothing was deleted.")
            return 1
        print(delete_memory(store))
        return 0
    finally:
        store.close()


def _google_login(connect: bool) -> int:
    """Sign in to Google in the browser (or sign out), and switch ORION's mail to Gmail (or off)."""
    from orion.mail.google import CLIENT_FILE, GoogleAuth, setup_help
    from orion.settings import save_user_settings

    auth = GoogleAuth()
    if not connect:
        print(auth.sign_out())
        save_user_settings({"tools": {"mail": "none"}})
        return 0
    if not CLIENT_FILE.exists():
        print(setup_help())
        return 1
    print("Opening Google's sign-in page in your browser. Sign in there and allow read-only Gmail and Calendar.")
    result = auth.sign_in()
    print(result)
    if result.startswith("Connected"):
        save_user_settings({"tools": {"mail": "gmail"}})
        print("ORION will use your Gmail and Google Calendar from its next start.")
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Hindi text in the Windows console
    parser = argparse.ArgumentParser(prog="orion", description="ORION personal voice assistant")
    parser.add_argument("--text", action="store_true", help="type instead of speaking")
    parser.add_argument("--mute", action="store_true", help="type, and show replies without audio")
    parser.add_argument("--voices", action="store_true", help="listen to the voices and pick one")
    parser.add_argument("--no-orb", action="store_true", help="voice mode without the orb window")
    parser.add_argument("--check", action="store_true", help="self-check: is everything working? (and fix it)")
    parser.add_argument("--enroll", action="store_true", help="teach ORION your voice (about 30 seconds)")
    parser.add_argument("--forget-voice", action="store_true", help="delete your saved voiceprint")
    parser.add_argument("--fake-mail", action="store_true", help="try mail and calendar on a test inbox")
    parser.add_argument("--export", action="store_true", help="export everything ORION keeps about you (zip)")
    parser.add_argument("--delete-memory", action="store_true", help="delete every memory and past conversation")
    parser.add_argument("--connect-google", action="store_true", help="sign in to Gmail + Calendar (read-only)")
    parser.add_argument("--disconnect-google", action="store_true", help="sign out of Google and delete the login")
    parser.add_argument("--set-pin", action="store_true", help="set a PIN that every confirmation card asks for")
    parser.add_argument("--clear-pin", action="store_true", help="remove the confirmation PIN")
    parser.add_argument("--get-vision", action="store_true", help="download the vision model (about 3 GB)")
    parser.add_argument(
        "--get-small-brain", action="store_true", help="download the small brain for low GPU memory (about 2.5 GB)"
    )
    args = parser.parse_args(argv)
    if args.set_pin or args.clear_pin:
        return _pin_command(set_it=args.set_pin)

    cfg = load_config()
    if args.export or args.delete_memory:
        return _memory_command(export=args.export)
    if args.connect_google or args.disconnect_google:
        return _google_login(connect=args.connect_google)
    if args.fake_mail:
        cfg.tools.mail = "fake"
        print("Mail and calendar: the fake test inbox (not your real mail).")
    print(f"ORION {__version__}")
    if args.get_vision:
        return _get_vision(cfg)
    if args.get_small_brain:
        return _get_small_brain(cfg)
    if args.check:
        from orion.selfcheck import main as self_check

        return self_check(cfg)
    if args.enroll:
        from orion.enroll import main as enroll

        return enroll(cfg)
    if args.forget_voice:
        from orion.enroll import forget

        return forget()
    if args.voices:
        from orion.voices import audition

        try:
            audition(cfg)
        except (KeyboardInterrupt, EOFError):
            print("\nNo change.")
        return 0

    from orion.ui.winutil import SingleInstance

    lock = SingleInstance()
    if lock.already_running:
        print("ORION is already running (look for the orb). Quit that one first with Ctrl+Alt+K.")
        return 1
    app: OrionApp | None = None
    speaker = None
    try:
        if not args.mute:
            from orion.audio.tts import Speaker

            print("Loading voice ...")
            speaker = Speaker(cfg.tts)
            speaker.warm_up()
            from orion.fillers import FILLERS

            speaker.prepare_cues(FILLERS)  # made in the background, so they play instantly later
        app = OrionApp(cfg, speaker=speaker)
        if args.text or args.mute:
            app.start_background()
            text_loop(app)
        elif cfg.ui.orb and not args.no_orb:
            voice_with_orb(app, cfg)
        else:
            voice_loop(app, cfg, threading.Event())
    except KeyboardInterrupt:
        pass
    except (BrainError, RuntimeError, TimeoutError, FileNotFoundError) as exc:
        print(f"\nProblem: {exc}")
        return 1
    finally:
        if app is not None:
            app.shutdown()
        elif speaker is not None:
            speaker.close()
        lock.release()
        print("\nORION stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
