#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with: sudo bash /opt/lloyd/voice/install-voice.sh"
  exit 1
fi

MODEL_DIR="/var/lib/lloyd/models"
VENV="/opt/lloyd/voice-venv"
VOSK_DIR="$MODEL_DIR/vosk-model-small-en-us-0.15"
URL="https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"

echo "[1/4] Installing audio and Python dependencies..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  espeak-ng libportaudio2 portaudio19-dev unzip python3-venv

echo "[2/4] Creating isolated voice environment..."
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install vosk sounddevice

echo "[3/4] Installing the offline English speech model..."
if [[ ! -d "$VOSK_DIR" ]]; then
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  curl -fL --retry 2 "$URL" -o "$TMP/vosk-model.zip"
  unzip -q "$TMP/vosk-model.zip" -d "$TMP"
  test -d "$TMP/vosk-model-small-en-us-0.15"
  install -d -o root -g lloyd -m 0750 "$MODEL_DIR"
  mv "$TMP/vosk-model-small-en-us-0.15" "$VOSK_DIR"
  chown -R root:lloyd "$VOSK_DIR"
  chmod -R g+rX "$VOSK_DIR"
fi

echo "[4/4] Checking voice components..."
"$VENV/bin/python" -c "import vosk, sounddevice; print('Vosk and sounddevice: ready')"
command -v espeak-ng
echo
echo "Voice support installed."
echo "Start with: lloyd voice"
