"""sonris_count.js charges browser-driven SONRIS requests to the shared cap.

Each test runs a copy of the script in a temp directory. The log path is fixed relative to
lib/, and an override for tests would also be a way around the cap.
"""
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
MINUTE = 60 * 1000
HOUR = 60 * MINUTE


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SonrisCountTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "lib").mkdir()
        shutil.copy(SKILL / "sonris_count.js", self.root)
        for name in ("pace.js", "block.js"):
            shutil.copy(SKILL / "lib" / name, self.root / "lib")
        self.session = self.root / ".session"
        self.session.mkdir()
        self.log = self.session / "request_log"

    def seed(self, count, age_ms):
        stamp = int(time.time() * 1000) - age_ms
        with self.log.open("a") as fh:
            fh.write(f"{stamp}\n" * count)

    def logged(self):
        return len(self.log.read_text().split()) if self.log.exists() else 0

    def run_count(self, *args):
        return subprocess.run(
            ["node", str(self.root / "sonris_count.js"), *args],
            capture_output=True, text=True, timeout=20,
        )

    def test_logs_each_request(self):
        r = self.run_count("4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.logged(), 4)

    def test_updates_last_request_so_a_download_waits_its_turn(self):
        self.run_count("1")
        last = int((self.session / "last_request").read_text())
        self.assertLess(abs(time.time() * 1000 - last), 20_000)

    def test_exact_fit_is_allowed(self):
        self.seed(16, MINUTE)
        self.assertEqual(self.run_count("4").returncode, 0)
        self.assertEqual(self.logged(), 20)

    def test_over_each_window_refuses_and_logs_nothing(self):
        for count, age, label in ((17, MINUTE, "10 minutes"), (57, 30 * MINUTE, "hour"), (147, 5 * HOUR, "24 hours")):
            with self.subTest(label):
                self.log.unlink(missing_ok=True)
                self.seed(count, age)
                r = self.run_count("4")
                self.assertEqual(r.returncode, 6, r.stderr)
                self.assertIn(label, r.stderr)
                self.assertEqual(self.logged(), count)

    def test_retry_time_is_when_the_whole_batch_fits(self):
        self.seed(10, 9 * MINUTE)
        self.seed(10, 2 * MINUTE)
        script = (
            f"const p=require({str(self.root / 'lib' / 'pace.js')!r});"
            "const n=Date.now();"
            "console.log([1,10,11].map(k=>Math.round((p.checkBudget(null,n,k).retryAt-n)/60000)).join())"
        )
        r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.stdout.strip(), "1,1,8", r.stderr)

    def test_block_marker_refuses(self):
        (self.session / "blocked.json").write_text("{}")
        r = self.run_count("1")
        self.assertEqual(r.returncode, 5)
        self.assertEqual(self.logged(), 0)

    def test_status_reports_without_logging(self):
        self.seed(3, 30 * MINUTE)
        r = self.run_count("--status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("0 of 20", r.stdout)
        self.assertIn("3 of 60", r.stdout)
        self.assertIn("3 of 150", r.stdout)
        self.assertEqual(self.logged(), 3)

    def test_rejects_a_bad_count(self):
        for args in ((), ("0",), ("-2",), ("2.5",), ("three",), ("21",), ("2", "3")):
            with self.subTest(args):
                self.assertEqual(self.run_count(*args).returncode, 1)
                self.assertEqual(self.logged(), 0)


if __name__ == "__main__":
    unittest.main()
