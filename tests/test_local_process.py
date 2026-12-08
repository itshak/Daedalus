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
