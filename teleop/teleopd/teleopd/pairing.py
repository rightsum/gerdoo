"""The pairing key shared by teleopd and the headset. Never committed, never printed."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

KEY_PATH = Path.home() / ".config" / "gerdoo" / "teleop_key"


def ensure_key(path: Path = KEY_PATH) -> bytes:
    path = Path(path)
    if path.exists():
        key = path.read_bytes()
        if len(key) == 32:
            return key
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    os.chmod(path, 0o600)
    return key


def write_pair_cfg(host: str, key: bytes, out: Path, port: int = 47100) -> None:
    out = Path(out)
    out.write_text(f'[robot]\n\nhost="{host}"\nport={port}\nkey_hex="{key.hex()}"\n')
    os.chmod(out, 0o600)
