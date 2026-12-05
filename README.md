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

## Project status

This is an early development build. Local text chat is available through llama.cpp. An optional experimental push-to-talk voice prototype has been added; hardware compatibility and audio-device selection still need testing. Persistent conversation history, wake-word detection, GPIO status control, encrypted backups, and a persistent voice-assistant daemon are not yet implemented.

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
