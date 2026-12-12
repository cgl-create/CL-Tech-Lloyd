#!/usr/bin/env python3
"""CGL+ Lloyd local audio output engine. ffmpeg decodes; sounddevice outputs PCM."""
import subprocess
import sys
import signal
import sounddevice as sd

def main():
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    if len(sys.argv) != 2:
        raise SystemExit("Usage: player.py TRACK")
    track = sys.argv[1]
    devices = sd.query_devices()
    matches = [i for i, d in enumerate(devices) if "sennheiser" in d["name"].lower() and d["max_output_channels"] >= 2]
    if not matches:
        matches = [i for i, d in enumerate(devices) if d["max_output_channels"] >= 2 and "USB" in d["name"]]
    if not matches:
        raise SystemExit("Sennheiser SP 20 output device was not found.")
    device = matches[0]
    decoder = subprocess.Popen([
        "ffmpeg", "-nostdin", "-v", "error", "-i", track,
        "-f", "s16le", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", "pipe:1"
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    try:
        with sd.RawOutputStream(device=device, samplerate=44100, channels=2, dtype="int16", blocksize=2048) as output:
            while True:
                chunk = decoder.stdout.read(16384)
                if not chunk:
                    break
                output.write(chunk)
        code = decoder.wait()
        if code:
            detail = decoder.stderr.read().decode("utf-8", "replace")[-800:]
            raise RuntimeError(detail or "Audio decoding failed.")
    finally:
        if decoder.poll() is None:
            decoder.terminate()
            try:
                decoder.wait(timeout=2)
            except subprocess.TimeoutExpired:
                decoder.kill()

if __name__ == "__main__":
    main()
