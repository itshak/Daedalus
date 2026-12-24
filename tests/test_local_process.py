"""Synthetic owned child supervision; no network and no arbitrary process IDs."""
import os
import subprocess
import sys

from daedalus.local_process import LocalChild


def test_child_crash_isolated_from_other_child():
    children = [LocalChild(subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=os.name == "posix",
    )) for _ in range(2)]
    try:
        assert all(child.alive() for child in children)
        children[0].process.kill()
        children[0].process.wait(timeout=5)
        assert not children[0].alive()
        assert children[1].alive()
        children[0].stop()
        children[1].stop()
        assert not children[1].alive()
    finally:
        for child in children:
            if child.alive():
                child.process.kill()
                child.process.wait(timeout=5)


def test_parent_exit_does_not_prove_process_group_absent(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from daedalus.local_process import LocalProcessError

    if os.name != "posix":
        pytest.skip("POSIX group verification")
    exited = [False]
    process = SimpleNamespace(pid=100, poll=lambda: 0 if exited[0] else None,
                              wait=lambda **_: exited.__setitem__(0, True))
    monkeypatch.setattr(os, "getpgid", lambda _: 100)
    signals = []
    monkeypatch.setattr(os, "killpg", lambda pid, signal: signals.append(signal))
    with pytest.raises(LocalProcessError, match="group ownership inconclusive"):
        LocalChild(process).stop()
    assert exited[0] and signals[-1] == 0
