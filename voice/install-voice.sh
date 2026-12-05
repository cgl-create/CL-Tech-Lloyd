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

echo "[1/5] Installing audio, GPIO and Python dependencies..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  espeak-ng libportaudio2 portaudio19-dev alsa-utils unzip python3-venv \
  python3-gpiozero python3-lgpio

echo "[2/5] Creating isolated voice environment..."
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install vosk sounddevice

echo "[3/5] Installing the offline English speech model..."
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

echo "[4/5] Configuring optional RGB LED (disabled until wiring is verified)..."
install -d -m 0755 /etc/lloyd
if [[ ! -f /etc/lloyd/led.conf ]]; then
  cat > /etc/lloyd/led.conf <<'EOF'
# Enable only after confirming a common-cathode RGB LED and wiring.
enabled=false
common=cathode
red_gpio=17
green_gpio=27
blue_gpio=22
EOF
  chmod 0644 /etc/lloyd/led.conf
fi
if getent group audio >/dev/null && id lloyd >/dev/null 2>&1; then
  usermod -aG audio lloyd
fi

echo "[5/5] Checking voice components..."
"$VENV/bin/python" -c "import vosk, sounddevice, gpiozero; print('Vosk, sounddevice and gpiozero: ready')"
command -v espeak-ng

echo
echo "Voice support installed."
echo "Push-to-talk: lloyd voice"
echo "Wake word:     sudo systemctl enable --now lloyd-wakeword.service"
echo "Stop wakeword: sudo systemctl disable --now lloyd-wakeword.service"
