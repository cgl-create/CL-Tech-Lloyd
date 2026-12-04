# CGL+ Lloyd

Private development repository for **CGL+ Lloyd**, a portable AI assistant targeting Raspberry Pi 3B+.

## Development status

The V0.1 foundation includes local text commands, optional OpenAI-compatible cloud chat, local conversation history, optional RGB LED status, text-to-speech, and an ALSA audio-device diagnostic.

It is not yet an always-listening voice assistant. Microphone capture, speech recognition, wake-word detection, offline language model support, and hardware integration beyond the status LED are future milestones. Hardware compatibility must be tested on the target Pi.

## Security

- Keep API keys and credentials in a local `.env` file; never commit it.
- Do not put encryption keys in this repository or in the same archive as encrypted backups.
- Use GitHub Secrets for CI credentials.
- Encrypt private backups client-side before uploading them to any remote storage.
- Verify release checksums before installation.

See [SECURITY.md](SECURITY.md) for the distribution rules.

## Getting started

See the project installation instructions as the source files are added to this repository.
