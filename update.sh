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

echo "[2/4] Installing ALSA mixer support and updating Lloyd files..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends alsa-utils python3-lgpio ffmpeg
install -m 0755 "$TMP/src/bin/lloyd" /usr/local/bin/lloyd
install -d -o root -g root "$APP_DIR/web"
cp -a "$TMP/src/web/." "$APP_DIR/web/"
chown -R root:root "$APP_DIR/web"

if [[ -d "$TMP/src/voice" ]]; then
  install -d -o root -g root "$APP_DIR/voice"
  cp -a "$TMP/src/voice/." "$APP_DIR/voice/"
  chown -R root:root "$APP_DIR/voice"
fi
if [[ -f "$TMP/src/music/player.py" ]]; then
  install -d -o root -g root "$APP_DIR/music"
  install -o root -g root -m 0755 "$TMP/src/music/player.py" "$APP_DIR/music/player.py"
else
  echo "ERROR: music/player.py is missing from the downloaded repository archive."
  exit 1
fi
chown -R root:root "$APP_DIR/music"
install -d -o lloyd -g lloyd -m 0775 /var/lib/lloyd/music
if [[ -d /home/nik/Music ]]; then
  find /home/nik/Music -maxdepth 1 -type f \( -iname '*.mp3' -o -iname '*.wav' -o -iname '*.flac' -o -iname '*.ogg' -o -iname '*.m4a' \) -exec cp -n -t /var/lib/lloyd/music {} +
  chown -R lloyd:lloyd /var/lib/lloyd/music
fi
if [[ ! -f /var/lib/lloyd/speaker-volume ]]; then
  echo 70 > /var/lib/lloyd/speaker-volume
fi
amixer -q -c 1 sset PCM "$(cat /var/lib/lloyd/speaker-volume)%" 2>/dev/null || true
if [[ -d "$TMP/src/hardware" ]]; then
  install -d -o root -g root "$APP_DIR/hardware"
  cp -a "$TMP/src/hardware/." "$APP_DIR/hardware/"
  chown -R root:root "$APP_DIR/hardware"
fi

echo "[3/4] Installing dashboard and optional wake-word services..."
install -m 0644 "$TMP/src/systemd/lloyd-web.service" /etc/systemd/system/lloyd-web.service
install -m 0644 "$TMP/src/systemd/lloyd-buttons.service" /etc/systemd/system/lloyd-buttons.service
if [[ -f "$TMP/src/systemd/lloyd-wakeword.service" ]]; then
  install -m 0644 "$TMP/src/systemd/lloyd-wakeword.service" /etc/systemd/system/lloyd-wakeword.service
fi
systemctl daemon-reload
systemctl enable --now lloyd-web.service
systemctl restart lloyd-web.service
systemctl enable --now lloyd-buttons.service
systemctl restart lloyd-buttons.service
# Reload the optional wake-word daemon so it picks up the updated voice code.
if systemctl is-active --quiet lloyd-wakeword.service; then
  systemctl restart lloyd-wakeword.service
fi

echo "[4/4] Checking service..."
systemctl --no-pager --full status lloyd-web.service || true
IP="$(hostname -I | awk '{print $1}')"
echo
echo "Music runtime check:"
test -s "$APP_DIR/music/player.py" && echo "  player.py: installed" || { echo "  player.py: MISSING"; exit 1; }
command -v ffmpeg >/dev/null && echo "  ffmpeg: installed" || { echo "  ffmpeg: MISSING"; exit 1; }
command -v aplay >/dev/null && echo "  aplay: installed" || { echo "  aplay: MISSING"; exit 1; }
echo "Update complete. Existing model and llama.cpp build were left untouched."
echo "Install voice dependencies with: sudo bash /opt/lloyd/voice/install-voice.sh"
echo "Enable wake word with: lloyd wake"
echo "Dashboard: http://$IP:2674/"
echo "Device finder: http://$IP:2674/my-device.html"
