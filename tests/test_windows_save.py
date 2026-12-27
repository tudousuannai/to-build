"""Exercise Windows file sharing and interprocess contention with real handles."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
import unittest

from survey_solver import project_state as store
from test_rectangle import FIXTURE


@unittest.skipUnless(os.name == "nt", "Windows file sharing")
class WindowsSaveTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="量房 offline ")
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "项目.json"
        self.base = store.new_state(json.loads(FIXTURE.read_text(encoding="utf-8")))
        store.save(self.path, self.base)
        self.original = self.path.read_bytes()
        self.next = store.solve_current(self.base)

    def write(self):
        store.save(self.path, self.next, expected_version=self.base["version"])

    def verify_retry(self):
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(store.load(self.path), self.base)
        self.write()
        self.assertEqual(store.load(self.path), self.next)

    def test_open_destination(self):
        with self.path.open("rb"):
            with self.assertRaises(PermissionError):
                self.write()
        self.verify_retry()

    def test_writer_crash_before_replace_releases_lock(self):
        script = """
import os
import sys
from pathlib import Path
from survey_solver import project_state as store

def interrupt(fd):
    Path(sys.argv[2]).touch()
    sys.stdin.readline()
    os._exit(23)

path = Path(sys.argv[1])
base = store.load(path)
updated = store.solve_current(base)
store.os.fsync = interrupt
store.save(path, updated, expected_version=base["version"])
"""
        marker = self.path.parent / "ready"
        with subprocess.Popen([sys.executable, "-c", script, str(self.path), str(marker)],
                              cwd=Path(__file__).resolve().parents[1],
                              stdin=subprocess.PIPE, text=True) as child:
            try:
                deadline = time.monotonic() + 30
                while not marker.exists():
                    self.assertIsNone(child.poll())
                    self.assertLess(time.monotonic(), deadline, "Writer failed to stage data")
                    time.sleep(0.05)
                with self.assertRaises(PermissionError):
                    self.write()
                child.communicate(input="interrupt\n", timeout=10)
                self.assertEqual(child.returncode, 23)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=10)
        staged = set(self.path.parent.iterdir()) - {
            self.path, marker, self.path.with_suffix(".json.lock"),
        }
        self.assertEqual(len(staged), 1)
        self.verify_retry()
