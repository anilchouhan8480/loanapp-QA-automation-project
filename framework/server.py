"""Start and stop a LoanPath instance for a test run: free port, fresh database, health check."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LoanPathServer:
    def __init__(self, database_url: str = "", bugs: str | None = None, workdir: Path | None = None) -> None:
        self._owns_workdir = workdir is None
        self.workdir = Path(workdir or tempfile.mkdtemp(prefix="loanpath-"))
        self.database_url = database_url or f"sqlite:///{(self.workdir / 'loanpath.db').as_posix()}"
        self.bugs = os.environ.get("LOANPATH_BUGS", "") if bugs is None else bugs
        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.log_path = self.workdir / "server.log"
        self.process: subprocess.Popen | None = None
        self._log = None

    def start(self, timeout: float = 60) -> LoanPathServer:
        env = {
            **os.environ,
            "LOANPATH_DATABASE_URL": self.database_url,
            "LOANPATH_BUGS": self.bugs,
            # Cheaper password hashing: test runs log in thousands of times.
            "LOANPATH_PASSWORD_ITERATIONS": os.environ.get("LOANPATH_PASSWORD_ITERATIONS", "20000"),
            "PYTHONUNBUFFERED": "1",
        }
        self._log = open(self.log_path, "w", encoding="utf-8")  # noqa: SIM115 - kept open for the server's lifetime
        self.process = subprocess.Popen(
            [sys.executable, "-m", "loanpath", "--port", str(self.port), "--log-level", "warning"],
            cwd=self.workdir,
            env=env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                tail = self.log_tail()
                self.stop()
                raise RuntimeError(f"LoanPath exited with code {self.process.returncode}:\n{tail}")
            try:
                if requests.get(f"{self.base_url}/health", timeout=1).status_code == 200:
                    return self
            except requests.RequestException:
                pass
            time.sleep(0.2)
        tail = self.log_tail()
        self.stop()
        raise RuntimeError(f"LoanPath did not answer /health within {timeout}s:\n{tail}")

    def stop(self, *, save_log_to: Path | None = None) -> None:
        """Stop the app, optionally keep a copy of its log, and delete the temporary folder it ran in."""
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
        if self._log:
            self._log.close()
            self._log = None
        if save_log_to and self.log_path.exists():
            save_log_to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.log_path, save_log_to)
        if self._owns_workdir:
            # On Windows a venv's python.exe is a launcher: the real interpreter exits a moment after it,
            # so the database files can stay locked briefly. Retry rather than leave the folder behind.
            deadline = time.monotonic() + 10
            while True:
                shutil.rmtree(self.workdir, ignore_errors=True)
                if not self.workdir.exists() or time.monotonic() > deadline:
                    break
                time.sleep(0.2)

    def log_tail(self, lines: int = 40) -> str:
        if not self.log_path.exists():
            return "(no server log)"
        return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
