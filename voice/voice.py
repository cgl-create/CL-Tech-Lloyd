#!/usr/bin/env python3
"""CGL+ Lloyd offline voice assistant with local Vosk wake-word detection."""
from __future__ import annotations

import argparse
import json
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import os

MODEL = Path("/var/lib/lloyd/models/lloyd-model.gguf")
VOSK_MODEL = Path("/var/lib/lloyd/models/vosk-model-small-en-us-0.15")
LLAMA = "/usr/local/bin/llama-cli"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "lloyd/lloyd.conf"
LED_CONFIG = Path("/etc/lloyd/led.conf")


def read_kv(path: Path) -> dict:
    values = {}
    try:
        for line in path.read_text(errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    except OSError:
        pass
    return values


def settings():
    values = read_kv(CONFIG)
    values.update(read_kv(Path("/var/lib/lloyd/lloyd.conf")))
    return {
        "name": values.get("name", "Lloyd"),
        "threads": values.get("threads", "3"),
        "context": values.get("context", "512"),
        "max_tokens": values.get("max_tokens", "120"),
    }


class StatusLED:
    """Optional common-cathode/anode RGB LED. Disabled until /etc/lloyd/led.conf enables it."""
    COLORS = {
        "idle": (0.0, 0.0, 0.0),
        "wake_word": (0.55, 0.0, 1.0),
        "listening": (0.0, 0.75, 1.0),
        "thinking": (1.0, 0.45, 0.0),
        "speaking": (0.0, 1.0, 0.0),
        "error": (1.0, 0.0, 0.0),
    }

    def __init__(self):
        self.led = None
        cfg = read_kv(LED_CONFIG)
        if cfg.get("enabled", "false").lower() != "true":
            return
        try:
            from gpiozero import RGBLED
            common = cfg.get("common", "cathode").lower()
            if common not in ("cathode", "anode"):
                raise ValueError("LED common must be cathode or anode")
            self.led = RGBLED(
                red=int(cfg.get("red_gpio", "17")),
                green=int(cfg.get("green_gpio", "27")),
                blue=int(cfg.get("blue_gpio", "22")),
                active_high=(common == "cathode"),
            )
        except Exception as exc:
            print(f"RGB LED unavailable: {exc}", file=sys.stderr)

    def set(self, state: str):
        if self.led:
            try:
                self.led.color = self.COLORS.get(state, self.COLORS["idle"])
            except Exception as exc:
                print(f"RGB LED update failed: {exc}", file=sys.stderr)

    def close(self):
        if self.led:
            self.led.off()
            self.led.close()


def speak(text: str):
    if text.strip():
        subprocess.run(["espeak-ng", "-s", "145", text], check=False)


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


def microphone_muted() -> bool:
    try:
        return Path("/var/lib/lloyd/mic-muted").read_text().strip() == "1"
    except OSError:
        return False


def make_audio_stream(sd, audio_queue):
    def callback(indata, frames, time_info, status):
        if status:
            print(f"Audio input: {status}", file=sys.stderr)
        audio_queue.put(bytes(len(indata)) if microphone_muted() else bytes(indata))
    return sd.RawInputStream(
        samplerate=16000, blocksize=4000, dtype="int16",
        channels=1, callback=callback
    )


def rms_int16(data: bytes) -> float:
    import array
    samples = array.array("h")
    samples.frombytes(data[:len(data) - (len(data) % 2)])
    if not samples:
        return 0.0
    return (sum(x * x for x in samples) / len(samples)) ** 0.5


def wake_detect(vosk, sd, led):
    """Wait continuously for 'Hey Lloyd'. Returns after the phrase is recognized."""
    recognizer = vosk.KaldiRecognizer(vosk, 16000)
    audio_queue = queue.Queue(maxsize=40)
    print("Wake-word mode active. Say: Hey Lloyd")
    led.set("wake_word")
    with make_audio_stream(sd, audio_queue):
        while True:
            data = audio_queue.get()
            if recognizer.AcceptWaveform(data):
                phrase = json.loads(recognizer.Result()).get("text", "").lower()
            else:
                phrase = json.loads(recognizer.PartialResult()).get("partial", "").lower()
            normalized = re.sub(r"[^a-z ]", " ", phrase)
            normalized = " ".join(normalized.split())
            if re.search(r"\bhey\s+(lloyd|loyd|lord)\b", normalized):
                led.set("speaking")
                print("Wake word detected.")
                return


def capture_command(vosk, sd, led) -> str:
    """Capture one utterance, ending after silence or a 12-second limit."""
    recognizer = vosk.KaldiRecognizer(vosk, 16000)
    audio_queue = queue.Queue(maxsize=40)
    started = time.monotonic()
    last_voice = started
    heard_speech = False
    final_text = ""
    print("Listening for your request...")
    led.set("listening")
    with make_audio_stream(sd, audio_queue):
        while time.monotonic() - started < 12:
            try:
                data = audio_queue.get(timeout=0.5)
            except queue.Empty:
                if heard_speech and time.monotonic() - last_voice > 1.4:
                    break
                continue
            if rms_int16(data) > 260:
                heard_speech = True
                last_voice = time.monotonic()
            if recognizer.AcceptWaveform(data):
                text = json.loads(recognizer.Result()).get("text", "").strip()
                if text:
                    final_text = (final_text + " " + text).strip()
            else:
                partial = json.loads(recognizer.PartialResult()).get("partial", "").strip()
                if partial:
                    heard_speech = True
                    last_voice = time.monotonic()
    tail = json.loads(recognizer.FinalResult()).get("text", "").strip()
    return (final_text + " " + tail).strip()


def select_usb_microphone(sd):
    """Prefer a USB audio capture device; fall back to the configured system default."""
    configured = read_kv(Path("/etc/lloyd/audio.conf")).get("input_device", "auto")
    devices = sd.query_devices()
    if configured != "auto":
        return int(configured)
    # The SP 20 ML may be labelled by its model name rather than the word USB.
    preferred = ("sennheiser", "sp 20", "sp20", "usb")
    for index, device in enumerate(devices):
        name = device.get("name", "").lower()
        if device.get("max_input_channels", 0) > 0 and any(token in name for token in preferred):
            print(f"Selected USB microphone [{index}]: {device.get('name')}", flush=True)
            return index
    print("No named USB/Sennheiser input found; checking the system default input.", flush=True)
    default_input = sd.default.device[0]
    if default_input is None or int(default_input) < 0:
        raise RuntimeError("No microphone input device is available. Check the USB microphone and ALSA.")
    return int(default_input)


def capture_usb_request(vosk, sd, led) -> str:
    """Capture one request from the Pi-attached USB microphone, stopping after silence."""
    device = select_usb_microphone(sd)
    recognizer = vosk.KaldiRecognizer(vosk, 16000)
    audio_queue = queue.Queue(maxsize=40)
    started = time.monotonic()
    last_voice = started
    heard = False
    final_text = ""
    print(f"Listening on Raspberry Pi microphone: {sd.query_devices(device)['name']}")
    led.set("listening")

    def callback(indata, frames, time_info, status):
        if status:
            print(f"USB microphone: {status}", file=sys.stderr)
        try:
            audio_queue.put_nowait(bytes(len(indata)) if microphone_muted() else bytes(indata))
        except queue.Full:
            pass

    with sd.RawInputStream(device=device, samplerate=16000, blocksize=4000,
                           dtype="int16", channels=1, callback=callback):
        while time.monotonic() - started < 15:
            try:
                data = audio_queue.get(timeout=0.5)
            except queue.Empty:
                if heard and time.monotonic() - last_voice > 1.5:
                    break
                continue
            if rms_int16(data) > 260:
                heard = True
                last_voice = time.monotonic()
            if recognizer.AcceptWaveform(data):
                part = json.loads(recognizer.Result()).get("text", "").strip()
                if part:
                    final_text = (final_text + " " + part).strip()
            else:
                partial = json.loads(recognizer.PartialResult()).get("partial", "").strip()
                if partial:
                    heard = True
                    last_voice = time.monotonic()
    tail = json.loads(recognizer.FinalResult()).get("text", "").strip()
    return (final_text + " " + tail).strip()


def check_requirements():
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
        raise SystemExit(f"Missing voice dependency ({exc}). Install voice support first.")
    return sd, vosk


def main():
    parser = argparse.ArgumentParser(description="CGL+ Lloyd offline voice interface")
    parser.add_argument("--once", action="store_true", help="use push-to-talk once")
    parser.add_argument("--wake-word", action="store_true", help="always listen locally for Hey Lloyd")
    parser.add_argument("--dashboard-once", action="store_true", help="listen once on the Pi USB microphone, answer, and speak")
    args = parser.parse_args()
    sd, vosk = check_requirements()
    cfg = settings()
    model = vosk.Model(str(VOSK_MODEL))
    led = StatusLED()
    print(f"{cfg['name']} | CGL+ Lloyd | OFFLINE VOICE")
    try:
        if args.dashboard_once:
            print("VOICE_STATE:listening", flush=True)
            prompt = capture_usb_request(model, sd, led)
            if not prompt:
                led.set("error")
                print(json.dumps({"error": "No speech detected on the Raspberry Pi USB microphone."}))
                return 2
            print(f"You: {prompt}")
            led.set("thinking")
            print("VOICE_STATE:thinking", flush=True)
            answer = ask_lloyd(prompt, cfg)
            led.set("speaking")
            print("VOICE_STATE:speaking", flush=True)
            speak(answer)
            print(json.dumps({"text": prompt, "answer": answer}, ensure_ascii=False))
            led.set("idle")
        elif args.wake_word:
            while True:
                wake_detect(model, sd, led)
                speak("I'm listening.")
                prompt = capture_command(model, sd, led)
                if not prompt:
                    speak("I didn't catch that. Say Hey Lloyd to try again.")
                    led.set("idle")
                    continue
                print(f"You: {prompt}")
                if prompt.lower() in {"exit", "quit", "stop"}:
                    speak("Wake word mode stopped.")
                    break
                led.set("thinking")
                print("Lloyd is thinking...")
                answer = ask_lloyd(prompt, cfg)
                print(f"Lloyd: {answer}")
                led.set("speaking")
                speak(answer)
                led.set("idle")
        else:
            print("Push-to-talk mode. Press Enter to start; press Enter again to finish.")
            while True:
                input("\nPress Enter to talk (Ctrl+C to quit)...")
                audio_queue = queue.Queue()
                recognizer = vosk.KaldiRecognizer(model, 16000)
                finished = threading.Event()
                def callback(indata, frames, time_info, status):
                    if status:
                        print(f"Audio input: {status}", file=sys.stderr)
                    audio_queue.put(bytes(indata))
                print("Listening. Press Enter to finish.")
                led.set("listening")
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
                transcript = json.loads(recognizer.FinalResult()).get("text", "").strip()
                if not transcript:
                    print("I didn't catch that.")
                    led.set("idle")
                    continue
                print(f"You: {transcript}")
                led.set("thinking")
                answer = ask_lloyd(transcript, cfg)
                print(f"Lloyd: {answer}")
                led.set("speaking")
                speak(answer)
                led.set("idle")
    except KeyboardInterrupt:
        print("\nExiting voice mode.")
    finally:
        led.close()


if __name__ == "__main__":
    main()
