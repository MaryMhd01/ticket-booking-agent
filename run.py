"""Application startup script."""
from __future__ import annotations

import os
import subprocess
import sys


def main() -> int:
    """Launch the Chainlit application."""
    try:
        return subprocess.call([
            sys.executable, "-m", "chainlit", "run", "chainlit_app.py",
            "-w",
            "--port", os.getenv("APP_PORT", "8000"),
        ])
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())