"""Where NoBreaks keeps the user's settings and runs."""

import os
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("NOBREAKS_HOME") or "~/.nobreaks").expanduser()
