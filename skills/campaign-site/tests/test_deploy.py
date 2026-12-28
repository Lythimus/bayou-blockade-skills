"""deploy.sh: where it finds the host, and that only --go uploads.

The script runs from a copied site folder in a throwaway home, with stand-ins for rsync and the
keyring, so nothing leaves the machine.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(HERE, "..", "templates", "deploy.sh")
CREDS = os.path.join(HERE, "..", "..", "..", "scripts", "bayou_creds.py")

FAKE_KEYRING = """#!/bin/sh
[ "$1" = get ] && [ -f "$FAKE_STORE/$3" ] && cat "$FAKE_STORE/$3"
"""
CHECKOUT = ".claude/plugins/bayou"
CACHED = ".claude/plugins/cache/some-market/bayou/1.2.0"


@unittest.skipIf(os.name == "nt", "deploy.sh and the stand-ins are POSIX shell")
class Deploy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.bin = os.path.join(self.home, "bin")
        self.store = os.path.join(self.home, "store")
        self.site = os.path.join(self.home, "my site")
        self.log = os.path.join(self.home, "rsync.log")
        for d in (self.bin, self.store, self.site):
            os.mkdir(d)
        shutil.copy(DEPLOY, self.site)
        self.write(os.path.join(self.site, "build.py"),
                   "import os\nos.makedirs('dist', exist_ok=True)\nopen('dist/index.html', 'w').write('x')\n")
        self.command("keyring", FAKE_KEYRING)
        self.command("rsync", '#!/bin/sh\necho "$@" >>"$RSYNC_LOG"\n')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CAMPAIGN_SITE_", "BAYOU_"))}
        self.env.update(PATH=os.pathsep.join([self.bin, os.path.dirname(sys.executable), os.environ["PATH"]]),
                        HOME=self.home, FAKE_STORE=self.store, RSYNC_LOG=self.log)

    def write(self, path, text):
        with open(path, "w") as fh:
            fh.write(text)

    def command(self, name, text):
        path = os.path.join(self.bin, name)
        self.write(path, text)
        os.chmod(path, 0o755)

    def install_plugin(self, where):
        d = os.path.join(self.home, where, "scripts")
        os.makedirs(d)
        shutil.copy(CREDS, d)

    def keyring(self, host="keyring-host", root="public_html/site"):
        self.write(os.path.join(self.store, "CAMPAIGN_SITE_SSH_HOST"), host + "\n")
        self.write(os.path.join(self.store, "CAMPAIGN_SITE_REMOTE_ROOT"), root + "\n")

    def deploy(self, *args, **env):
        return subprocess.run(["bash", os.path.join(self.site, "deploy.sh"), *args], capture_output=True,
                              text=True, env=dict(self.env, **env), timeout=60)

    def rsync_calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            return fh.read().splitlines()

    def test_dry_run_to_the_keyring_host(self):
        self.install_plugin(CHECKOUT)
        self.keyring()
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY RUN", r.stdout)
        [call] = self.rsync_calls()
        self.assertTrue(call.startswith("-n "), call)
        self.assertTrue(call.endswith("dist/ keyring-host:public_html/site/"), call)

    def test_go_uploads(self):
        self.install_plugin(CHECKOUT)
        self.keyring()
        self.assertEqual(self.deploy("--go").returncode, 0)
        [call] = self.rsync_calls()
        self.assertFalse(call.startswith("-n "), call)

    def test_installed_plugin_copy(self):
        self.install_plugin(CACHED)
        self.keyring()
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rsync_calls()[0].endswith("keyring-host:public_html/site/"))

    def test_credentials_file(self):
        self.install_plugin(CHECKOUT)
        self.write(os.path.join(self.home, ".claude", "bayou-credentials.md"),
                   "CAMPAIGN_SITE_SSH_HOST: file-host\nCAMPAIGN_SITE_REMOTE_ROOT: public_html\n")
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rsync_calls()[0].endswith("file-host:public_html/"))

    def test_environment_works_without_the_plugin(self):
        r = self.deploy(CAMPAIGN_SITE_SSH_HOST="env-host", CAMPAIGN_SITE_REMOTE_ROOT="www")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rsync_calls()[0].endswith("env-host:www/"))

    def test_unset_stops_before_build_and_rsync(self):
        self.install_plugin(CHECKOUT)
        self.write(os.path.join(self.store, "CAMPAIGN_SITE_SSH_HOST"), "keyring-host\n")
        r = self.deploy("--go")
        self.assertEqual(r.returncode, 2)
        self.assertIn("CAMPAIGN_SITE_REMOTE_ROOT", r.stderr)
        self.assertEqual(self.rsync_calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.site, "dist")))


if __name__ == "__main__":
    unittest.main()
