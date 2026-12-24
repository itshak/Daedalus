"""Narrow supervision of a child launched by this process, never arbitrary PIDs."""
from __future__ import annotations

import os
import signal
import subprocess


class LocalProcessError(RuntimeError):
    """Child termination could not be established."""


class LocalChild:
    def __init__(self, process: subprocess.Popen):
        self.process = process

    def alive(self) -> bool:
        return self.process.poll() is None

    def stop(self, *, timeout: float = 5) -> None:
        """Existing worker groups must have been started in a new session.

        A dead parent with a still-present group is inconclusive: do not signal
        an unverified or reused PID, and do not permit release of its lease.
        On Windows only the owned child process can be supervised here.
        """
        try:
            if os.name == "posix":
                if self.alive():
                    try:
                        if os.getpgid(self.process.pid) != self.process.pid:
                            raise LocalProcessError("Owned child group not verified")
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        self._verify_group_absent()
                else:
                    self._verify_group_absent()
            elif self.alive():
                self.process.kill()
            self.process.wait(timeout=timeout)
            if os.name == "posix":
                # Parent exit alone is insufficient: an owned descendant
                # could still hold a game session. Never release its lease
                # unless the original group is now absent.
                self._verify_group_absent()
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LocalProcessError("Owned child termination uncertain") from exc

    def _verify_group_absent(self) -> None:
        try:
            os.killpg(self.process.pid, 0)
        except ProcessLookupError:
            return
        raise LocalProcessError("Exited child group ownership inconclusive")
