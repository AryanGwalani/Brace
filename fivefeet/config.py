"""Paths and local settings. Keys are read from the environment or from a .env file
in the project root; they are never printed or written anywhere else."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PHOTOS = ROOT / "photos"
VIDEOS = ROOT / "videos"
RESULTS = ROOT / "results"


def load_env():
    """Load KEY=VALUE lines from .env without overriding what is already set."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


def require(name):
    load_env()
    value = os.environ.get(name)
    if not value:
        raise SystemExit(
            f"{name} is not set. Add it to {ROOT / '.env'} as {name}=... (see .env.example)."
        )
    return value
