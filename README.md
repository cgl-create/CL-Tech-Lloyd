# CGL+ Lloyd

CGL+ Lloyd is an offline-first personal assistant targeting Raspberry Pi 3B+ and Debian-based Linux systems.

## Quick install

```sh
curl -fsSL https://lloyd.crazygamelabs.co.uk/install.sh -o /tmp/lloyd-install.sh
sudo bash /tmp/lloyd-install.sh
```

Then run:

```sh
lloyd setup
lloyd
lloyd status
```

The installer downloads build dependencies, builds llama.cpp locally for the target architecture, and installs the default GGUF model. Internet is required during installation; local inference afterwards does not require a cloud API or internet connection.

## Target hardware

- Raspberry Pi 3 Model B+ (1.4 GHz 64-bit Cortex-A53, 1 GB RAM).
- Raspberry Pi OS / Debian-based ARM Linux.
- Other Debian/Ubuntu architectures may work, but are not the primary target.

The Pi 3B+ is memory-constrained. The default model is SmolLM2 360M Instruct, Q4_K_M GGUF (approximately 271 MB). Expect modest generation speed and keep context and output lengths small. This is an experimental baseline, not a claim of high-speed inference.

## Model

Default model: `SmolLM2-360M-Instruct-Q4_K_M.gguf`. The installer first checks for a GitHub Release asset named `lloyd-model.gguf`, then falls back to the upstream GGUF distribution. Model weights are separately licensed; see the upstream model card and licence.

## SSH terminal interface

`lloyd setup` opens a keyboard-driven terminal configuration screen. `lloyd` starts a local terminal chat. No graphical desktop is required.

## Project status

This is an early development build. The current implementation provides local text chat through llama.cpp and a terminal setup/status interface. Wake-word detection, speech-to-text, microphone streaming, TTS, GPIO status, encrypted backups, and a persistent voice-assistant daemon are not yet implemented in this installer build.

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
