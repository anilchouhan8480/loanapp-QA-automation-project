"""Background jobs: the delayed credit check that runs after an application is submitted."""

from __future__ import annotations

import heapq
import itertools
import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger("loanpath.jobs")


class CreditCheckScheduler:
    """Runs `job(loan_id, reference)` about `delay` seconds after it is scheduled, on one worker thread.

    A real bureau call takes time, so the loan sits in SUBMITTED for a moment. That gives the UI
    something to poll and the tests a real asynchronous step to wait for.
    """

    def __init__(self, job: Callable[[int, str], object], delay: float, retries: int = 3) -> None:
        self._job = job
        self._delay = delay
        self._retries = retries
        self._queue: list[tuple[float, int, int, str, int]] = []
        self._counter = itertools.count()
        self._condition = threading.Condition()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="credit-check", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        with self._condition:
            self._stopping = True
            self._condition.notify()
        self._thread.join(timeout=5)

    def schedule(self, loan_id: int, reference: str, attempt: int = 1, delay: float | None = None) -> None:
        due = time.monotonic() + (self._delay if delay is None else delay)
        with self._condition:
            heapq.heappush(self._queue, (due, next(self._counter), loan_id, reference, attempt))
            self._condition.notify()

    def _run(self) -> None:
        while True:
            with self._condition:
                while not self._stopping:
                    wait = self._queue[0][0] - time.monotonic() if self._queue else None
                    if wait is not None and wait <= 0:
                        break
                    self._condition.wait(wait)
                if self._stopping:
                    return
                _, _, loan_id, reference, attempt = heapq.heappop(self._queue)
            try:
                self._job(loan_id, reference)
            except Exception:
                log.exception("Credit check failed for loan %s (attempt %s)", loan_id, attempt)
                if attempt < self._retries:
                    self.schedule(loan_id, reference, attempt + 1, delay=1.0)
