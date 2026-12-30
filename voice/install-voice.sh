#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with: sudo bash /opt/lloyd/voice/install-voice.sh"
  exit 1
fi

MODEL_DIR="/var/lib/lloyd/models"
VOSK_DIR="$MODEL_DIR/vosk-model-small-en-us-0.15"
TTS_DIR="/var/lib/lloyd/tts"
PIPER_VENV="/opt/lloyd/piper-venv"
VOICE_NAME="en_GB-northern_english_male-medium"
VOICE_URL="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/northern_english_male/medium/en_GB-northern_english_male-medium.onnx"
VOICE_JSON_URL="${VOICE_URL}.json"
VOSK_URL="https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"

echo "[1/5] Installing lean audio dependencies..."
apt-get install -y --no-install-recommends libportaudio2 portaudio19-dev alsa-utils ffmpeg unzip python3-venv python3-gpiozero python3-lgpio

echo "[2/5] Installing Vosk and Piper..."
python3 -m venv --system-site-packages "$PIPER_VENV"
"$PIPER_VENV/bin/pip" install --disable-pip-version-check piper-tts vosk sounddevice
# Keep compatibility with the dashboard's existing voice worker path.
ln -sfn "$PIPER_VENV" /opt/lloyd/voice-venv
install -d -o root -g lloyd -m 0750 "$MODEL_DIR" "$TTS_DIR"

echo "[3/5] Downloading offline speech models..."
if [[ ! -d "$VOSK_DIR" ]]; then
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  curl -fL --retry 2 "$VOSK_URL" -o "$TMP/vosk.zip"
  unzip -q "$TMP/vosk.zip" -d "$TMP"
  test -d "$TMP/vosk-model-small-en-us-0.15"
  mv "$TMP/vosk-model-small-en-us-0.15" "$VOSK_DIR"
fi
if [[ ! -s "$TTS_DIR/$VOICE_NAME.onnx" ]]; then
  curl -fL --retry 2 "$VOICE_URL" -o "$TTS_DIR/$VOICE_NAME.onnx"
fi
if [[ ! -s "$TTS_DIR/$VOICE_NAME.onnx.json" ]]; then
  curl -fL --retry 2 "$VOICE_JSON_URL" -o "$TTS_DIR/$VOICE_NAME.onnx.json"
fi
chown -R root:lloyd "$VOSK_DIR" "$TTS_DIR"
chmod -R g+rX "$VOSK_DIR" "$TTS_DIR"

echo "[4/5] Applying Piper-only speech patch..."
python3 /opt/lloyd/patches/enable-piper.py
usermod -aG audio lloyd
if getent group gpio >/dev/null 2>&1; then usermod -aG gpio lloyd; fi

echo "[5/5] Verifying voice components..."
"$PIPER_VENV/bin/python" -c "import piper, vosk, sounddevice; print('Piper, Vosk and sounddevice: ready')"
test -s "$TTS_DIR/$VOICE_NAME.onnx"
test -s "$TTS_DIR/$VOICE_NAME.onnx.json"

echo "Voice support installed. Piper is the only TTS engine; no eSpeak fallback."
