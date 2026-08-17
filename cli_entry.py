"""PyInstaller entry point: console CLI executable (keeps phase-1 CLI)."""

import sys

from usage_monitor.cli import main

if __name__ == "__main__":
    sys.exit(main())
