#!/usr/bin/env python3
"""CGL+ Lloyd physical button controller for Raspberry Pi GPIO."""
import json
import time
import urllib.request
import lgpio

BUTTONS = {
    5: ("ACTION", "/api/voice/action", {}),
    6: ("MUTE", "/api/voice/audio", {"action": "mute"}),
    13: ("VOLUME_DOWN", "/api/voice/audio", {"action": "volume", "direction": "down"}),
    19: ("VOLUME_UP", "/api/voice/audio", {"action": "volume", "direction": "up"}),
}
API = "http://127.0.0.1:2674"
POLL_INTERVAL = 0.02
DEBOUNCE_SECONDS = 0.06

def send(path, payload):
    request = urllib.request.Request(API + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            print("[LloydButtons] " + path + ": " + response.read().decode(), flush=True)
    except Exception as exc:
        print("[LloydButtons] Request failed: " + str(exc), flush=True)

def main():
    chip = lgpio.gpiochip_open(0)
    stable = {}
    candidate = {}
    changed_at = {}
    try:
        for pin in BUTTONS:
            lgpio.gpio_claim_input(chip, pin, lgpio.SET_PULL_UP)
            stable[pin] = candidate[pin] = 1
            changed_at[pin] = time.monotonic()
        print("[LloydButtons] Ready: GPIO5 Action, GPIO6 Mute, GPIO13 Volume-, GPIO19 Volume+", flush=True)
        while True:
            now = time.monotonic()
            for pin, (name, path, payload) in BUTTONS.items():
                value = lgpio.gpio_read(chip, pin)
                if value != candidate[pin]:
                    candidate[pin] = value
                    changed_at[pin] = now
                elif value != stable[pin] and now - changed_at[pin] >= DEBOUNCE_SECONDS:
                    stable[pin] = value
                    if value == 0:
                        print("[LloydButtons] " + name + " pressed", flush=True)
                        send(path, payload)
            time.sleep(POLL_INTERVAL)
    finally:
        lgpio.gpiochip_close(chip)

if __name__ == "__main__":
    main()
