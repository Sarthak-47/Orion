"""Hands-free mode (Phase 7a): the always-on microphone, joined to voice ID, Whisper and the voice loop.

Switched on and off with Ctrl+Alt+H, the tray, or "start/stop listening" ([listen] in config/orion.toml
sets how it starts). Needs your voiceprint: in hands-free mode only your voice is ever transcribed.
See orion.audio.listen for what happens to the sound.
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable

import numpy as np

from orion.audio.listen import Decision, HandsFree, MicListener, is_stop

ACK = "Yes, sir?"
# One word is too little to recognise a voice. While ORION is talking, a short bit of speech from anyone
# is transcribed, but only to see whether it's "stop": stopping ORION's voice is harmless (like Esc).
SHORT_STOP = 2.0  # seconds


class HandsFreeRunner:
    def __init__(
        self,
        *,
        verify: Callable[[np.ndarray], bool | None],  # True: your voice; False: not; None: can't tell yet
        transcribe: Callable[[np.ndarray], str],
        on_ask: Callable[[str], None],  # a request in your voice (goes to the voice loop)
        on_stop: Callable[[], None],  # cut ORION short
        on_ack: Callable[[], None],  # "Yes, sir?"
        speaking: Callable[[], bool],
        quiet: Callable[[], bool] = lambda: False,
        note: Callable[[str], None] = lambda _text: None,
        audit: Callable[..., None] = lambda *_a, **_k: None,
        listener_factory: Callable[[Callable[[np.ndarray], None]], MicListener] | None = None,
        follow_up: float = 6.0,
        clock: Callable[[], float] = time.monotonic,
        overheard=None,  # orion.overheard.Overheard: joining a conversation (Phase 7b)
    ) -> None:
        self.overheard = overheard
        self.verify, self.transcribe = verify, transcribe
        self.on_ask, self.on_stop, self.on_ack = on_ask, on_stop, on_ack
        self.speaking, self.quiet, self.note, self.audit = speaking, quiet, note, audit
        self.rules = HandsFree(follow_up=follow_up)
        self._clock = clock
        self._factory = listener_factory or (lambda on_speech: MicListener(on_speech))
        self.listener: MicListener | None = None
        self._bits: queue.Queue[np.ndarray] = queue.Queue(maxsize=8)
        self._stop = threading.Event()
        self._asked_at = -1e18  # when a hands-free request was last handed over
        self._was_speaking = False
        self.heard = 0  # bits of speech checked (for the panel)
        self.ignored_voices = 0  # bits dropped because the voice wasn't yours

    # -- on / off ----------------------------------------------------------------------------------

    @property
    def on(self) -> bool:
        return self.listener is not None and self.listener.running

    def start(self) -> str:
        if self.on:
            return "Hands-free is already on."
        self._stop.clear()
        self.listener = self._factory(self._heard)
        try:
            self.listener.start()
        except Exception as exc:  # no microphone, or it's busy
            self.listener = None
            return f"Hands-free couldn't start: {exc}"
        threading.Thread(target=self._work, daemon=True, name="hands-free-check").start()
        threading.Thread(target=self._watch_voice, daemon=True, name="hands-free-follow-up").start()
        self.audit("hands_free", on=True)
        return "Hands-free is on: say 'Orion' anywhere in a sentence."

    def stop(self) -> str:
        self._stop.set()
        if self.listener is not None:
            self.listener.stop()
        self.listener = None
        self.rules.sleep()
        if self.overheard is not None and self.overheard.joined:
            self.overheard.leave()  # the conversation is forgotten too
        self.audit("hands_free", on=False)
        return "Hands-free is off."

    def pause(self, paused: bool) -> None:
        """While you hold the talk key, push-to-talk has the microphone to itself."""
        if self.listener is not None:
            self.listener.paused = paused

    # -- the work ----------------------------------------------------------------------------------

    def _heard(self, audio: np.ndarray) -> None:
        try:
            self._bits.put_nowait(audio)
        except queue.Full:  # checks are behind (a long monologue nearby): drop the oldest-style overflow
            pass

    def _work(self) -> None:
        while not self._stop.is_set():
            try:
                audio = self._bits.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                self.handle(audio)
            except Exception as exc:  # one bad bit of sound must never stop hands-free
                print(f"\n  [hands-free: {exc}]")

    def handle(self, audio: np.ndarray) -> Decision:
        """One bit of speech: your voice? then what did you say? then what does it mean?"""
        if self.quiet():
            return Decision("ignore")
        self.heard += 1
        mine = self.verify(audio)
        if not mine and self.speaking() and len(audio) < SHORT_STOP * 16_000:
            if is_stop(self.transcribe(audio)):  # only "stop"; the text is not kept or used otherwise
                self.note("stopped")
                self.on_stop()
                return Decision("stop")
            self.ignored_voices += 1
            return Decision("ignore")
        joined = self.overheard is not None and self.overheard.joined
        if not mine and joined and mine is not None and not self.speaking():
            # Listening in on a conversation (you switched it on): others are written down, in memory only.
            self.overheard.add("someone else", self.transcribe(audio))
            return Decision("ignore")
        if not mine:  # someone else, the TV, or ORION itself: never transcribed
            self.ignored_voices += 1
            return Decision("ignore")
        text = self.transcribe(audio).strip()
        if not text:
            return Decision("ignore")
        if joined:
            self.overheard.add("you", text)
        decision = self.rules.decide(text, self.speaking(), self._clock())
        if decision.kind == "ack":
            self.note("yes?")
            self.on_ack()
        elif decision.kind == "stop":
            self.note("stopped")
            self.on_stop()
        elif decision.kind == "ask":
            if self.speaking():
                self.on_stop()  # you talked over ORION: it stops and listens to you
            self._asked_at = self._clock()
            self.on_ask(decision.text)
        return decision

    def _watch_voice(self) -> None:
        """When ORION finishes answering a hands-free request, a follow-up needs no name for a moment."""
        while not self._stop.is_set():
            speaking = self.speaking()
            now = self._clock()
            if self._was_speaking and not speaking and now - self._asked_at < 120:
                self.rules.answered(now)
            self._was_speaking = speaking
            time.sleep(0.15)
