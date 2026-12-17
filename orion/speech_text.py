"""Turn a streaming LLM reply into sentences ORION can speak.

Pure functions only (no audio), so they are easy to test.
- Prose is spoken one sentence at a time, as soon as each sentence is complete.
- Lists, headings, tables, quotes and code blocks are for the screen only.
- Markdown, links, URLs and emoji are removed from what is said.
"""

from __future__ import annotations

import re

# Sentence end: . ! ? … or the Hindi danda (।), followed by whitespace.
_SENTENCE_END = re.compile(r"([.!?…।]+[\"'”’)\]]*)(\s+)")
_SCREEN_ONLY_LINE = re.compile(r"^\s*(?:[-*•+]\s|\d{1,2}[.)]\s|>|#{1,6}\s|\|)")
_URL = re.compile(r"https?://\S+|www\.\S+")
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_MARKS = re.compile(r"(\*\*|__|\*|_|`|~~)")
# Emoji and pictographs, plus the joiners and variation marks that stick them together.
_EMOJI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff\U00002300-\U000023ff"
    "\U00002b00-\U00002bff\U0000fe0f\U0000200d]"
)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# A run-on sentence longer than this is spoken in pieces rather than waiting for its end.
MAX_CHARS = 220


def strip_emoji(text: str) -> str:
    """The same text without emojis (ORION shows none, on screen or in speech)."""
    return _EMOJI.sub("", text)


def strip_thinking(text: str) -> str:
    """Remove <think>...</think> blocks some models emit."""
    return _THINK.sub("", text)


def spoken_maths(text: str) -> str:
    """Maths written for the eye (LaTeX like $x^3 \\cdot \\sin(x)$, or x^2) as words: 'x cubed times sin(x)'."""
    if not re.search(r"[$^\\]", text):
        return text
    text = text.replace("$", "")
    text = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"\1 over \2", text)
    text = re.sub(r"\\sqrt\{([^{}]*)\}", r"root of \1", text)
    text = re.sub(r"\\(cdot|times)\b", " times ", text)
    text = re.sub(r"\\(left|right)\b", "", text)
    text = re.sub(r"\\([a-zA-Z]+)", r"\1", text)  # \sin -> sin, \pi -> pi
    text = re.sub(r"\^\{([^{}]*)\}", r"^\1", text).replace("{", "").replace("}", "")
    text = re.sub(r"\^2\b", " squared", text)
    text = re.sub(r"\^3\b", " cubed", text)
    text = re.sub(r"\^\(?([\w.-]+)\)?", r" to the power \1", text)
    return text


def speakable(sentence: str) -> str:
    """Clean one sentence for speech. Returns "" if nothing should be said."""
    if _SCREEN_ONLY_LINE.match(sentence):
        return ""
    text = _MD_LINK.sub(r"\1", spoken_maths(sentence))
    text = _URL.sub("", text)
    text = _MD_MARKS.sub("", text)
    text = _EMOJI.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Nothing left worth saying (e.g. only punctuation).
    if not re.search(r"\w", text):
        return ""
    return text


def is_hindi(text: str) -> bool:
    """True if the text is mostly written in Devanagari script."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    deva = sum(1 for c in letters if _DEVANAGARI.match(c))
    return deva / len(letters) >= 0.5


class SentenceStream:
    """Collects streamed text chunks and yields complete, speakable sentences."""

    def __init__(self, max_chars: int = MAX_CHARS) -> None:
        self._buf = ""
        self._in_code = False
        self._in_think = False
        self._max = max_chars

    def feed(self, chunk: str) -> list[str]:
        self._buf += chunk
        out: list[str] = []
        # Handle complete lines first, so line-based rules (lists, code fences) apply.
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            out.extend(self._line(line))
        out.extend(self._sentences(final=False))
        return out

    def flush(self) -> list[str]:
        out = self._line(self._buf) if self._buf else []
        self._buf = ""
        return out

    # -- internals -------------------------------------------------------

    def _line(self, line: str) -> list[str]:
        stripped = line.strip()
        if "<think>" in stripped:
            self._in_think = True
        if self._in_think:
            if "</think>" in stripped:
                self._in_think = False
                line = line.split("</think>", 1)[1]
                stripped = line.strip()
            else:
                return []
        if stripped.startswith("```"):
            self._in_code = not self._in_code
            return []
        if self._in_code or not stripped:
            return []
        if _SCREEN_ONLY_LINE.match(line):
            return []
        saved, self._buf = self._buf, line + " "
        out = self._sentences(final=True)
        self._buf = saved
        return out

    def _sentences(self, final: bool) -> list[str]:
        if self._in_code or self._in_think:
            return []
        if _SCREEN_ONLY_LINE.match(self._buf):
            # Wait for the end of the line; it will be dropped there.
            return []
        out: list[str] = []
        while True:
            m = _SENTENCE_END.search(self._buf)
            if not m:
                break
            sentence = self._buf[: m.end(1)]
            self._buf = self._buf[m.end() :]
            if spoken := speakable(sentence):
                out.append(spoken)
        if len(self._buf) > self._max:
            cut = self._buf.rfind(" ", 0, self._max)
            cut = cut if cut > 0 else self._max
            piece, self._buf = self._buf[:cut], self._buf[cut:].lstrip()
            if spoken := speakable(piece):
                out.append(spoken)
        if final and self._buf.strip():
            if spoken := speakable(self._buf):
                out.append(spoken)
            self._buf = ""
        return out


# Where a long first sentence may be cut so its first words are heard sooner: after a comma or
# similar, or before a joining word ("... is 31 degrees | with light rain later").
_CLAUSE_BREAK = re.compile(
    r"[,;:]\s+|\s+[—–-]\s+|\s+(?=(?:and|but|with|which|because|so|while|though|or|then|where|when)\s)"
)
CLAUSE_MIN_SENTENCE = 60  # shorter sentences are quick to make whole
CLAUSE_MIN_PART = 15  # neither piece shorter than this (no "Yes," on its own)
# The first piece must be long enough that, while it plays, the voice has time to make the rest
# (Kokoro makes speech about four times faster than it is spoken, plus a little start-up).
CLAUSE_MIN_SHARE = 0.25


def first_clause(sentence: str) -> tuple[str, ...]:
    """Cut a long sentence after its first clause, so its first words can be said sooner.

    Returns the sentence unchanged (one piece) when it is short or has no good place to cut.
    """
    text = sentence.strip()
    if len(text) < CLAUSE_MIN_SENTENCE:
        return (text,)
    for m in _CLAUSE_BREAK.finditer(text):
        head, rest = text[: m.end()].strip(), text[m.end() :].strip()
        if len(rest) < CLAUSE_MIN_PART:
            break
        if len(head) >= CLAUSE_MIN_PART and len(head) >= CLAUSE_MIN_SHARE * len(text):
            return head, rest
    return (text,)
