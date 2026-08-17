"""AI Usage Monitor — headless REST API backend.

Standalone HTTP service that reuses ``usage_monitor`` (providers, monitor,
settings, alerts) as a library and exposes it to any frontend technology
over a JSON REST API.  No UI code lives here.

    python -m api                 # start the API server
    python -m unittest tests.test_api   # self-test suite

See README_API.md for startup and the full API reference.
"""

__version__ = "1.1.0"
