#!/bin/sh
# Container entry: makes the encryption key of a first start, then runs `python -m ucm_console "$@"`.
# Migrations and the HTTPS certificate belong to `serve`. No account is created here.
set -eu

if [ "${1:-}" = "serve" ] && [ -z "${CONSOLE_KEY_ENCRYPTION_KEY:-}" ]; then
    # the key file is written only when none exists (0600, never replaced)
    python - <<'PY'
import os
from pathlib import Path

from ucm_console import crypto

path = Path(os.environ.get("CONSOLE_DATA_DIR") or "/data") / "master.key"
if not path.exists():
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        crypto.write_key_file(path, crypto.generate_key())
    except FileExistsError:
        pass
PY
fi

exec python -m ucm_console "$@"
