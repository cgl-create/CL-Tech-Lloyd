#!/usr/bin/env bash
set -Eeuo pipefail
if [[ $EUID -ne 0 ]]; then echo "Run as root: sudo bash /opt/lloyd/network/setup-portal.sh"; exit 1; fi
id lloyd >/dev/null 2>&1 || { echo "Lloyd service account is missing. Install Lloyd first."; exit 1; }
install -d -o root -g lloyd -m 0750 /etc/lloyd
python3 - <<'PY'
import getpass, hashlib, secrets
from pathlib import Path
import os, grp
password = getpass.getpass("New captive portal password: ")
confirm = getpass.getpass("Confirm captive portal password: ")
if len(password) < 10:
    raise SystemExit("Use at least 10 characters.")
if password != confirm:
    raise SystemExit("Passwords do not match.")
rounds = 600000
salt = secrets.token_bytes(16)
digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds).hex()
root = Path("/etc/lloyd")
(root / "portal-password.hash").write_text(f"pbkdf2_sha256${rounds}${salt.hex()}${digest}\n")
(root / "portal.secret").write_bytes(secrets.token_bytes(32))
gid = grp.getgrnam("lloyd").gr_gid
os.chown(root, 0, gid); os.chmod(root, 0o750)
for name in ("portal-password.hash", "portal.secret"):
    path = root / name
    os.chown(path, 0, gid); os.chmod(path, 0o640)
print("Portal credentials stored as a password hash. Plaintext password was not saved.")
PY
systemctl restart lloyd-web.service
systemctl --no-pager --full status lloyd-web.service
echo "Portal setup complete. Open http://192.168.50.1/portal"
