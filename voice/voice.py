#!/usr/bin/env python3
"""Experimental push-to-talk offline voice interface for CGL+ Lloyd."""
from __future__ import annotations

import argparse
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

MODEL = Path("/var/lib/lloyd/models/lloyd-model.gguf")
VOSK_MODEL = Path("/var/lib/lloyd/models/vosk-model-small-en-us-0.15")
LLAMA = "/usr/local/bin/llama-cli"
CONFIG = Path(__import__("os").environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "lloyd/lloyd.conf"


def settings():
    values = {}
    if CONFIG.exists():
        for line in CONFIG.read_text(errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return {
        "name": values.get("name", "Lloyd"),
        "threads": values.get("threads", "3"),
        "context": values.get("context", "512"),
        "max_tokens": values.get("max_tokens", "120"),
    }


def speak(text: str):
    if not text.strip():
        return
    subprocess.run(["espeak-ng", "-s", "145", text], check=False)


def listen_once(vosk_model, sd):
    audio_queue = queue.Queue()
    finished = threading.Event()

    def callback(indata, frames, time_info, status):
        if status:
            print(f"Audio input: {status}", file=sys.stderr)
        audio_queue.put(bytes(indata))

    recognizer = vosk.KaldiRecognizer(vosk_model, 16000)
    print("Listening. Press Enter when you have finished speaking.")
    with sd.RawInputStream(samplerate=16000, blocksize=8000, dtype="int16",
                           channels=1, callback=callback):
        stopper = threading.Thread(target=lambda: (sys.stdin.readline(), finished.set()), daemon=True)
        stopper.start()
        while not finished.is_set():
            try:
                data = audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            recognizer.AcceptWaveform(data)
    result = json.loads(recognizer.FinalResult())
    return result.get("text", "").strip()


def ask_lloyd(prompt: str, cfg: dict) -> str:
    system = (
        f"You are {cfg['name']}, a concise and capable offline assistant. "
        "Answer ordinary questions directly. Attempt basic arithmetic and explain "
        "your working briefly when useful. Explain technical topics accurately in "
        "simple language. Follow instructions. Admit uncertainty; never invent facts "
        "or claim to use the internet."
    )
    full_prompt = (
        f"<|im_start|>system\n{system}\n<|im_end|>\n"
        f"<|im_start|>user\n{prompt}\n<|im_end|>\n"
        "<|im_start|>assistant\n"
    )
    command = [
        LLAMA, "-m", str(MODEL), "-p", full_prompt,
        "-n", cfg["max_tokens"], "-c", cfg["context"],
        "-t", cfg["threads"], "--temp", "0.4",
        "--no-display-prompt", "--simple-io", "-no-cnv",
    ]
    result = subprocess.run(command, text=True, capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(detail or f"llama-cli exited with {result.returncode}")
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description="CGL+ Lloyd offline voice mode")
    parser.add_argument("--once", action="store_true", help="listen for one request, then exit")
    args = parser.parse_args()

    if not MODEL.is_file():
        raise SystemExit(f"Model not found: {MODEL}")
    if not VOSK_MODEL.is_dir():
        raise SystemExit(
            f"Speech model not found: {VOSK_MODEL}\n"
            "Install voice support with: sudo bash /opt/lloyd/voice/install-voice.sh"
        )
    if not Path(LLAMA).is_file():
        raise SystemExit(f"llama-cli not found: {LLAMA}")

    try:
        import sounddevice as sd
        import vosk
    except ImportError as exc:
        raise SystemExit(
            f"Missing voice dependency ({exc}). Run: "
            "sudo bash /opt/lloyd/voice/install-voice.sh"
        )

    cfg = settings()
    vosk_model = vosk.Model(str(VOSK_MODEL))
    print(f"{cfg['name']} | CGL+ Lloyd | OFFLINE VOICE")
    print("Press Enter to start listening; press Enter again to finish.")
    print("Say 'exit' or press Ctrl+C to quit.")
    while True:
        input("\nPress Enter to talk...")
        try:
            transcript = listen_once(vosk_model, sd)
            if not transcript:
                print("I didn't catch that. Try again.")
                continue
            print(f"You: {transcript}")
            if transcript.lower() in {"exit", "quit", "stop"}:
                break
            print("Lloyd is thinking...")
            answer = ask_lloyd(transcript, cfg)
            print(f"\nLloyd: {answer}")
            speak(answer)
        except KeyboardInterrupt:
            print("\nExiting voice mode.")
            break
        except Exception as exc:
            print(f"Voice error: {exc}", file=sys.stderr)
            print("Check the microphone, audio device and voice installation.")


if __name__ == "__main__":
    main()
