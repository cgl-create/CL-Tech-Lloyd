#!/usr/bin/env python3
"""Direct GPIO controls and animated RGB status light for CGL+ Lloyd."""
import os
import json
import signal
import subprocess
import time
from pathlib import Path
import lgpio

APP = Path("/opt/lloyd")
VOICE = APP / "voice/voice.py"
PYTHON = APP / "voice-venv/bin/python"
DATA = Path("/var/lib/lloyd")
MUTED = DATA / "mic-muted"
VOLUME_FILE = DATA / "speaker-volume"
LED_STATE = DATA / "led-state"
VOLUME_DISPLAY = DATA / "volume-display"
WAKE_TRIGGER = DATA / "button-trigger"
BUTTON_HELD = DATA / "button-held"
BUTTON_RELEASED = DATA / "button-released"
LED_CONFIG = Path("/etc/lloyd/led.conf")
GPIO_STATUS = DATA / "gpio-status.json"
BUTTONS = {5: "ACTION", 6: "MUTE", 13: "VOLUME_DOWN", 19: "VOLUME_UP"}
POLL = 0.02
DEBOUNCE = 0.06
LED_PINS = (17, 27, 22)
LED_HZ = 800

def read_config(path):
    result = {}
    try:
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                result[k.strip()] = v.strip()
    except OSError:
        pass
    return result

class LEDAnimator:
    def __init__(self, chip):
        self.chip = chip
        self.enabled = False
        self.active_high = True
        self.reason = "Disabled in /etc/lloyd/led.conf; common-pin wiring has not been confirmed."
        cfg = read_config(LED_CONFIG)
        if cfg.get("enabled", "false").lower() != "true":
            print("[LloydButtons] RGB LED disabled in /etc/lloyd/led.conf", flush=True)
            return
        try:
            common = cfg.get("common", "cathode").lower()
            if common not in ("cathode", "anode"):
                raise ValueError("common must be cathode or anode")
            self.active_high = common == "cathode"
            pins = tuple(int(cfg.get(k, str(default))) for k, default in zip(
                ("red_gpio", "green_gpio", "blue_gpio"), LED_PINS))
            for pin in pins:
                lgpio.gpio_claim_output(chip, pin, 0 if self.active_high else 1)
            self.pins = pins
            self.enabled = True
            self.reason = "RGB LED controller active."
            print("[LloydButtons] Animated RGB LED enabled", flush=True)
        except Exception as exc:
            self.reason = f"RGB LED unavailable: {exc}"
            print(f"[LloydButtons] RGB LED unavailable: {exc}", flush=True)

    def render(self, colour):
        if not self.enabled:
            return
        for pin, level in zip(self.pins, colour):
            duty = max(0.0, min(100.0, level * 100.0))
            if not self.active_high:
                duty = 100.0 - duty
            try:
                lgpio.tx_pwm(self.chip, pin, LED_HZ, duty)
            except Exception as exc:
                print(f"[LloydButtons] LED PWM error: {exc}", flush=True)
                self.enabled = False
                break

    def update(self, state, now, volume):
        # Muting always overrides all other assistant states.
        if MUTED.exists() and MUTED.read_text().strip() == "1":
            pulse = 0.48 + 0.22 * (0.5 + 0.5 * __import__("math").sin(now * 3.2))
            self.render((0.62 * pulse, 0.0, 1.0 * pulse))
            return
        # Brief blue volume meter overlays the current animation without
        # changing the underlying assistant state.
        try:
            stamp, shown = VOLUME_DISPLAY.read_text().split(":", 1)
            if now - float(stamp) < 1.8:
                level = max(0, min(100, int(shown))) / 100.0
                self.render((0.0, 0.0, level))
                return
            VOLUME_DISPLAY.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        import math
        phase = 0.5 + 0.5 * math.sin(now * 3.4)
        patterns = {
            "wake_word": (0.0, 0.22, 1.0, 0.25 + 0.75 * phase),
            "listening": (0.0, 0.78, 1.0, 0.30 + 0.70 * phase),
            "thinking": (1.0, 0.38, 0.0, 0.22 + 0.78 * phase),
            "speaking": (0.0, 1.0, 0.20, 0.25 + 0.75 * phase),
            "error": (1.0, 0.0, 0.0, 0.75),
            "idle": (0.0, 0.0, 0.0, 0.0),
        }
        r, g, b, brightness = patterns.get(state, patterns["idle"])
        self.render((r * brightness, g * brightness, b * brightness))

    def close(self):
        if self.enabled:
            for pin in self.pins:
                try:
                    lgpio.tx_pwm(self.chip, pin, 0, 0)
                    lgpio.gpio_write(self.chip, pin, 0 if self.active_high else 1)
                except Exception:
                    pass

def publish_gpio_status(pin_values, animator, error=None):
    payload = {
        "service": "error" if error else "ready",
        "pins": {str(pin): int(value) for pin, value in pin_values.items()},
        "led_enabled": bool(animator and animator.enabled),
        "led_reason": animator.reason if animator else "LED controller unavailable.",
        "error": str(error) if error else "",
        "updated_at": time.time(),
    }
    try:
        tmp = GPIO_STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload))
        tmp.replace(GPIO_STATUS)
    except OSError as exc:
        print(f"[LloydButtons] Could not publish GPIO status: {exc}", flush=True)


def current_volume():
    try:
        return max(0, min(100, int(VOLUME_FILE.read_text().strip())))
    except (OSError, ValueError):
        return 70

def set_volume(direction):
    value = max(0, min(100, current_volume() + (5 if direction == "up" else -5)))
    # Sennheiser SP 20 is ALSA card 1; adjust playback PCM only.
    result = subprocess.run(["amixer", "-q", "-c", "1", "sset", "PCM", f"{value}%"],
                            capture_output=True, text=True, timeout=4)
    if result.returncode:
        print("[LloydButtons] Volume error: " + result.stderr.strip(), flush=True)
        return
    VOLUME_FILE.write_text(str(value))
    VOLUME_DISPLAY.write_text(f"{time.monotonic()}:{value}")
    print(f"[LloydButtons] Speaker volume {value}%", flush=True)

def wakeword_active():
    return subprocess.run(["systemctl", "is-active", "--quiet", "lloyd-wakeword.service"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

class Assistant:
    def __init__(self):
        self.process = None

    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self):
        if not PYTHON.is_file() or not VOICE.is_file():
            print("[LloydButtons] Voice runtime missing. Install voice support first.", flush=True)
            return
        env = os.environ.copy()
        env["HOME"] = "/var/lib/lloyd"
        self.process = subprocess.Popen(
            [str(PYTHON), str(VOICE), "--hardware-once"],
            cwd=str(APP), env=env, stdout=None,
            stderr=None, start_new_session=True)
        LED_STATE.write_text("listening")
        print(f"[LloydButtons] Started local assistant (PID {self.process.pid})", flush=True)

    def stop(self):
        if self.running():
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            print("[LloydButtons] Stopped local assistant", flush=True)
        self.process = None

    def action_press(self):
        if BUTTON_HELD.exists() or self.running():
            return
        BUTTON_RELEASED.unlink(missing_ok=True)
        BUTTON_HELD.write_text(str(time.time()))
        if wakeword_active():
            WAKE_TRIGGER.write_text(str(time.time()))
            print("[LloydButtons] Push-to-talk started via wake-word service", flush=True)
            return
        self.start()

    def action_release(self):
        if not BUTTON_HELD.exists():
            return
        BUTTON_HELD.unlink(missing_ok=True)
        BUTTON_RELEASED.write_text(str(time.time()))
        print("[LloydButtons] Push-to-talk released; processing request", flush=True)

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        chip = lgpio.gpiochip_open(0)
    except Exception as exc:
        publish_gpio_status({}, None, exc)
        raise
    assistant = Assistant()
    animator = LEDAnimator(chip)
    stable, candidate, changed_at = {}, {}, {}
    last_status = 0.0
    try:
        for pin in BUTTONS:
            lgpio.gpio_claim_input(chip, pin, lgpio.SET_PULL_UP)
            stable[pin] = candidate[pin] = lgpio.gpio_read(chip, pin)
            changed_at[pin] = time.monotonic()
        print("[LloydButtons] Direct controls ready: GPIO5 Action, GPIO6 Mute, GPIO13 Volume-, GPIO19 Volume+", flush=True)
        while True:
            now = time.monotonic()
            if assistant.process is not None and assistant.process.poll() is not None:
                code = assistant.process.returncode
                assistant.process = None
                LED_STATE.write_text("error" if code else ("wake_word" if wakeword_active() else "idle"))
                print(f"[LloydButtons] Assistant finished (exit {code})", flush=True)
            state = LED_STATE.read_text().strip() if LED_STATE.exists() else "idle"
            animator.update(state, now, current_volume())
            pin_values = {}
            for pin, name in BUTTONS.items():
                value = lgpio.gpio_read(chip, pin)
                pin_values[pin] = value
                if value != candidate[pin]:
                    candidate[pin] = value
                    changed_at[pin] = now
                elif value != stable[pin] and now - changed_at[pin] >= DEBOUNCE:
                    stable[pin] = value
                    if name == "ACTION":
                        if value == 0:
                            print("[LloydButtons] ACTION pressed — push-to-talk active", flush=True)
                            assistant.action_press()
                        else:
                            print("[LloydButtons] ACTION released", flush=True)
                            assistant.action_release()
                    elif value == 0:
                        print(f"[LloydButtons] {name} pressed", flush=True)
                        if name == "MUTE":
                            muted = not (MUTED.exists() and MUTED.read_text().strip() == "1")
                            MUTED.write_text("1" if muted else "0")
                            print("[LloydButtons] Microphone " + ("muted" if muted else "unmuted"), flush=True)
                        elif name == "VOLUME_DOWN":
                            set_volume("down")
                        elif name == "VOLUME_UP":
                            set_volume("up")
            if now - last_status >= 0.5:
                publish_gpio_status(pin_values, animator)
                last_status = now
            time.sleep(POLL)
    finally:
        assistant.stop()
        animator.close()
        lgpio.gpiochip_close(chip)

if __name__ == "__main__":
    main()
