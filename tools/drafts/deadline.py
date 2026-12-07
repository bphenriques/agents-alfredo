"""The time a request may take in all, shared by every download and model call in it."""

import time


BUDGET = 600  # seconds a request may take in all, which the host's MCP timeout leaves room for
started = time.monotonic()  # when the current request began: the server runs one at a time


def left():
    """The seconds the current request may still take, for each download and model call."""
    return max(1, started + BUDGET - time.monotonic())


def start():
    """A new request: its budget begins now."""
    global started
    started = time.monotonic()
