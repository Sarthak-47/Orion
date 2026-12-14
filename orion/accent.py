"""Whisper fine-tuned on your accent (Phase 7b): three commands, run when you have time.

    python -m orion.accent record     read sentences aloud (about 20 minutes; you can stop and resume)
    python -m orion.accent train      teach Whisper your voice (about an hour on the GPU)
    python -m orion.accent check      compare it with the normal Whisper; switch only if it's better

Everything stays in the project: recordings in data/accent/ (yours, never committed), the base model
in .cache/huggingface/, the tuned model in models/whisper/accent/. Training is LoRA (small add-on
weights) on Whisper large-v3-turbo, merged and converted for faster-whisper. ORION keeps the normal
Whisper until `check` shows the tuned one makes fewer mistakes on recordings it never trained on.
Delete everything with: python -m orion.accent forget
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from orion.paths import DATA, MODELS, setup_local_env

ACCENT_DIR = DATA / "accent"
TUNED_NAME = "accent"
TUNED_DIR = MODELS / "whisper" / TUNED_NAME
BASE_MODEL = "openai/whisper-large-v3-turbo"
SAMPLE_RATE = 16_000
HELD_OUT = 0.15  # share of recordings kept for the check, never trained on
# The same PyTorch versions as requirements.txt, built with CUDA (the driver here supports CUDA 13.4).
CUDA_TORCH = (
    ".venv\\Scripts\\python.exe -m pip install torch==2.15.0+cu132 torchaudio==2.11.1+cu132"
    " --index-url https://download.pytorch.org/whl/cu132"
)

# What you'll say to ORION, plus names and places Whisper finds hard. Short, so each takes a few seconds.
SENTENCES = [
    "Orion, what's the weather in Pune today?",
    "Hey Orion, open Spotify and play my liked songs.",
    "Set a timer for twenty five minutes.",
    "Remind me to call Priya at six thirty.",
    "Orion, turn the volume down to thirty percent.",
    "Open VS Code and the project folder.",
    "What's on my calendar tomorrow morning?",
    "Do I have any urgent emails from Rahul?",
    "Draft a reply to Ananya saying I'll be there by eight.",
    "Search YouTube for DBMS normalisation lectures.",
    "Orion, how much battery is left?",
    "Close Chrome and open Notepad.",
    "Read the email from the accounts department.",
    "Make a PowerPoint on the Mughal empire with six slides.",
    "Quiz me on operating system scheduling algorithms.",
    "Show me a 3D model of a methane molecule.",
    "Orion, what time is my train to Bengaluru?",
    "Add gym to my calendar at seven in the evening.",
    "What's eighteen percent of two thousand four hundred and fifty?",
    "Remember that my exam is on the eighteenth of December.",
    "Switch to WhatsApp.",
    "Pause the music.",
    "Next track, please.",
    "Mute the laptop.",
    "Orion, start listening.",
    "Orion, join the conversation.",
    "Leave the conversation.",
    "Show me how to save this as a PDF.",
    "Click the export button.",
    "Where is the bold button?",
    "Open the documents folder.",
    "What's in this picture?",
    "Explain this error on my screen.",
    "Set a reminder for Diwali shopping on Saturday.",
    "My friend Kabir lives in Hyderabad.",
    "Call Aditya after the lecture ends.",
    "How far is Lonavala from Mumbai?",
    "Send an email to Sneha about the lab report.",
    "Open Gmail in the browser.",
    "Search Wikipedia for Chandrayaan three.",
    "What's the air quality in Delhi right now?",
    "Remind me to pay the electricity bill on the fifth.",
    "Orion, study mode.",
    "Run my morning routine.",
    "Save a skill called exam prep.",
    "What did I ask you yesterday about Kubernetes?",
    "Forget what I said about Shreya.",
    "Turn on the internet.",
    "Go offline.",
    "Orion, stop.",
    "Wait, that's enough.",
    "Thanks, Orion, that's all for now.",
    "Book a slot for badminton at Shivaji Nagar.",
    "Play Arijit Singh on Spotify.",
    "Is my laptop plugged in?",
    "Which apps are open right now?",
    "Type: meeting moved to Thursday at four.",
    "Create a Word document with my notes on compiler design.",
    "Translate 'good morning' into Marathi.",
    "How many calories are in two parathas?",
    "Orion, what's the capital of Arunachal Pradesh?",
    "Set the volume to fifty.",
    "Turn it up a bit.",
    "Open the Desk.",
    "Show my memory and diary.",
    "Clear the cards.",
    "What's the score in the India versus Australia match?",
    "Remind me to take my medicine at nine every night.",
    "Cancel all my reminders.",
    "Who is right, Orion?",
    "Sum up our discussion.",
    "Point out the mute button.",
    "Next step.",
    "Clear the drawing.",
    "What's the date of Holi next year?",
    "Open the file named Vikram's resume.",
    "List the files in Downloads.",
    "Hey Orion, are you there?",
    "Good night, Orion.",
    "Orion, tell me a fact about Ramanujan.",
    "I'm studying for the GATE exam.",
    "My roll number is in the college portal.",
    "Check my mail from Professor Kulkarni.",
    "What's free on my calendar this Friday?",
    "Move my study session to half past five.",
    "Explain normal forms with an example.",
    "Write a short note about the Western Ghats.",
    "How do I export this sheet as CSV?",
    "Open Settings in Chrome.",
    "Show me where the downloads are in Edge.",
    "Play some lo-fi music on YouTube.",
    "Orion, what's my schedule for the week?",
    "Set an alarm for six fifteen tomorrow.",
    "Did Mehul reply to my email?",
    "Read the latest message from the hostel warden.",
    "Find the train from Nagpur to Chennai.",
    "What's the weather in Thiruvananthapuram?",
    "Open Jio Cinema.",
    "Remind me about the Zomato refund tomorrow.",
    "Orion, that's wrong, try again.",
]


@dataclass
class Clip:
    file: str
    text: str


def clips_file(folder: Path) -> Path:
    return folder / "clips.tsv"


def load_clips(folder: Path) -> list[Clip]:
    path = clips_file(folder)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return [Clip(r[0], r[1]) for r in csv.reader(fh, delimiter="\t") if len(r) == 2 and (folder / r[0]).exists()]


def save_clip(folder: Path, clip: Clip) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    clips = [c for c in load_clips(folder) if c.file != clip.file] + [clip]
    with clips_file(folder).open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh, delimiter="\t").writerows([c.file, c.text] for c in clips)


def held_out(clip: Clip) -> bool:
    """Is this clip kept for the check (never trained on)? Fixed by its text, so it never changes."""
    return int(hashlib.sha1(clip.text.encode()).hexdigest(), 16) % 100 < HELD_OUT * 100


def split(clips: list[Clip]) -> tuple[list[Clip], list[Clip]]:
    train = [c for c in clips if not held_out(c)]
    test = [c for c in clips if held_out(c)]
    return train, test


def _norm(text: str) -> list[str]:
    import re

    return re.sub(r"[^a-z0-9' ]", " ", text.lower().replace("-", " ")).split()


def word_errors(reference: str, heard: str) -> tuple[int, int]:
    """(edits, words): word-level Levenshtein distance and the reference's length."""
    ref, hyp = _norm(reference), _norm(heard)
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return row[-1], len(ref)


def wer(pairs: list[tuple[str, str]]) -> float:
    edits = words = 0
    for ref, heard in pairs:
        e, n = word_errors(ref, heard)
        edits, words = edits + e, words + n
    return edits / max(1, words)


# -- record -----------------------------------------------------------------------------------------


def record(folder: Path = ACCENT_DIR, count: int = 0) -> int:
    import numpy as np
    import sounddevice as sd
    import soundfile as sf

    done = {c.text for c in load_clips(folder)}
    todo = [s for s in SENTENCES if s not in done][: count or None]
    print(f"{len(done)} recorded, {len(todo)} to go. Recordings stay in {folder} (never uploaded or committed).")
    print("For each sentence: press Enter, read it naturally, press Enter again. 'r' redoes the last, 'q' stops.\n")
    i = 0
    while i < len(todo):
        sentence = todo[i]
        answer = input(f"[{i + 1}/{len(todo)}]  {sentence}\n   Enter to start ").strip().lower()
        if answer == "q":
            return 0
        if answer == "r" and i > 0:
            i -= 1  # the previous sentence again (its recording is replaced)
            continue
        chunks: list = []
        with sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=lambda d, *_, out=chunks: out.append(d.copy())
        ):
            input("   recording... Enter to stop ")
        audio = np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, np.float32)
        if len(audio) < SAMPLE_RATE * 0.6 or float(np.abs(audio).max(initial=0)) < 0.01:
            print("   That was too short or too quiet; once more.")
            continue
        name = f"clip_{hashlib.sha1(sentence.encode()).hexdigest()[:10]}.wav"
        folder.mkdir(parents=True, exist_ok=True)
        sf.write(folder / name, audio, SAMPLE_RATE)
        save_clip(folder, Clip(name, sentence))
        i += 1
    print(f"\nAll done: {len(load_clips(folder))} recordings. Next: python -m orion.accent train")
    return 0


# -- train ------------------------------------------------------------------------------------------


def train(
    folder: Path = ACCENT_DIR,
    base: str = BASE_MODEL,
    out: Path = TUNED_DIR,
    epochs: int = 4,
    allow_cpu: bool = False,
    max_steps: int = 0,
) -> int:
    setup_local_env()
    import numpy as np
    import soundfile as sf
    import torch

    clips = load_clips(folder)
    training, _check = split(clips)
    if len(training) < 30 and not allow_cpu:
        print(f"Only {len(training)} recordings to train on; record at least 40 first (python -m orion.accent record).")
        return 1
    cuda = torch.cuda.is_available()
    if not cuda and not allow_cpu:
        print("Training needs PyTorch with CUDA (the one in .venv is CPU-only, for voice ID). Install it into .venv")
        print("with this command (about 2.5 GB; voice ID keeps working):\n")
        print("   " + CUDA_TORCH + "\n")
        return 1
    from peft import LoraConfig, get_peft_model
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    device = "cuda" if cuda else "cpu"
    print(f"Loading {base} (downloaded into .cache/huggingface the first time) ...")
    processor = WhisperProcessor.from_pretrained(base)
    processor.tokenizer.set_prefix_tokens(language="en", task="transcribe")
    model = WhisperForConditionalGeneration.from_pretrained(base)
    model.config.forced_decoder_ids = None
    model.generation_config.forced_decoder_ids = None
    if cuda:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model = get_peft_model(
        model, LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, target_modules=["q_proj", "v_proj"])
    )
    model.to(device)
    start_id = model.config.decoder_start_token_id

    def example(clip: Clip):
        audio, _sr = sf.read(folder / clip.file, dtype="float32")
        feats = processor.feature_extractor(audio, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_features[0]
        labels = processor.tokenizer(clip.text).input_ids
        if labels and labels[0] == start_id:
            labels = labels[1:]  # the model adds it again when it shifts the labels
        return feats, labels

    data = [example(c) for c in training]
    batch_size, accumulate = (4, 2) if cuda else (2, 1)
    optimiser = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
    scaler = torch.amp.GradScaler(enabled=cuda)
    model.train()
    step, t0 = 0, time.time()
    rng = np.random.default_rng(0)
    for epoch in range(epochs):
        order = rng.permutation(len(data))
        total = 0.0
        for b in range(0, len(order), batch_size):
            batch = [data[i] for i in order[b : b + batch_size]]
            feats = torch.stack([f for f, _ in batch]).to(device)
            longest = max(len(lab) for _, lab in batch)
            labels = torch.tensor([lab + [-100] * (longest - len(lab)) for _, lab in batch]).to(device)
            with torch.autocast(device_type=device, dtype=torch.float16, enabled=cuda):
                loss = model(input_features=feats, labels=labels).loss / accumulate
            scaler.scale(loss).backward()
            total += float(loss.detach()) * accumulate
            if (b // batch_size + 1) % accumulate == 0:
                scaler.step(optimiser)
                scaler.update()
                optimiser.zero_grad()
            step += 1
            if max_steps and step >= max_steps:
                break
        print(
            f"  round {epoch + 1}/{epochs}: loss {total / max(1, len(order) // batch_size):.3f}"
            f" ({time.time() - t0:.0f}s)"
        )
        if max_steps and step >= max_steps:
            break
    print("Merging and converting for faster-whisper ...")
    merged = model.merge_and_unload()
    hf_dir = out.parent / (out.name + "-hf")
    shutil.rmtree(hf_dir, ignore_errors=True)
    merged.save_pretrained(hf_dir)
    processor.save_pretrained(hf_dir)
    # faster-whisper reads the audio settings (e.g. 128 mel bands for large-v3) from this file.
    processor.feature_extractor.to_json_file(str(hf_dir / "preprocessor_config.json"))
    convert(hf_dir, out)
    shutil.rmtree(hf_dir, ignore_errors=True)
    print(f"Saved to {out}. Next: python -m orion.accent check")
    return 0


def convert(hf_dir: Path, out: Path) -> None:
    from ctranslate2.converters import TransformersConverter

    files = [f for f in ("tokenizer.json", "preprocessor_config.json") if (hf_dir / f).exists()]
    shutil.rmtree(out, ignore_errors=True)
    TransformersConverter(str(hf_dir), copy_files=files).convert(str(out), quantization="int8_float16", force=True)


# -- check ------------------------------------------------------------------------------------------


def check(
    folder: Path = ACCENT_DIR,
    stock: str = "large-v3-turbo",
    tuned: Path = TUNED_DIR,
    apply: bool = True,
    device: str = "cuda",
) -> int:
    setup_local_env()
    import soundfile as sf
    from faster_whisper import WhisperModel

    from orion.audio.stt import WHISPER_DIR, model_source

    _train, test = split(load_clips(folder))
    if len(test) < 5:
        print(f"Only {len(test)} held-out recordings; record more first.")
        return 1
    if not (tuned / "model.bin").exists():
        print("No tuned model yet: python -m orion.accent train")
        return 1
    compute = "int8_float16" if device == "cuda" else "int8"
    scores = {}
    for label, source in (("normal Whisper", model_source(stock)), ("tuned on your voice", str(tuned))):
        model = WhisperModel(source, device=device, compute_type=compute, download_root=str(WHISPER_DIR))
        pairs = []
        for clip in test:
            audio, _sr = sf.read(folder / clip.file, dtype="float32")
            segments, _ = model.transcribe(audio, language="en", beam_size=1)
            pairs.append((clip.text, " ".join(s.text.strip() for s in segments)))
        scores[label] = wer(pairs)
        print(f"  {label:<22} {scores[label] * 100:.1f}% of words wrong ({len(pairs)} recordings it never trained on)")
        del model
    better = scores["tuned on your voice"] < scores["normal Whisper"] * 0.9  # at least 10% fewer mistakes
    if not better:
        print("The tuned model isn't clearly better, so ORION keeps the normal Whisper.")
        return 0
    if apply:
        from orion.settings import save_user_settings

        save_user_settings({"stt": {"model": TUNED_NAME}})
        print("ORION will use the tuned model from its next start (saved in data/settings.toml).")
        print('To go back: set [stt] model = "large-v3-turbo" there, or run python -m orion.accent forget')
    return 0


def forget(folder: Path = ACCENT_DIR, tuned: Path = TUNED_DIR) -> int:
    from orion.settings import USER_SETTINGS, save_user_settings

    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(tuned, ignore_errors=True)
    if USER_SETTINGS.exists() and TUNED_NAME in USER_SETTINGS.read_text(encoding="utf-8"):
        save_user_settings({"stt": {"model": "large-v3-turbo"}})
    print("Deleted your accent recordings and the tuned model; ORION uses the normal Whisper.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m orion.accent", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["record", "train", "check", "forget"])
    parser.add_argument("--count", type=int, default=0, help="record: only this many sentences now")
    parser.add_argument("--epochs", type=int, default=4, help="train: rounds over your recordings")
    args = parser.parse_args(argv)
    if args.command == "record":
        return record(count=args.count)
    if args.command == "train":
        return train(epochs=args.epochs)
    if args.command == "check":
        return check()
    return forget()


if __name__ == "__main__":
    sys.exit(main())
