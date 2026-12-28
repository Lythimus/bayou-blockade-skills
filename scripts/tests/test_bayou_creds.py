import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import bayou_creds as bc  # noqa: E402

SAMPLE = textwrap.dedent("""\
    # Bayou credentials

    ## NRC ADAMS Public Search API

    Registration email: someone@example.org
    Password: hunter2hunter2

    NRC_ADAMS_KEY: abc123def456

    ## PACER (Public Access to Court Electronic Records)

    Auth endpoint: https://pacer.login.uscourts.gov/services/cso-auth
    Username: pacer-user
    Password: pacer-pass-9

    ## OSHA

    DOL_API_KEY: (add when available)
    - CAMPD_API_KEY: `quoted-key-1`
    CAMPD_API_KEY: second-entry-ignored
    AQS_EMAIL: monitor@example.org
    CAMPAIGN_SITE_ROOT: /srv/campaign site
    CTX_API_KEY: <key>

    ## CourtListener

    CourtListener token: 0123456789abcdef0123456789abcdef
    """)

FAKE_KEYRING = textwrap.dedent("""\
    #!%s
    import json, os, sys
    store = os.environ["FAKE_KEYRING_STORE"]
    data = json.load(open(store)) if os.path.exists(store) else {}
    if sys.argv[1] == "--list-backends":
        print("keyring.backends.fake.Keyring (priority: 5)")
        sys.exit(0)
    cmd, service, name = sys.argv[1:4]
    key = service + "/" + name
    if cmd == "get":
        if key not in data:
            sys.exit(1)
        print(data[key])
    elif cmd == "set":
        data[key] = sys.stdin.read().rstrip("\\n")
        json.dump(data, open(store, "w"))
    """) % sys.executable


def read(path):
    with open(path) as fh:
        return fh.read()


def load(path):
    return json.loads(read(path))


def dump(obj, path):
    with open(path, "w") as fh:
        json.dump(obj, fh)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "bayou-credentials.md")
        with open(self.path, "w") as fh:
            fh.write(SAMPLE)
        self.env = mock.patch.dict(os.environ, {"BAYOU_CREDENTIALS": self.path, "BAYOU_KEYRING": "0"})
        self.env.start()
        for name in ("NRC_ADAMS_KEY", "CAMPD_API_KEY", "DOL_API_KEY", "PACER_USERNAME"):
            os.environ.pop(name, None)
        bc._keyring_cache.clear()

    def tearDown(self):
        self.env.stop()
        bc._keyring_cache.clear()


class FileTests(Base):
    def test_values(self):
        v = bc.file_values()
        self.assertEqual(v["NRC_ADAMS_KEY"], "abc123def456")
        self.assertEqual(v["CAMPD_API_KEY"], "quoted-key-1")  # first entry wins, backticks dropped
        self.assertEqual(v["AQS_EMAIL"], "monitor@example.org")
        self.assertEqual(v["CAMPAIGN_SITE_ROOT"], "/srv/campaign site")
        self.assertEqual(v["PACER_USERNAME"], "pacer-user")
        self.assertEqual(v["PACER_PASSWORD"], "pacer-pass-9")
        self.assertEqual(v["COURTLISTENER_TOKEN"], "0123456789abcdef0123456789abcdef")

    def test_placeholders_are_unset(self):
        v = bc.file_values()
        self.assertNotIn("DOL_API_KEY", v)
        self.assertNotIn("CTX_API_KEY", v)

    def test_account_notes_are_not_names(self):
        names = [n for _, n, _, _ in bc.parse(SAMPLE)]
        self.assertNotIn("Password", names)
        notes = [s for _, n, v, s in bc.parse(SAMPLE) if n is None]
        self.assertTrue(any("NRC" in s and "Password" in s for s in notes))
        self.assertTrue(any("Registration email" in s for s in notes))

    def test_environment_wins(self):
        os.environ["NRC_ADAMS_KEY"] = "from-env"
        self.assertEqual(bc.get("NRC_ADAMS_KEY"), "from-env")

    def test_first_name_set_and_default(self):
        self.assertEqual(bc.get("DOL_API_KEY", "CAMPD_API_KEY"), "quoted-key-1")
        self.assertEqual(bc.get("NOPE_KEY", default="DEMO_KEY"), "DEMO_KEY")
        self.assertIsNone(bc.get("NOPE_KEY"))

    def test_file_set_replaces_in_place_and_appends(self):
        bc.file_set("DOL_API_KEY", "new-dol")
        bc.file_set("BRAND_NEW_KEY", "fresh")
        v = bc.file_values()
        self.assertEqual(v["DOL_API_KEY"], "new-dol")
        self.assertEqual(v["BRAND_NEW_KEY"], "fresh")
        text = read(self.path)
        self.assertIn("## OSHA\n\nDOL_API_KEY: new-dol", text)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_missing_file(self):
        os.environ["BAYOU_CREDENTIALS"] = os.path.join(self.tmp, "absent.md")
        self.assertEqual(bc.file_values(), {})
        self.assertIsNone(bc.get("NRC_ADAMS_KEY"))


@unittest.skipIf(os.name == "nt", "the fake keyring command is a POSIX script")
class KeyringTests(Base):
    def setUp(self):
        super().setUp()
        bindir = os.path.join(self.tmp, "bin")
        os.mkdir(bindir)
        exe = os.path.join(bindir, "keyring")
        with open(exe, "w") as fh:
            fh.write(FAKE_KEYRING)
        os.chmod(exe, 0o755)
        self.store = os.path.join(self.tmp, "store.json")
        os.environ.update({"PATH": bindir + os.pathsep + os.environ["PATH"], "BAYOU_KEYRING": "1",
                           "FAKE_KEYRING_STORE": self.store})

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            bc.main(list(args))
        return out.getvalue()

    def test_keyring_before_file(self):
        dump({"bayou/NRC_ADAMS_KEY": "from-keyring"}, self.store)
        self.assertEqual(bc.lookup("NRC_ADAMS_KEY"), ("from-keyring", "keyring"))
        self.assertEqual(bc.lookup("CAMPD_API_KEY"), ("quoted-key-1", "file"))

    def test_migrate_and_strip(self):
        out = self.run_cli("migrate", "--dry-run")
        self.assertIn("would copy", out)
        self.assertFalse(os.path.exists(self.store))
        out = self.run_cli("migrate", "--strip")
        stored = load(self.store)
        self.assertEqual(stored["bayou/PACER_PASSWORD"], "pacer-pass-9")
        self.assertNotIn("bayou/Password", stored)
        self.assertEqual(stored["bayou/CAMPAIGN_SITE_ROOT"], "/srv/campaign site")
        self.assertEqual(stored["bayou/AQS_EMAIL"], "monitor@example.org")
        text = read(self.path)
        self.assertNotIn("abc123def456", text)
        self.assertIn("NRC_ADAMS_KEY: (in keyring)", text)
        self.assertIn("Password: hunter2hunter2", text)  # account notes stay for the user
        self.assertIn("CAMPAIGN_SITE_ROOT: (in keyring)", text)
        self.assertEqual(bc.file_values().get("NRC_ADAMS_KEY"), None)
        bc._keyring_cache.clear()
        self.assertEqual(bc.get("NRC_ADAMS_KEY"), "abc123def456")
        self.assertNotIn("abc123def456", out)

    def test_migrate_keeps_a_different_keyring_value(self):
        dump({"bayou/NRC_ADAMS_KEY": "other"}, self.store)
        with self.assertRaises(SystemExit):
            self.run_cli("migrate", "--strip")
        self.assertEqual(load(self.store)["bayou/NRC_ADAMS_KEY"], "other")
        self.assertIn("abc123def456", read(self.path))

    def test_set_from_stdin(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "bayou_creds.py"), "set", "NEW_API_KEY"],
                           input="s3cret\n", capture_output=True, text=True, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(load(self.store)["bayou/NEW_API_KEY"], "s3cret")
        self.assertNotIn("s3cret", r.stdout)

    def test_set_replaces_a_setting_the_keyring_holds(self):
        """The keyring is read before the file, so a new value written to the file would be ignored."""
        dump({"bayou/OCR_SSH_HOST": "old-box"}, self.store)
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "bayou_creds.py"), "set", "OCR_SSH_HOST"],
                           input="new-box\n", capture_output=True, text=True, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(bc.lookup("OCR_SSH_HOST"), ("new-box", "keyring"))
        self.assertNotIn("OCR_SSH_HOST", read(self.path))

    def test_list_never_prints_values(self):
        dump({"bayou/NRC_ADAMS_KEY": "from-keyring"}, self.store)
        out = self.run_cli("list")
        self.assertIn("NRC_ADAMS_KEY", out)
        self.assertNotIn("from-keyring", out)
        self.assertNotIn("quoted-key-1", out)


class CliTests(Base):
    def test_get_exit_status(self):
        script = os.path.join(HERE, "..", "bayou_creds.py")
        ok = subprocess.run([sys.executable, script, "get", "DOL_API_KEY", "NRC_ADAMS_KEY"],
                            capture_output=True, text=True, env=os.environ.copy())
        self.assertEqual((ok.returncode, ok.stdout), (0, "abc123def456\n"))
        missing = subprocess.run([sys.executable, script, "get", "NOPE_KEY"], capture_output=True, text=True,
                                 env=os.environ.copy())
        self.assertEqual(missing.returncode, 1)
        self.assertEqual(missing.stdout, "")
        self.assertIn("NOPE_KEY not set", missing.stderr)

    def test_set_without_keyring_says_how_to_get_one(self):
        script = os.path.join(HERE, "..", "bayou_creds.py")
        env = dict(os.environ, BAYOU_KEYRING="1", PATH=os.path.join(self.tmp, "nobin"), HOME=self.tmp,
                   USERPROFILE=self.tmp)
        r = subprocess.run([sys.executable, script, "set", "NEW_API_KEY"], input="v-123\n",
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("uv tool install keyring", r.stderr)
        self.assertEqual(bc.file_values()["NEW_API_KEY"], "v-123")

    def test_env_quotes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            bc.main(["env", "CAMPAIGN_SITE_ROOT"])
        self.assertEqual(out.getvalue(), "export CAMPAIGN_SITE_ROOT='/srv/campaign site'\n")


class CopyTests(unittest.TestCase):
    def test_sibling_copies_match(self):
        """bayou-lab and scp-civics vendor this file; in a checkout beside them they must match."""
        mine = read(os.path.join(HERE, "..", "bayou_creds.py"))
        plugins = os.path.join(HERE, "..", "..", "..")
        for repo in ("bayou-lab", "scp-civics"):
            other = os.path.join(plugins, repo, "scripts", "bayou_creds.py")
            if os.path.exists(other):
                self.assertEqual(read(other), mine, "%s/scripts/bayou_creds.py differs" % repo)

    def test_template_names(self):
        names = bc.template_names()
        for n in ("PACER_USERNAME", "PACER_PASSWORD", "COURTLISTENER_TOKEN", "CAMPD_API_KEY", "OCR_SSH_HOST"):
            self.assertIn(n, names)


if __name__ == "__main__":
    unittest.main()
