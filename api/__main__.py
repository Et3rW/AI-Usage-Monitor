"""``python -m api`` → start the REST API server."""

import sys

from .server import main

if __name__ == "__main__":
    sys.exit(main())
