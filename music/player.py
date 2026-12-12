#!/usr/bin/env python3
"""CGL+ Lloyd local player: FFmpeg decodes audio and ALSA sends it to the SP 20."""
import signal
import subprocess
import sys

DECODER = [
    "ffmpeg", "-nostdin", "-v", "error", "-i",
]
OUTPUT = [
    "aplay", "-q", "-D", "plughw:1,0",
    "-f", "S16_LE", "-r", "44100", "-c", "2",
]

def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: player.py TRACK")
    track = sys.argv[1]
    decoder = None
    speaker = None

    def stop_children(_signum, _frame):
        for child in (speaker, decoder):
            if child is not None and child.poll() is None:
                child.terminate()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop_children)
    signal.signal(signal.SIGINT, stop_children)
    try:
        decoder = subprocess.Popen(
            DECODER + [track, "-f", "s16le", "-acodec", "pcm_s16le",
                       "-ar", "44100", "-ac", "2", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
        )
        speaker = subprocess.Popen(
            OUTPUT, stdin=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
        )
        while True:
            chunk = decoder.stdout.read(32768)
            if not chunk:
                break
            speaker.stdin.write(chunk)
        speaker.stdin.close()
        speaker_code = speaker.wait()
        decoder_code = decoder.wait()
        if decoder_code:
            detail = decoder.stderr.read().decode("utf-8", "replace")[-1000:]
            raise RuntimeError(detail or "FFmpeg could not decode this audio file.")
        if speaker_code:
            detail = speaker.stderr.read().decode("utf-8", "replace")[-1000:]
            raise RuntimeError(detail or "ALSA could not play audio through the Sennheiser SP 20.")
    finally:
        for child in (speaker, decoder):
            if child is not None and child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill()

if __name__ == "__main__":
    main()
