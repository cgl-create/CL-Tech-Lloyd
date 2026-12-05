# CGL+ Lloyd

CGL+ Lloyd is an offline-first personal assistant targeting Raspberry Pi 3B+ and Debian-based Linux systems.

## Quick install

Download and inspect the installer before running it with administrator privileges:

```sh
curl -fsSL https://raw.githubusercontent.com/cgl-create/CL-Tech-Lloyd/main/install.sh -o /tmp/lloyd-install.sh
less /tmp/lloyd-install.sh
sudo bash /tmp/lloyd-install.sh
```

Then run:

```sh
lloyd setup
lloyd
lloyd status
lloyd voice

# Open the local web dashboard in a browser at http://<PI-IP>:2674/
```

The installer downloads build dependencies, builds llama.cpp locally for the target architecture, and installs the pinned default GGUF model from the `lloyd-model-v0.1` GitHub Release. It verifies the model's SHA-256 digest before installation. Internet is required during installation; local inference afterwards does not require a cloud API or internet connection.

## Target hardware

- Raspberry Pi 3 Model B+ (1.4 GHz 64-bit Cortex-A53, 1 GB RAM).
- Raspberry Pi OS / Debian-based ARM Linux.
- Other Debian/Ubuntu architectures may work, but are not the primary target.

The Pi 3B+ is memory-constrained. The default model is SmolLM2 360M Instruct, Q4_K_M GGUF (224,894,880 bytes, approximately 214.4 MiB). Expect modest generation speed and keep context and output lengths small. This is an experimental baseline, not a claim of high-speed inference. A 64-bit Raspberry Pi OS installation is recommended for the Pi 3B+.

## Model

Default model: `SmolLM2-360M-Instruct-Q4_K_M.gguf`, distributed in the project release as `lloyd-model.gguf`. The installer pins the `lloyd-model-v0.1` release asset and falls back to the upstream GGUF distribution if that asset cannot be fetched. Both paths must match the published SHA-256 digest. Model weights are separately licensed; see the upstream model card and licence.

## SSH terminal interface

`lloyd setup` opens a keyboard-driven terminal configuration flow and saves settings in the current user's configuration directory. `lloyd` starts a local terminal chat. No graphical desktop is required.

The current chat loop processes each prompt independently; conversation history is not yet retained between prompts.

## Local web dashboard and network finder

The installer also enables a local dashboard on TCP port 2674. Open `http://<PI-IP>:2674/` for system status, interactive setup, and local text chat. Open `http://<PI-IP>:2674/my-device.html` to scan the hosting device’s local IPv4 `/24` network for other Lloyd instances and load a selected dashboard in an iframe. The finder scan is performed by the Lloyd server; a standalone HTML file cannot freely scan LAN devices because browsers restrict cross-origin network probing. The finder page is available as `web/finder.html` and is served by Lloyd.

The dashboard is intended only for a trusted private LAN. **It currently has no login or TLS**, and anyone on that LAN who can reach port 2674 can change settings, submit prompts, and use the local microphone transcription endpoint. Do not expose port 2674 to the public internet or forward it from your router.

`update.sh` updates the command and dashboard without rebuilding llama.cpp or downloading the model:

```sh
curl -fsSL https://raw.githubusercontent.com/cgl-create/CL-Tech-Lloyd/main/update.sh -o /tmp/lloyd-update.sh
sudo bash /tmp/lloyd-update.sh
```

## Experimental offline voice mode

The repository includes an optional push-to-talk voice prototype:

- Vosk small English model for offline speech recognition.
- eSpeak NG for offline speech output.
- PortAudio via python-sounddevice for microphone capture.
- Existing local llama.cpp model for responses.

After installing the main Lloyd build, update the source files from the repository and install voice dependencies:

```sh
sudo bash /opt/lloyd/voice/install-voice.sh
lloyd voice
```

Voice mode is push-to-talk: press Enter to begin speaking, then press Enter again to finish. It currently targets English and uses the system's default audio input/output devices. It is experimental and must be tested with the actual USB audio device. Wake-word detection and GPIO LED control are not included yet. The RGB LED remains intentionally unconfigured until its common pin, colour pin order, and wiring are confirmed.

## Offline voice and “Hey Lloyd” wake word

Voice support is optional. Install it once:

```sh
sudo bash /opt/lloyd/voice/install-voice.sh
```

The voice stack uses Vosk small English speech recognition, eSpeak NG speech output, PortAudio/sounddevice microphone capture, and the local llama.cpp model. The dashboard uses the USB microphone attached to the Raspberry Pi itself. The browser sends only control commands; the Pi captures audio with Vosk, runs inference locally, and speaks through its configured ALSA output. The Action button starts/cancels a listening task. Mute and Volume − / + control the Pi's ALSA mixer. The web service needs access to the Linux `audio` group and `alsa-utils` installed.

- `lloyd voice` starts push-to-talk mode.
- `lloyd wake` enables the persistent local wake-word service.
- Say **“Hey Lloyd”**, wait for “I'm listening”, then speak your request.
- `lloyd wake-stop` stops and disables the wake-word service.

Wake-word recognition runs locally on the Pi. It continuously uses the microphone while active and may consume CPU and memory on the Pi 3B+. It currently targets English and uses the system's default audio input device. Test microphone selection and recognition on the actual USB audio device; this code has not been hardware-tested in this repository session.

## RGB status LED

The dashboard includes LED colour meanings and proposed Pi GPIO wiring. The optional voice controller supports: **blue = listening**, **amber = thinking**, **green = speaking**, **red = error**, and **off = idle**.

Proposed common-cathode wiring: red GPIO17 (physical pin 11), green GPIO27 (physical pin 13), blue GPIO22 (physical pin 15), and common cathode to GND (physical pin 9). Use a separate 220–330 Ω resistor for each colour channel. This is a proposed mapping only: confirm the LED's common leg and R/G/B leg order before connecting it.

The installer creates `/etc/lloyd/led.conf` with `enabled=false`. Keep it disabled until the physical LED type and wiring are confirmed. Then set `enabled=true` and ensure the GPIO numbers match the actual wiring.

## Project status

This is an early development build. Local text chat is available through llama.cpp. An optional experimental push-to-talk voice prototype has been added; hardware compatibility and audio-device selection still need testing. Persistent conversation history and encrypted backups are not yet implemented. Wake-word and optional GPIO LED code are present but require installation and hardware testing.

## Website and source

- Website: https://lloyd.crazygamelabs.co.uk
- Repository: https://github.com/cgl-create/CL-Tech-Lloyd
- Installer source: [install.sh](install.sh)

## Security

- Do not put API keys, passwords, private keys, or personal data in this public repository.
- Review scripts before running them as root.
- Model files are distributed separately from source and retain their own licence and attribution.
- The installer builds llama.cpp from upstream source.

## Licence

The Lloyd project source is licensed under the MIT License. Third-party components and model weights retain their own licences.
