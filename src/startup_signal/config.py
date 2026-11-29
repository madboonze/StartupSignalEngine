"""Environment-based configuration."""
import os
import sys
from pathlib import Path

from dotenv import find_dotenv, load_dotenv


def data_dir() -> Path:
    """Per-user folder for the built-in database."""
    if override := os.environ.get("SST_DATA_DIR"):
        base = Path(override)
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "StartupSignalTerminal"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "StartupSignalTerminal"
    else:
        base = Path.home() / ".local" / "share" / "startup-signal-terminal"
    base.mkdir(parents=True, exist_ok=True)
    return base


def builtin_database_url() -> str:
    return f"sqlite:///{(data_dir() / 'terminal.db').as_posix()}"


def get_database_url() -> str:
    """DATABASE_URL from the environment or .env, otherwise the built-in database."""
    load_dotenv(find_dotenv(usecwd=True))  # real environment variables win
    return os.environ.get("DATABASE_URL") or builtin_database_url()
