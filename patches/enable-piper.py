#!/usr/bin/env python3
"""Replace Lloyd's legacy eSpeak function with mandatory offline Piper TTS."""
from pathlib import Path
import re

path = Path("/opt/lloyd/voice/voice.py")
source = path.read_text()
replacement = '''def speak(text: str):
    """Speak with the installed Piper voice; never silently fall back to eSpeak."""
    if not text.strip():
        return
    import tempfile
    model = Path("/var/lib/lloyd/tts/en_GB-northern_english_male-medium.onnx")
    piper = Path("/opt/lloyd/piper-venv/bin/piper")
    if not piper.is_file() or not model.is_file():
        raise RuntimeError("Piper or the Lloyd voice model is missing. Re-run install-voice.sh.")
    with tempfile.NamedTemporaryFile(prefix="lloyd-", suffix=".wav", delete=False) as wav:
        output = Path(wav.name)
    try:
        subprocess.run(
            [str(piper), "--model", str(model), "--output_file", str(output)],
            input=text, text=True, check=True, capture_output=True,
            timeout=90
        )
        subprocess.run(
            ["aplay", "-q", "-D", "plughw:1,0", str(output)],
            check=True, timeout=120
        )
    finally:
        output.unlink(missing_ok=True)


'''
pattern = r"def speak\(text: str\):\n(?:    .*\n|\n)*?(?=def ask_lloyd\()"
updated, count = re.subn(pattern, replacement, source, count=1)
if count != 1:
    raise SystemExit("Could not safely locate the existing speak() function; no changes made.")
path.write_text(updated)
print("Piper-only TTS enabled in voice.py")
