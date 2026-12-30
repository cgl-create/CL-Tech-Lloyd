#!/usr/bin/env bash
set -Eeuo pipefail

REPO="cgl-create/CL-Tech-Lloyd"
RELEASE_TAG="lloyd-model-v0.1"
MODEL_SHA256="57b0fb0c959cd67dc9d69fcf7aedc722685bede2d544aac4cf606e1d35f32749"
APP_DIR="/opt/lloyd"
MODEL_DIR="/var/lib/lloyd/models"
MODEL_PATH="$MODEL_DIR/lloyd-model.gguf"
LLAMA_DIR="/opt/lloyd/llama.cpp"
MODEL_RELEASE_URL="https://github.com/$REPO/releases/download/$RELEASE_TAG/lloyd-model.gguf"

if [[ $EUID -ne 0 ]]; then
  echo "Run with: curl -fsSL https://lloyd.crazygamelabs.co.uk/install.sh -o /tmp/lloyd-install.sh && sudo bash /tmp/lloyd-install.sh"
  exit 1
fi

. /etc/os-release
if [[ "$ID" != "raspbian" && "$ID" != "debian" && "$ID" != "ubuntu" ]]; then
  echo "Lloyd currently targets Raspberry Pi OS / Debian / Ubuntu."
  exit 1
fi

ARCH="$(dpkg --print-architecture)"
if [[ "$ARCH" != "armhf" && "$ARCH" != "arm64" && "$ARCH" != "amd64" ]]; then
  echo "Unsupported architecture: $ARCH"
  exit 1
fi

echo "[1/7] Installing system dependencies..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ca-certificates curl git cmake build-essential python3 python3-venv python3-pip \
  libopenblas-dev libgomp1 ffmpeg nginx avahi-daemon

echo "[2/7] Downloading Lloyd source..."
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fL --retry 2 "https://github.com/$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/lloyd.tar.gz"
mkdir -p "$TMP/src"
tar -xzf "$TMP/lloyd.tar.gz" -C "$TMP/src" --strip-components=1
install -d "$APP_DIR"
cp -a "$TMP/src/." "$APP_DIR/"

echo "[3/7] Building llama.cpp for this device..."
if [[ ! -d "$LLAMA_DIR/.git" ]]; then
  git clone --depth 1 https://github.com/ggml-org/llama.cpp.git "$LLAMA_DIR"
fi
cmake -S "$LLAMA_DIR" -B "$LLAMA_DIR/build" \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DGGML_OPENMP=ON
cmake --build "$LLAMA_DIR/build" --config Release --parallel 1
install -m 0755 "$LLAMA_DIR/build/bin/llama-cli" /usr/local/bin/llama-cli

echo "[4/7] Creating Lloyd account and installing the local model..."
if ! id lloyd >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/lloyd --create-home --shell /usr/sbin/nologin lloyd
fi
install -d -o lloyd -g lloyd -m 0755 "$MODEL_DIR" /var/lib/lloyd/music /var/lib/lloyd/tts
install -d -o root -g root /etc/lloyd
if [[ ! -f /etc/lloyd/lloyd.conf ]]; then
  install -m 0644 "$APP_DIR/config/lloyd.conf" /etc/lloyd/lloyd.conf
fi
install -m 0755 "$APP_DIR/bin/lloyd" /usr/local/bin/lloyd
if [[ ! -s "$MODEL_PATH" ]]; then
  curl --fail --location --retry 2 "$MODEL_RELEASE_URL" -o "$TMP/lloyd-model.gguf"
  echo "$MODEL_SHA256  $TMP/lloyd-model.gguf" | sha256sum --check --status || {
    echo "Model SHA-256 verification failed. Refusing to install an unverified model."
    exit 1
  }
  install -o lloyd -g lloyd -m 0644 "$TMP/lloyd-model.gguf" "$MODEL_PATH"
fi

echo "[5/7] Installing Piper voice and speech recognition..."
bash "$APP_DIR/voice/install-voice.sh"

echo "[6/7] Configuring services and hostname-only dashboard URL..."
install -m 0644 "$APP_DIR/systemd/lloyd.service" /etc/systemd/system/lloyd.service
install -m 0644 "$APP_DIR/systemd/lloyd-web.service" /etc/systemd/system/lloyd-web.service
install -m 0644 "$APP_DIR/systemd/lloyd-voice.service" /etc/systemd/system/lloyd-voice.service
install -m 0644 "$APP_DIR/systemd/lloyd-buttons.service" /etc/systemd/system/lloyd-buttons.service
install -m 0644 "$APP_DIR/config/lloyd-nginx.conf" /etc/nginx/sites-available/lloyd
ln -sfn /etc/nginx/sites-available/lloyd /etc/nginx/sites-enabled/lloyd
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl daemon-reload
systemctl enable avahi-daemon nginx lloyd lloyd-web.service lloyd-voice.service lloyd-buttons.service
systemctl restart avahi-daemon nginx
systemctl restart lloyd-web.service
systemctl restart lloyd-voice.service
systemctl restart lloyd-buttons.service
systemctl restart lloyd || true

echo "[7/7] Preparing music library..."
chown -R lloyd:lloyd /var/lib/lloyd
chmod 0755 /var/lib/lloyd/music

echo
echo "CGL+ Lloyd installation finished."
echo "Dashboard: http://cgl-labz.local"
echo "Music files: /var/lib/lloyd/music"
echo "Piper voice: en_GB-northern_english_male-medium"
echo "Run 'lloyd setup' to configure the assistant, then 'lloyd' to chat."
echo "To configure the standalone Wi-Fi AP: sudo bash /opt/lloyd/network/setup-ap.sh"
