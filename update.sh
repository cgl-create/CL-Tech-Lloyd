#!/usr/bin/env bash
set -Eeuo pipefail
REPO="cgl-create/CL-Tech-Lloyd"
APP_DIR="/opt/lloyd"
if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo bash update.sh"
  exit 1
fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "[1/4] Downloading latest Lloyd source (model is not downloaded)..."
curl -fL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/lloyd.tar.gz"
mkdir "$TMP/src"
tar -xzf "$TMP/lloyd.tar.gz" -C "$TMP/src" --strip-components=1
echo "[2/4] Updating Lloyd command and web interface..."
install -m 0755 "$TMP/src/bin/lloyd" /usr/local/bin/lloyd
install -d -o root -g root "$APP_DIR/web"
cp -a "$TMP/src/web/." "$APP_DIR/web/"
chown -R root:root "$APP_DIR/web"
if [[ -f "$TMP/src/voice/voice.py" ]]; then
  install -d -o root -g root "$APP_DIR/voice"
  cp -a "$TMP/src/voice/." "$APP_DIR/voice/"
fi
echo "[3/4] Installing and enabling dashboard service..."
install -m 0644 "$TMP/src/systemd/lloyd-web.service" /etc/systemd/system/lloyd-web.service\nif [[ -f "$TMP/src/systemd/lloyd-wakeword.service" ]]; then\n  install -m 0644 "$TMP/src/systemd/lloyd-wakeword.service" /etc/systemd/system/lloyd-wakeword.service\nfi
systemctl daemon-reload
systemctl enable --now lloyd-web.service
echo "[4/4] Checking service..."
systemctl --no-pager --full status lloyd-web.service || true
IP="$(hostname -I | awk '{print $1}')"
echo
echo "Update complete. Existing model and llama.cpp build were left untouched."\necho "Install voice dependencies with: sudo bash /opt/lloyd/voice/install-voice.sh"\necho "Enable wake word with: lloyd wake"
echo "Dashboard: http://$IP:2674/"
echo "Network finder: http://$IP:2674/finder"
