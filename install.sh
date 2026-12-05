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
MODEL_HF_URL="https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/resolve/main/SmolLM2-360M-Instruct-Q4_K_M.gguf"

if [[ $EUID -ne 0 ]]; then
  echo "Run with: curl -fsSL https://raw.githubusercontent.com/cgl-create/CL-Tech-Lloyd/main/install.sh -o /tmp/lloyd-install.sh && sudo bash /tmp/lloyd-install.sh"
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

echo "[1/6] Installing system dependencies..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ca-certificates curl git cmake build-essential python3 python3-venv python3-pip \
  libopenblas-dev libgomp1

echo "[2/6] Downloading Lloyd source..."
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/lloyd.tar.gz"
mkdir -p "$TMP/src"
tar -xzf "$TMP/lloyd.tar.gz" -C "$TMP/src" --strip-components=1
install -d "$APP_DIR"
cp -a "$TMP/src/." "$APP_DIR/"

echo "[3/6] Building llama.cpp for this device..."
if [[ ! -d "$LLAMA_DIR/.git" ]]; then
  git clone --depth 1 https://github.com/ggml-org/llama.cpp.git "$LLAMA_DIR"
fi
cmake -S "$LLAMA_DIR" -B "$LLAMA_DIR/build" \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DGGML_OPENMP=ON
cmake --build "$LLAMA_DIR/build" --config Release --parallel 1
install -m 0755 "$LLAMA_DIR/build/bin/llama-cli" /usr/local/bin/llama-cli

echo "[4/6] Installing Lloyd command and service account..."
install -m 0755 "$APP_DIR/bin/lloyd" /usr/local/bin/lloyd
install -d -o root -g root /etc/lloyd
if [[ ! -f /etc/lloyd/lloyd.conf ]]; then
  install -m 0644 "$APP_DIR/config/lloyd.conf" /etc/lloyd/lloyd.conf
fi

if ! id lloyd >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/lloyd --create-home --shell /usr/sbin/nologin lloyd
fi
install -d -o lloyd -g lloyd -m 0755 "$MODEL_DIR"
chown -R lloyd:lloyd /var/lib/lloyd

echo "[5/6] Installing offline model..."
if [[ ! -s "$MODEL_PATH" ]]; then
  if ! curl --fail --location --retry 2 "$MODEL_RELEASE_URL" -o "$TMP/lloyd-model.gguf"; then
    echo "Pinned GitHub Release asset unavailable; downloading the upstream GGUF from Hugging Face..."
    curl --fail --location --retry 2 "$MODEL_HF_URL" -o "$TMP/lloyd-model.gguf"
  fi
  test -s "$TMP/lloyd-model.gguf"
  echo "$MODEL_SHA256  $TMP/lloyd-model.gguf" | sha256sum --check --status || {
    echo "Model SHA-256 verification failed. Refusing to install an unverified model."
    exit 1
  }
  install -o lloyd -g lloyd -m 0644 "$TMP/lloyd-model.gguf" "$MODEL_PATH"
fi

echo "[6/6] Configuring startup services..."
install -m 0644 "$APP_DIR/systemd/lloyd.service" /etc/systemd/system/lloyd.service
install -m 0644 "$APP_DIR/systemd/lloyd-web.service" /etc/systemd/system/lloyd-web.service
systemctl daemon-reload
systemctl enable lloyd
systemctl restart lloyd || true
systemctl enable --now lloyd-web.service

echo
echo "CGL+ Lloyd installation finished."
echo "Run 'lloyd setup' to configure it, then 'lloyd' to chat."
echo "Model: $MODEL_PATH"
