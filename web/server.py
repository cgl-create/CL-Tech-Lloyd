#!/usr/bin/env python3
"""CGL+ Lloyd LAN dashboard and discovery service. Python standard library only."""
import concurrent.futures
import ipaddress
import json
import os
import socket
import subprocess
import signal
import time
import urllib.parse

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path("/opt/lloyd/web")
DATA = Path("/var/lib/lloyd")
CONFIG = DATA / "lloyd.conf"
MODEL = DATA / "models/lloyd-model.gguf"
LLAMA = "/usr/local/bin/llama-cli"
PORT = 2674
LOCK = threading.Lock()
VOICE_LOCK = threading.Lock()
VOICE_STATE = {"state": "idle", "text": "", "answer": "", "error": ""}
VOICE_PROCESS = None
MIC_MUTED = Path('/var/lib/lloyd/mic-muted').is_file() and Path('/var/lib/lloyd/mic-muted').read_text().strip() == '1'
VOICE_VOLUME = 70
REPEAT_PROCESS = None
BUTTON_HELD = DATA / "button-held"
BUTTON_RELEASED = DATA / "button-released"
BUTTON_TRIGGER = DATA / "button-trigger"
LED_STATE = DATA / "led-state"
VOLUME_FILE = DATA / "speaker-volume"
VOICE_STATUS = DATA / "voice-status.json"
GPIO_STATUS = DATA / "gpio-status.json"
MUSIC_DIR = DATA / "music"
MUSIC_STATUS = DATA / "music-status.json"
MUSIC_PLAYER = Path("/opt/lloyd/music/player.py")
MUSIC_PYTHON = Path("/usr/bin/python3")
MUSIC_PROCESS = None
MUSIC_LOCK = threading.Lock()
MAX_MUSIC_UPLOAD = 100 * 1024 * 1024
PORTAL_FAILURES = {}

def current_volume():
    try:
        return max(0, min(100, int(VOLUME_FILE.read_text().strip())))
    except (OSError, ValueError):
        return 70

def current_muted():
    try:
        return MIC_MUTED_FILE.read_text().strip() == "1"
    except OSError:
        return False

MIC_MUTED_FILE = DATA / "mic-muted"

def voice_worker():
    global VOICE_PROCESS
    python = "/opt/lloyd/voice-venv/bin/python"
    script = "/opt/lloyd/voice/voice.py"
    with VOICE_LOCK:
        VOICE_STATE.update({"state": "listening", "text": "", "answer": "", "error": ""})
    try:
        if not os.path.isfile(python) or not os.path.isfile(script):
            raise RuntimeError("Install Lloyd offline voice support first.")
        proc = subprocess.Popen([python, script, "--dashboard-once"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, bufsize=1)
        with VOICE_LOCK:
            VOICE_PROCESS = proc
        output = []
        for line in proc.stdout:
            line = line.rstrip()
            if line.startswith("VOICE_STATE:"):
                state = line.split(":", 1)[1].strip()
                if state in ("listening", "thinking", "speaking"):
                    with VOICE_LOCK:
                        VOICE_STATE["state"] = state
            else:
                output.append(line)
        stderr = proc.stderr.read()
        return_code = proc.wait(timeout=10)
        payload = None
        for line in reversed(output):
            try:
                candidate = json.loads(line)
                if "text" in candidate or "error" in candidate:
                    payload = candidate
                    break
            except json.JSONDecodeError:
                continue
        if return_code != 0 or not payload or payload.get("error"):
            raise RuntimeError((payload or {}).get("error") or stderr[-1200:] or "Pi microphone voice task failed.")
        with VOICE_LOCK:
            VOICE_STATE.update({"state": "done", "text": payload.get("text", ""),
                                "answer": payload.get("answer", ""), "error": ""})
    except Exception as exc:
        with VOICE_LOCK:
            VOICE_STATE.update({"state": "error", "error": str(exc)})
    finally:
        BUTTON_HELD.unlink(missing_ok=True)
        BUTTON_RELEASED.unlink(missing_ok=True)
        with VOICE_LOCK:
            VOICE_PROCESS = None

def read_config():
    values = {"name": "Lloyd", "threads": "3", "context": "512", "max_tokens": "160"}
    for path in (Path("/etc/lloyd/lloyd.conf"), CONFIG):
        try:
            for line in path.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    if k in values:
                        values[k] = v.strip()
        except OSError:
            pass
    return values

def status():
    cfg = read_config()
    try:
        mem = next(x.split(":", 1)[1].strip() for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable:"))
    except Exception:
        mem = "Unknown"
    wake_word = subprocess.run(["systemctl", "is-active", "--quiet", "lloyd-voice.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    try:
        assistant_state = LED_STATE.read_text().strip()
    except OSError:
        assistant_state = "idle"
    try:
        gpio = json.loads(GPIO_STATUS.read_text())
        gpio_online = gpio.get("service") == "ready" and time.time() - float(gpio.get("updated_at", 0)) < 3
    except (OSError, ValueError, json.JSONDecodeError):
        gpio = {}
        gpio_online = False
    return {
        "name": cfg["name"], "model": MODEL.is_file(),
        "runtime": os.access(LLAMA, os.X_OK), "memory_available": mem,
        "port": PORT, "wake_word": wake_word,
        "assistant_state": assistant_state,
        "action_held": BUTTON_HELD.exists(),
        "muted": current_muted(), "volume": current_volume(),
        "controls_source": "shared-hardware-state",
        "gpio_online": gpio_online,
        "gpio_pins": gpio.get("pins", {}),
        "led_enabled": bool(gpio.get("led_enabled", False)),
        "led_reason": gpio.get("led_reason", "GPIO controller has not reported status."),
        "gpio_error": gpio.get("error", "")
    }

def local_network():
    # Determine the LAN-facing IPv4 address without sending traffic.
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        local_ip = s.getsockname()[0]
    finally:
        s.close()
    ip = ipaddress.ip_address(local_ip)
    if ip.is_loopback or ip.is_link_local:
        raise RuntimeError("Could not determine a LAN IPv4 address.")
    # Most home LANs use /24. Restrict discovery to this local /24.
    return ipaddress.ip_network(f"{local_ip}/24", strict=False)

class Handler(BaseHTTPRequestHandler):
    server_version = "LloydLAN/1.0"

    def log_message(self, fmt, *args):
        print("[LloydWeb] " + fmt % args)

    def send_json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, name, content_type):
        path = ROOT / name
        try:
            body = path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = min(int(self.headers.get("Content-Length", "0")), 8192)
        return json.loads(self.rfile.read(length) or b"{}")

    def read_raw(self, limit):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > limit:
            raise ValueError("Audio payload must be between 1 byte and the configured limit.")
        return self.rfile.read(length)

    def portal_authenticated(self):
        try:
            from http.cookies import SimpleCookie
            cookie = SimpleCookie()
            cookie.load(self.headers.get("Cookie", ""))
            token = cookie.get("lloyd_session")
            if not token:
                return False
            value = token.value
            payload, signature = value.rsplit(".", 1)
            secret = Path("/etc/lloyd/portal.secret").read_bytes()
            expected = __import__("hmac").new(secret, payload.encode(), __import__("hashlib").sha256).hexdigest()
            if not __import__("hmac").compare_digest(signature, expected):
                return False
            expiry_text, nonce = payload.split(".", 1)
            return int(expiry_text) > int(time.time()) and len(nonce) >= 16
        except Exception:
            return False

    def portal_login(self, data):
        import hashlib, hmac
        ip = self.client_address[0]
        now = time.time()
        recent = [stamp for stamp in PORTAL_FAILURES.get(ip, []) if now - stamp < 900]
        if len(recent) >= 5:
            PORTAL_FAILURES[ip] = recent
            return False
        username = str(data.get("username", ""))
        password = str(data.get("password", ""))
        valid = False
        if username == "LloyD" and len(password) <= 256:
            try:
                stored = Path("/etc/lloyd/portal-password.hash").read_text().strip().split("$")
                algorithm, rounds, salt, expected = stored
                if algorithm == "pbkdf2_sha256":
                    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds)).hex()
                    valid = hmac.compare_digest(actual, expected)
            except Exception:
                valid = False
        if valid:
            PORTAL_FAILURES.pop(ip, None)
            return True
        recent.append(now)
        PORTAL_FAILURES[ip] = recent
        return False

    def do_GET(self):
        global MUSIC_PROCESS
        path = urlparse(self.path).path
        if path == "/portal":
            return self.send_file("portal.html", "text/html; charset=utf-8")
        if path in ("/generate_204", "/gen_204", "/hotspot-detect.html",
                    "/library/test/success.html", "/connecttest.txt", "/ncsi.txt", "/success.txt"):
            self.send_response(302)
            self.send_header("Location", "/portal")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if not self.portal_authenticated():
            if path.startswith("/api/"):
                return self.send_json({"error": "Login required.", "login": "/portal"}, 401)
            self.send_response(302)
            self.send_header("Location", "/portal?next=" + urllib.parse.quote(self.path, safe=""))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path in ("/", "/index.html"):
            return self.send_file("dashboard.html", "text/html; charset=utf-8")
        if path in ("/finder", "/my-device.html"):
            return self.send_file("finder.html", "text/html; charset=utf-8")
        if path == "/api/voice/status":
            with VOICE_LOCK:
                snapshot = dict(VOICE_STATE)
            try:
                physical_state = LED_STATE.read_text().strip()
            except OSError:
                physical_state = "idle"
            wake_active = subprocess.run(
                ["systemctl", "is-active", "--quiet", "lloyd-wakeword.service"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode == 0
            try:
                published = json.loads(VOICE_STATUS.read_text())
                for key in ("text", "answer", "error"):
                    if published.get(key):
                        snapshot[key] = published[key]
            except (OSError, json.JSONDecodeError):
                pass
            if (wake_active and physical_state == "wake_word") or physical_state in ("listening", "thinking", "speaking", "error"):
                snapshot["state"] = physical_state
            snapshot["action_held"] = BUTTON_HELD.exists()
            snapshot["muted"] = current_muted()
            snapshot["volume"] = current_volume()
            snapshot["source"] = "physical-button" if (wake_active or physical_state != "idle") else "dashboard"
            return self.send_json(snapshot)
        if path == "/api/music/library":
            MUSIC_DIR.mkdir(parents=True, exist_ok=True)
            tracks = []
            for item in sorted(MUSIC_DIR.iterdir(), key=lambda p: p.name.lower()):
                if item.is_file() and item.suffix.lower() in (".mp3", ".wav", ".flac", ".ogg", ".m4a"):
                    tracks.append({"name": item.name, "size": item.stat().st_size})
            return self.send_json({"tracks": tracks})
        if path == "/api/music/status":
            try:
                state = json.loads(MUSIC_STATUS.read_text())
            except (OSError, json.JSONDecodeError):
                state = {"state": "stopped", "track": ""}
            with MUSIC_LOCK:
                if MUSIC_PROCESS is not None and MUSIC_PROCESS.poll() is not None:
                    state = {"state": "stopped", "track": ""}
                    MUSIC_STATUS.write_text(json.dumps(state))
                    MUSIC_PROCESS = None
            return self.send_json(state)
        if path == "/api/health":
            return self.send_json({"service": "CGL+ Lloyd", "port": PORT, "ok": True})
        if path == "/api/status":
            return self.send_json(status())
        if path == "/api/config":
            return self.send_json(read_config())
        if path == "/api/discover":
            try:
                network = local_network()
                hosts = [str(x) for x in network.hosts() if str(x) != self.server.local_ip]
                found = [{"ip": self.server.local_ip, "url": f"http://{self.server.local_ip}:{PORT}"}]
                def probe(host):
                    try:
                        with socket.create_connection((host, PORT), timeout=0.22) as conn:
                            req = f"GET /api/health HTTP/1.0\r\nHost: {host}\r\n\r\n".encode()
                            conn.sendall(req)
                            data = conn.recv(2048).decode("utf-8", "ignore")
                            if "CGL+ Lloyd" in data and '"ok": true' in data:
                                return {"ip": host, "url": f"http://{host}:{PORT}"}
                    except OSError:
                        return None
                with concurrent.futures.ThreadPoolExecutor(max_workers=64) as pool:
                    for item in pool.map(probe, hosts):
                        if item:
                            found.append(item)
                return self.send_json({"network": str(network), "devices": found})
            except Exception as exc:
                return self.send_json({"error": str(exc), "devices": []}, 500)
        self.send_error(404)

    def do_POST(self):
        path = urlparse(self.path).path
        data = {}
        if path == "/api/portal/login":
            try:
                data = self.read_body()
            except Exception:
                return self.send_json({"error": "Invalid login request."}, 400)
            if not self.portal_login(data):
                return self.send_json({"error": "Incorrect username or password."}, 401)
            import secrets, hmac, hashlib
            expiry = int(time.time()) + 43200
            payload = str(expiry) + "." + secrets.token_urlsafe(18)
            secret = Path("/etc/lloyd/portal.secret").read_bytes()
            signature = hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()
            token = payload + "." + signature
            body = json.dumps({"authenticated": True, "expires_in": 43200}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", "lloyd_session=" + token + "; Max-Age=43200; Path=/; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/portal/logout":
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            body = b'{"logged_out":true}'
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Set-Cookie", "lloyd_session=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body)
            return
        if not self.portal_authenticated():
            return self.send_json({"error": "Login required.", "login": "/portal"}, 401)
        if path in ("/api/voice/repeat", "/api/voice/action", "/api/voice/audio"):
            try:
                data = self.read_body()
            except Exception:
                return self.send_json({"error": "Invalid JSON request."}, 400)
        if path == "/api/music/upload":
            filename = urllib.parse.unquote(urlparse(self.path).query.removeprefix("filename="))
            filename = Path(filename).name
            if not filename or Path(filename).suffix.lower() not in (".mp3", ".wav", ".flac", ".ogg", ".m4a"):
                return self.send_json({"error": "Upload an MP3, WAV, FLAC, OGG or M4A audio file."}, 400)
            try:
                raw = self.read_raw(MAX_MUSIC_UPLOAD)
                MUSIC_DIR.mkdir(parents=True, exist_ok=True)
                target = MUSIC_DIR / filename
                if target.exists():
                    stem, suffix = target.stem, target.suffix
                    n = 2
                    while (MUSIC_DIR / f"{stem} ({n}){suffix}").exists():
                        n += 1
                    target = MUSIC_DIR / f"{stem} ({n}){suffix}"
                temp = target.with_suffix(target.suffix + ".upload")
                temp.write_bytes(raw)
                os.chmod(temp, 0o664)
                os.replace(temp, target)
                return self.send_json({"uploaded": target.name, "size": target.stat().st_size})
            except ValueError as exc:
                return self.send_json({"error": str(exc)}, 413)
            except OSError as exc:
                return self.send_json({"error": str(exc)}, 500)
        if path == "/api/music/control":
            global MUSIC_PROCESS
            try:
                data = self.read_body()
            except Exception:
                return self.send_json({"error": "Invalid JSON request."}, 400)
            action = str(data.get("action", ""))
            with MUSIC_LOCK:
                if action == "play":
                    filename = Path(str(data.get("track", ""))).name
                    track = MUSIC_DIR / filename
                    if not track.is_file() or track.suffix.lower() not in (".mp3", ".wav", ".flac", ".ogg", ".m4a"):
                        return self.send_json({"error": "Choose a track from the music library."}, 400)
                    if MUSIC_PROCESS is not None and MUSIC_PROCESS.poll() is None:
                        MUSIC_PROCESS.terminate()
                        try:
                            MUSIC_PROCESS.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            MUSIC_PROCESS.kill()
                    if not MUSIC_PLAYER.is_file():
                        return self.send_json({"error": "Music player file is missing at /opt/lloyd/music/player.py. Run the Lloyd updater again."}, 503)
                    if not MUSIC_PYTHON.is_file():
                        return self.send_json({"error": "System Python is missing."}, 503)
                    if not __import__("shutil").which("ffmpeg") or not __import__("shutil").which("aplay"):
                        return self.send_json({"error": "Music audio tools are missing. Run the Lloyd updater to install ffmpeg and alsa-utils."}, 503)
                    MUSIC_PROCESS = subprocess.Popen([str(MUSIC_PYTHON), str(MUSIC_PLAYER), str(track)])
                    MUSIC_STATUS.write_text(json.dumps({"state": "playing", "track": filename, "pid": MUSIC_PROCESS.pid}))
                    return self.send_json({"state": "playing", "track": filename})
                if action in ("pause", "resume", "stop"):
                    if MUSIC_PROCESS is None or MUSIC_PROCESS.poll() is not None:
                        return self.send_json({"error": "Nothing is currently playing."}, 409)
                    if action == "pause":
                        MUSIC_PROCESS.send_signal(signal.SIGSTOP)
                        state = "paused"
                    elif action == "resume":
                        MUSIC_PROCESS.send_signal(signal.SIGCONT)
                        state = "playing"
                    else:
                        MUSIC_PROCESS.terminate()
                        state = "stopped"
                    previous = {}
                    try:
                        previous = json.loads(MUSIC_STATUS.read_text())
                    except (OSError, json.JSONDecodeError):
                        pass
                    previous.update({"state": state})
                    MUSIC_STATUS.write_text(json.dumps(previous))
                    if action == "stop":
                        MUSIC_PROCESS = None
                    return self.send_json(previous)
            return self.send_json({"error": "Unknown music action."}, 400)
        if path == "/api/voice/repeat":
            global REPEAT_PROCESS
            if data.get("action") == "stop":
                if REPEAT_PROCESS and REPEAT_PROCESS.poll() is None:
                    REPEAT_PROCESS.terminate()
                return self.send_json({"stopped": True})
            answer = VOICE_STATE.get("answer", "")
            if not answer:
                return self.send_json({"error": "There is no previous Lloyd reply to repeat."}, 409)
            try:
                if REPEAT_PROCESS and REPEAT_PROCESS.poll() is None:
                    REPEAT_PROCESS.terminate()
                REPEAT_PROCESS = subprocess.Popen(["espeak-ng", "-s", "145", answer])
                return self.send_json({"speaking": True})
            except FileNotFoundError:
                return self.send_json({"error": "eSpeak NG is not installed on the Raspberry Pi."}, 503)
        if path == "/api/voice/action":
            global VOICE_PROCESS
            DATA.mkdir(parents=True, exist_ok=True)
            # The dashboard and GPIO buttons share these marker files. A second
            # Action click releases push-to-talk instead of killing the worker.
            if BUTTON_HELD.exists():
                BUTTON_HELD.unlink(missing_ok=True)
                BUTTON_RELEASED.write_text(str(__import__("time").time()))
                return self.send_json({"state": "processing", "released": True})
            with VOICE_LOCK:
                current = VOICE_STATE["state"]
                if current in ("starting", "listening", "thinking", "speaking") and VOICE_PROCESS:
                    return self.send_json({"state": current, "busy": True}, 409)
                VOICE_STATE.update({"state": "starting", "text": "", "answer": "", "error": ""})
            BUTTON_RELEASED.unlink(missing_ok=True)
            BUTTON_HELD.write_text(str(__import__("time").time()))
            wake_active = subprocess.run(
                ["systemctl", "is-active", "--quiet", "lloyd-wakeword.service"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode == 0
            if wake_active:
                try:
                    physical_state = LED_STATE.read_text().strip()
                except OSError:
                    physical_state = "idle"
                if physical_state in ("listening", "thinking", "speaking"):
                    BUTTON_HELD.unlink(missing_ok=True)
                    return self.send_json({"state": physical_state, "busy": True}, 409)
                BUTTON_TRIGGER.write_text(str(__import__("time").time()))
                return self.send_json({"state": "listening", "triggered": True})
            threading.Thread(target=voice_worker, daemon=True).start()
            return self.send_json({"state": "starting"})
        if path == "/api/voice/audio":
            action = str(data.get("action", ""))
            DATA.mkdir(parents=True, exist_ok=True)
            if action == "mute":
                muted = not current_muted()
                MIC_MUTED_FILE.write_text("1" if muted else "0")
                return self.send_json({"muted": muted, "volume": current_volume()})
            if action == "volume":
                direction = str(data.get("direction", ""))
                if direction not in ("up", "down"):
                    return self.send_json({"error": "Volume direction must be up or down."}, 400)
                try:
                    volume = max(0, min(100, current_volume() + (5 if direction == "up" else -5)))
                    # Sennheiser SP 20 is ALSA card 1; change playback PCM, not capture.
                    result = subprocess.run(["amixer", "-q", "-c", "1", "sset", "PCM", str(volume) + "%"], capture_output=True, text=True, timeout=5)
                    if result.returncode:
                        return self.send_json({"error": result.stderr.strip() or "Could not change speaker volume."}, 503)
                    VOLUME_FILE.write_text(str(volume))
                    return self.send_json({"muted": current_muted(), "volume": volume})
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    return self.send_json({"error": "ALSA mixer utility is unavailable. Install alsa-utils."}, 503)
            return self.send_json({"error": "Unknown audio action."}, 400)
        if path == "/api/transcribe":
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/octet-stream":
                return self.send_json({"error": "Send mono 16 kHz signed 16-bit PCM audio."}, 415)
            try:
                audio = self.read_raw(480000)
            except (ValueError, OSError) as exc:
                return self.send_json({"error": str(exc)}, 400)
            vosk_python = "/opt/lloyd/voice-venv/bin/python"
            vosk_model = "/var/lib/lloyd/models/vosk-model-small-en-us-0.15"
            if not os.path.isfile(vosk_python) or not os.path.isdir(vosk_model):
                return self.send_json({"error": "Local voice recognition is not installed. Run: sudo bash /opt/lloyd/voice/install-voice.sh"}, 503)
            decoder = (
                "import json,sys; from vosk import Model,KaldiRecognizer; "
                "m=Model(" + repr(vosk_model) + "); r=KaldiRecognizer(m,16000); "
                "r.AcceptWaveform(sys.stdin.buffer.read()); "
                "print(json.dumps(r.FinalResult()))"
            )
            try:
                result = subprocess.run([vosk_python, "-c", decoder], input=audio,
                                         capture_output=True, timeout=35, check=False)
                if result.returncode != 0:
                    detail = result.stderr.decode("utf-8", "replace")[-1000:]
                    return self.send_json({"error": detail or "Local speech recognition failed."}, 500)
                recognized = json.loads(result.stdout.decode("utf-8", "replace")).get("text", "").strip()
                if not recognized:
                    return self.send_json({"error": "No speech was detected. Try again and speak closer to the microphone."}, 422)
                return self.send_json({"text": recognized})
            except subprocess.TimeoutExpired:
                return self.send_json({"error": "Local speech recognition timed out. Try a shorter recording."}, 504)
        try:
            data = self.read_body()
        except Exception:
            return self.send_json({"error": "Invalid JSON request."}, 400)
        if path == "/api/config":
            allowed = {"name", "threads", "context", "max_tokens"}
            cfg = read_config()
            for key in allowed:
                if key in data:
                    value = str(data[key]).strip()
                    if key == "name":
                        if not value or len(value) > 32 or any(c in value for c in "\r\n"):
                            return self.send_json({"error": "Assistant name must be 1–32 characters."}, 400)
                    else:
                        try:
                            n = int(value)
                        except ValueError:
                            return self.send_json({"error": f"{key} must be a number."}, 400)
                        limits = {"threads": (1, 4), "context": (256, 2048), "max_tokens": (32, 512)}
                        lo, hi = limits[key]
                        if not lo <= n <= hi:
                            return self.send_json({"error": f"{key} must be between {lo} and {hi}."}, 400)
                    cfg[key] = value
            try:
                DATA.mkdir(parents=True, exist_ok=True)
                tmp = CONFIG.with_suffix(".tmp")
                tmp.write_text("".join(f"{k}={cfg[k]}\n" for k in ("name", "threads", "context", "max_tokens")))
                os.chmod(tmp, 0o664)
                os.replace(tmp, CONFIG)
                return self.send_json({"saved": True, "config": cfg})
            except OSError as exc:
                return self.send_json({"error": str(exc)}, 500)
        if path == "/api/transcribe":
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/octet-stream":
                return self.send_json({"error": "Send mono 16 kHz signed 16-bit PCM audio."}, 415)
            try:
                audio = self.read_raw(480000)
            except (ValueError, OSError) as exc:
                return self.send_json({"error": str(exc)}, 400)
            vosk_python = "/opt/lloyd/voice-venv/bin/python"
            vosk_model = "/var/lib/lloyd/models/vosk-model-small-en-us-0.15"
            if not os.path.isfile(vosk_python) or not os.path.isdir(vosk_model):
                return self.send_json({"error": "Local voice recognition is not installed. Run: sudo bash /opt/lloyd/voice/install-voice.sh"}, 503)
            decoder = (
                "import json,sys; from vosk import Model,KaldiRecognizer; "
                "m=Model(" + repr(vosk_model) + "); r=KaldiRecognizer(m,16000); "
                "r.AcceptWaveform(sys.stdin.buffer.read()); "
                "print(json.dumps(r.FinalResult()))"
            )
            try:
                result = subprocess.run(
                    [vosk_python, "-c", decoder], input=audio,
                    capture_output=True, timeout=35, check=False
                )
                if result.returncode != 0:
                    detail = result.stderr.decode("utf-8", "replace")[-1000:]
                    return self.send_json({"error": detail or "Local speech recognition failed."}, 500)
                recognized = json.loads(result.stdout.decode("utf-8", "replace")).get("text", "").strip()
                if not recognized:
                    return self.send_json({"error": "No speech was detected. Try again and speak closer to the microphone."}, 422)
                return self.send_json({"text": recognized})
            except subprocess.TimeoutExpired:
                return self.send_json({"error": "Local speech recognition timed out. Try a shorter recording."}, 504)
        if path == "/api/chat":
            prompt = str(data.get("prompt", "")).strip()
            if not prompt or len(prompt) > 1200:
                return self.send_json({"error": "Enter a prompt of 1–1200 characters."}, 400)
            if not MODEL.is_file() or not os.path.isfile(LLAMA):
                return self.send_json({"error": "The model or llama.cpp runtime is missing."}, 503)
            cfg = read_config()
            system = f"You are {cfg['name']}, a capable and concise offline assistant. Answer directly. Attempt basic arithmetic and show working when useful. Explain technical topics accurately in simple language. Admit uncertainty; never invent facts or claim internet access."
            command = [LLAMA, "-m", str(MODEL), "-p", f"<|im_start|>system\n{system}\n<|im_end|>\n<|im_start|>user\n{prompt}\n<|im_end|>\n<|im_start|>assistant\n", "-n", cfg["max_tokens"], "-c", cfg["context"], "-t", cfg["threads"], "--temp", "0.5", "--no-display-prompt"]
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
                answer = result.stdout.strip()
                if result.returncode != 0 and not answer:
                    return self.send_json({"error": result.stderr[-1200:] or "Inference failed."}, 500)
                return self.send_json({"answer": answer or "No response was generated."})
            except subprocess.TimeoutExpired:
                return self.send_json({"error": "Lloyd took too long. Try a shorter prompt."}, 504)
        self.send_error(404)

def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))
        server.local_ip = s.getsockname()[0]
        s.close()
    except OSError:
        server.local_ip = "127.0.0.1"
    print(f"CGL+ Lloyd dashboard listening on 0.0.0.0:{PORT}")
    server.serve_forever()

if __name__ == "__main__":
    main()
