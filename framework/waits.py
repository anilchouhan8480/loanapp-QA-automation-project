"""Polling helper for asynchronous behaviour (no fixed sleeps in tests)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def wait_until(probe: Callable[[], T], *, timeout: float = 10, interval: float = 0.2, message: str = "condition") -> T:
    """Call `probe` until it returns something truthy, then return that value.

    Raises TimeoutError with the last value seen, which makes failures easy to read.
    """
    deadline = time.monotonic() + timeout
    last: T | None = None
    while True:
        last = probe()
        if last:
            return last
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out after {timeout}s waiting for {message}; last value: {last!r}")
        time.sleep(interval)
