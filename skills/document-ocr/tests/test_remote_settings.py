"""Where the remote OCR scripts find OCR_SSH_HOST and OCR_REMOTE_ROOT.

ssh, rsync and the keyring are stand-ins on PATH, so nothing leaves the machine.
"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "..", "lib")

FAKE_KEYRING = """#!/bin/sh
[ "$1" = get ] && [ -f "$FAKE_STORE/$3" ] && cat "$FAKE_STORE/$3"
"""
# Refuses every connection the way ssh does for an unknown host, after noting which host was asked for.
SSH_UNKNOWN_HOST = """#!/bin/sh
echo "$@" >>"$SSH_LOG"
echo "ssh: Could not resolve hostname" >&2
exit 255
"""
# Answers the probe as a provisioned box, then stops backend-remote.sh at its first command there.
SSH_READY = """#!/bin/sh
echo "$@" >>"$SSH_LOG"
case "$*" in
  *"mkdir -p"*) kill $PPID; exit 1 ;;
  *"bash -s"*)
    for c in surya_ocr olmocr chandra vllm nvidia-smi rsync python3 weights-dir "vllm-server(:8000)"; do
      echo "HAVE:$c"
    done
    echo DISK_FREE_KB:99999999; echo USERS:1 ;;
esac
"""


@unittest.skipIf(os.name == "nt", "the scripts and stand-ins are POSIX shell")
class RemoteSettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.bin = os.path.join(self.tmp, "bin")
        self.store = os.path.join(self.tmp, "store")
        self.creds = os.path.join(self.tmp, "bayou-credentials.md")
        self.log = os.path.join(self.tmp, "ssh.log")
        os.mkdir(self.bin)
        os.mkdir(self.store)
        self.command("keyring", FAKE_KEYRING)
        self.command("ssh", SSH_UNKNOWN_HOST)
        self.command("rsync", "#!/bin/sh\nexit 1\n")
        self.env = {k: v for k, v in os.environ.items() if k not in ("OCR_SSH_HOST", "OCR_REMOTE_ROOT")}
        self.env.update(PATH=os.pathsep.join([self.bin, os.path.dirname(sys.executable), os.environ["PATH"]]),
                        HOME=self.tmp, BAYOU_CREDENTIALS=self.creds, BAYOU_KEYRING="1",
                        FAKE_STORE=self.store, SSH_LOG=self.log)
        self.env.pop("BAYOU_KEYRING_CMD", None)

    def command(self, name, text):
        path = os.path.join(self.bin, name)
        with open(path, "w") as fh:
            fh.write(text)
        os.chmod(path, 0o755)

    def keyring(self, **values):
        for name, value in values.items():
            with open(os.path.join(self.store, name), "w") as fh:
                fh.write(value + "\n")

    def file(self, text):
        with open(self.creds, "w") as fh:
            fh.write(text)

    def run_script(self, name, *args, **env):
        return subprocess.run(["bash", os.path.join(LIB, name), *args], capture_output=True, text=True,
                              env=dict(self.env, **env), timeout=60)

    def ssh_calls(self):
        if not os.path.exists(self.log):
            return ""
        with open(self.log) as fh:
            return fh.read()

    def test_probe_reads_the_keyring(self):
        self.keyring(OCR_SSH_HOST="keyring-box")
        r = self.run_script("probe.sh")
        self.assertEqual(r.returncode, 1)
        self.assertIn("'keyring-box' did not resolve", r.stderr)

    def test_probe_still_reads_the_file(self):
        self.file("OCR_SSH_HOST: file-box\n")
        self.assertIn("'file-box' did not resolve", self.run_script("probe.sh").stderr)

    def test_environment_wins(self):
        self.keyring(OCR_SSH_HOST="keyring-box")
        self.assertIn("'env-box' did not resolve", self.run_script("probe.sh", OCR_SSH_HOST="env-box").stderr)

    def test_probe_without_a_host_says_how_to_set_one(self):
        r = self.run_script("probe.sh")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no OCR_SSH_HOST configured", r.stderr)
        self.assertIn("bayou_creds.py set OCR_SSH_HOST", r.stderr)
        self.assertEqual(self.ssh_calls(), "")

    def backend(self):
        pdf = os.path.join(self.tmp, "a.pdf")
        with open(pdf, "w") as fh:
            fh.write("%PDF-1.4\n")
        self.command("ssh", SSH_READY)
        return self.run_script("backend-remote.sh", pdf, os.path.join(self.tmp, "txt"), os.path.join(self.tmp, "w"))

    def test_backend_runs_on_the_keyring_host_and_root(self):
        self.keyring(OCR_SSH_HOST="keyring-box", OCR_REMOTE_ROOT="my-ocr")
        r = self.backend()
        self.assertIn("keyring-box mkdir -p 'my-ocr/runs/", self.ssh_calls(), r.stderr)

    def test_backend_root_defaults_to_ocr(self):
        self.keyring(OCR_SSH_HOST="keyring-box")
        r = self.backend()
        self.assertIn("keyring-box mkdir -p 'ocr/runs/", self.ssh_calls(), r.stderr)


if __name__ == "__main__":
    unittest.main()
