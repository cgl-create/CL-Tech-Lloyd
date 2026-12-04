# Security and private distribution

## Repository policy

This repository is intended to remain **private**. Review repository visibility before adding code or configuration. Do not publish private builds or internal configuration in a public repository.

## Secrets

- Never commit real API keys, passwords, access tokens, SSH private keys, or encryption keys.
- Keep local secrets in `.env`, which is ignored by Git.
- Use GitHub Actions Secrets for automation credentials.
- Rotate any credential that is accidentally committed; deleting the file in a later commit does not erase it from Git history.

## Encrypted archives

For user-data backups and private configuration archives, encrypt on the client before transfer. Use authenticated encryption such as AES-256-GCM. Keep the decryption key separately from the encrypted archive and restrict access to it. Do not store the encryption key in this repository.

## Releases and integrity

Publish versioned releases with a SHA-256 checksum. Verify the checksum after download and before installation. A checksum detects accidental corruption; it does not replace a trusted signature or authenticated encryption.

## Current scope

This repository setup does not yet implement automated encryption, signed releases, or an IONOS storage integration. Those must be added and tested before treating distribution as production-ready.
