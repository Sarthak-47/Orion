from orion.speech_text import SentenceStream, is_hindi, speakable, strip_thinking


def stream(chunks: list[str]) -> list[str]:
    s = SentenceStream()
    out: list[str] = []
    for c in chunks:
        out += s.feed(c)
    return out + s.flush()


def test_sentences_come_out_as_soon_as_complete():
    s = SentenceStream()
    assert s.feed("Hello there. How ") == ["Hello there."]
    assert s.feed("are you? I am") == ["How are you?"]
    assert s.flush() == ["I am"]


def test_streamed_word_by_word_matches_whole():
    text = "Four, sir. The weather is clear! Anything else?"
    assert stream(list(text)) == ["Four, sir.", "The weather is clear!", "Anything else?"]


def test_lists_headings_and_code_are_not_spoken():
    text = "Here you go.\n- item one\n1. item two\n# Heading\n```\ncode()\n```\nDone."
    assert stream([text]) == ["Here you go.", "Done."]


def test_markdown_links_urls_and_emoji_removed():
    assert speakable("See **this** [page](http://x.com) at https://example.com now 🚀.") == "See this page at now ."
    assert speakable("...") == ""


def test_hindi_danda_ends_a_sentence():
    assert stream(["आज मौसम अच्छा है। कल बारिश होगी।"]) == ["आज मौसम अच्छा है।", "कल बारिश होगी।"]


def test_long_run_on_sentence_is_split():
    words = " ".join(["word"] * 80)
    parts = stream([words])
    assert len(parts) >= 2
    assert all(len(p) <= 220 for p in parts)


def test_thinking_blocks_are_dropped():
    assert strip_thinking("<think>hmm\nlet me see</think>Answer.") == "Answer."
    assert stream(["<think>\nsecret plan\n</think>\nAnswer here."]) == ["Answer here."]


def test_is_hindi():
    assert is_hindi("आज मौसम बहुत अच्छा है")
    assert not is_hindi("Aaj mausam accha hai")
    assert not is_hindi("123 !!")
