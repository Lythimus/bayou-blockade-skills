#!/usr/bin/env python3
"""Build the claude.ai package of a plugin from a commit.

Reads the commit, never the folder, so private files beside the plugin can't reach the zip. For each
skill, surfaces.csv (see classify.py) decides whether it ships as is, ships with its claude-ai.md at the
top, becomes a stub that hands the work to the user's computer, or is left out. The result uploads at
claude.ai > Customize > Plugins > Add > Upload plugin.

  python3 package.py --root PLUGIN --out bayou-claude-ai.zip        the "core" set
  python3 package.py --root PLUGIN --set all --out full.zip    everything not marked omit
  python3 package.py --root PLUGIN --list                      print the contents, write nothing

A committed `.claude-ai-exclude` at the plugin root leaves files out: one glob per line, matched against
the whole path (`*` crosses folders), `#` for comments. Use it for large files a skill can do without,
such as page images. Each skill that loses files says which folders, so Claude doesn't look for them.
"""
import argparse
import fnmatch
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import classify  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bayou_creds  # noqa: E402

# claude.com/docs/plugins/platform-support
MAX_FILES, MAX_BYTES = 5000, 200 * 1000 * 1000
PRIVATE_PATH = re.compile(
    r"(^|/)(\.context|\.session|\.pw-profile|\.git|\.env[^/]*|node_modules|roadmap|ROADMAP\.md|CLAUDE\.local\.md"
    r"|settings\.local\.json|bayou-credentials\.md|bayou-profile\.md|bayou-brand\.md|watchlist\.json|id_[a-z0-9]+"
    r"|[^/]*\.(pem|p12|key))(/|$)")
KEY_SHAPES = [("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
              ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
              ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
              ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"))]
KEY_ASSIGNED = re.compile(r"\b(%s)\b[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9+/_.-]{16,})" % classify.SECRET_NAME)
# Lines in the user's credentials file that are settings or public contacts, not secrets. An account
# email is often the campaign's published address, which skills quote on purpose.
NOT_SECRET = re.compile(r"URL|FORMAT|EMAIL|^DOL_OSHA|^YOUTUBE_|REMOTE_ROOT$")

NOTE = """## Running on claude.ai

This copy was packaged for claude.ai (chat and Duet). Where it differs from the steps below, this
section wins.

- Where a step names `AskUserQuestion`, ask in the chat. Where it names a sub-agent and you have no
  tool for one, do that step yourself, in order.
- In a scheduled run with nobody to answer, stop before anything that bills, downloads a large file or
  needs a CAPTCHA, and report what is waiting.
- `~/.claude/bayou-credentials.md` and `~/.claude/bayou-profile.md` are on the user's computer, not
  here. Never ask for a key, a password or a home address in the chat.
- If code can't reach a site, or a program is missing, say which one. Don't fill the gap from memory.
- Duet has no `tesseract` or `playwright`.
- In chat, files don't survive into a new conversation. Don't count on one from an earlier chat.
- A skill named here that you don't have is only in the full plugin. Say so, and offer to hand that
  step to Claude Code on the user's computer.
"""
UNTESTED = """- This skill has not been compared with its Claude Code version yet. Say so when you report
  results, and link each source so the user can check it.
"""
STUB = """---
name: %s
description: %s
---

# %s: runs on the user's computer

This skill doesn't run on claude.ai. Don't try to reproduce it here or answer from memory.

%s

To hand it over, offer to start a Claude Code session on the user's computer (it must be awake and signed
in) and tell that session to use `%s:%s`. If you can't start one, give the user the request as text to
paste. Report what comes back as that session's result, with its caveats.
"""


class Refused(Exception):
    """The package would be wrong or would publish something private."""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, stdout=subprocess.PIPE).stdout


def committed_files(root, ref):
    with tarfile.open(fileobj=io.BytesIO(git(root, "archive", "--format=tar", ref))) as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


def read_secrets(path=Path.home() / ".claude/bayou-credentials.md"):
    """{name: value} from the user's own credentials file, so a pasted real value can be recognized."""
    found = re.findall(r"^([A-Z][A-Z0-9_]+|Password|CourtListener token):[ \t]*(\S+)", path.read_text(), re.M) \
        if path.exists() else []
    # Values moved into the OS keyring are no longer in the file, so ask the keyring for them too.
    if bayou_creds.keyring_backend():
        found += [(n, bayou_creds.keyring_get(n) or "") for n in bayou_creds.template_names()]
    return {k: v for k, v in found if len(v) >= 8 and not NOT_SECRET.search(k) and not v.startswith(("<", "("))}


def check_private(files, secrets):
    for name, data in files.items():
        if PRIVATE_PATH.search(name):
            raise Refused("%s must not be published" % name)
        if name.startswith("bin/"):
            raise Refused("%s: claude.ai refuses a plugin with a top-level bin/ directory" % name)
        text = data.decode("utf-8", "replace")
        for label, pat in KEY_SHAPES:
            if pat.search(text):
                raise Refused("%s contains a %s" % (name, label))
        # Test fixtures hold made-up keys and are never packaged; real values are still checked below.
        for m in () if "/tests/" in name else KEY_ASSIGNED.finditer(text):
            # A real key mixes digits with letters; YOUR_API_KEY_HERE and os.environ.get don't.
            if re.search(r"\d", m.group(2)) and re.search(r"[A-Za-z]", m.group(2)):
                raise Refused("%s seems to hold a value for %s" % (name, m.group(1)))
        for key, value in secrets.items():
            if value in text:
                raise Refused("%s contains the real value of %s" % (name, key))


def exclusions(files):
    """Glob patterns from the committed .claude-ai-exclude; [] when there is none."""
    text = files.get(".claude-ai-exclude", b"").decode()
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def excluded(name, patterns):
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def rewrite(text, row, overlay, missing=()):
    """The skill with its packaged description, and the claude.ai note above its first heading."""
    head, body = re.match(r"(---\n.*?\n---\n)(.*)", text, re.S).groups()
    if row["short_description"]:
        new = "description: " + json.dumps(row["short_description"], ensure_ascii=False)
        head, n = re.subn(r"^description:.*$", lambda m: new, head, count=1, flags=re.M)
        if n != 1:
            raise Refused("%s: no one-line description to replace" % row["skill"])
    note = NOTE + ("" if row["tested"] else UNTESTED)
    if missing:
        note += ("- This copy leaves out %s to save space. Where a step below opens a file there, say it is "
                 "only in the Claude Code copy and work from the text instead.\n"
                 % ", ".join("`%s/`" % m for m in missing))
    if overlay:
        note += "\n" + overlay.strip() + "\n"
    return head + "\n" + note + "\n" + body.lstrip("\n")


def build(root, ref="HEAD", which="core", secrets=None, max_files=MAX_FILES, max_bytes=MAX_BYTES):
    """The zip as bytes. Raises Refused rather than build something wrong."""
    root = Path(root)
    files = committed_files(root, ref)
    if "surfaces.csv" not in files:
        raise Refused("surfaces.csv is not in %s; commit it first" % ref)
    check_private(files, read_secrets() if secrets is None else secrets)
    guard = root / "scripts/check-public.sh"
    if guard.exists():
        p = subprocess.run([str(guard)], cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode:
            raise Refused("scripts/check-public.sh failed:\n" + p.stdout.decode("utf-8", "replace"))

    # Lint the commit, not the folder: the two can differ.
    with tempfile.TemporaryDirectory() as td:
        for name, data in files.items():
            if name.startswith("skills/") or name == "surfaces.csv":
                p = Path(td) / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
        problems = classify.lint(td)
        needs = {n: classify.scan(td, n)["needs"] for n in classify.skill_names(td)}
    if problems:
        raise Refused("surfaces.csv and the skills disagree:\n" + "\n".join(problems))

    rows = classify.parse_rows(files["surfaces.csv"].decode())
    patterns = exclusions(files)
    for name in files:
        if excluded(name, patterns) and (name.endswith("/SKILL.md") or name.startswith(".claude-plugin/")
                                         or name == "surfaces.csv"):
            raise Refused("%s matches .claude-ai-exclude but the package needs it" % name)
    manifest = json.loads(files[".claude-plugin/plugin.json"])
    chosen = [n for n, r in rows.items() if n != "_plugin" and r["action"] != "omit"
              and (which == "all" or r["set"] == which)]
    if not chosen:
        raise Refused("no skill is in the %r set" % which)
    out = {}

    def copy_support(skill):
        for name, data in files.items():
            rel = name[len("skills/%s/" % skill):]
            if name.startswith("skills/%s/" % skill) and rel not in ("SKILL.md", "claude-ai.md") \
                    and "tests" not in rel.split("/")[:-1] and not excluded(name, patterns):
                out[name] = data

    support, queue = set(), []
    for skill in chosen:
        row, path = rows[skill], "skills/%s/SKILL.md" % skill
        if row["action"] == "handoff":
            own = classify.unquote(classify.frontmatter(files[path].decode())["description"])
            desc = row["short_description"] or own
            out[path] = (STUB % (skill, json.dumps(desc, ensure_ascii=False), skill, row["handoff"].strip(),
                                 manifest["name"], skill)).encode()
            continue
        overlay = files.get("skills/%s/claude-ai.md" % skill, b"").decode()
        missing = sorted({n.rsplit("/", 1)[0][len("skills/%s/" % skill):] for n in files
                          if n.startswith("skills/%s/" % skill) and excluded(n, patterns)})
        out[path] = rewrite(files[path].decode(), row, overlay, missing).encode()
        copy_support(skill)
        queue += needs[skill]
    for name, data in files.items():
        if re.fullmatch(r"references/[^/]+\.md", name):
            queue += [s for s in re.findall(r"skills/([a-z0-9-]+)/", data.decode("utf-8", "replace")) if s in needs]
    # A shipped skill runs scripts that live in other skills' folders. Bring those files along, without
    # the other SKILL.md, so nothing dangles and the package still lists only the chosen skills.
    shipped = {s for s in chosen if rows[s]["action"] != "handoff"}
    while queue:
        skill = queue.pop()
        if skill not in support and skill not in shipped:
            support.add(skill)
            copy_support(skill)
            queue += needs[skill]

    for name, data in files.items():
        if (name.startswith(("references/", "assets/", "agents/")) or name == "LICENSE"
                or re.fullmatch(r"[^/]+\.example\.md", name)) and not excluded(name, patterns):
            out[name] = data
    manifest["description"] = rows["_plugin"]["short_description"]
    out[".claude-plugin/plugin.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    commit = git(root, "rev-parse", "--short", ref).decode().strip()
    out["README.md"] = ("# %s for claude.ai\n\n%s\n\nVersion %s, %d skills, built from commit %s by "
                        "`scripts/claude-ai/package.py`. Generated: edit the plugin, not this copy.\n"
                        % (manifest["name"], manifest["description"], manifest["version"], len(chosen), commit)).encode()

    total = sum(map(len, out.values()))
    if len(out) > max_files or total > max_bytes:
        raise Refused("%d files and %.1f MB; the limit is %d files and %d MB"
                      % (len(out), total / 1e6, max_files, max_bytes / 1e6))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(out):
            info = zipfile.ZipInfo(name, (2000, 1, 1, 0, 0, 0))  # fixed, so equal input gives equal bytes
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if name.endswith(".sh") else 0o644) << 16
            z.writestr(info, out[name])
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(classify.BAYOU), help="plugin root (default: bayou)")
    ap.add_argument("--ref", default="HEAD", help="commit to package")
    ap.add_argument("--set", default="core", dest="which", help='"core" or "all"')
    ap.add_argument("--out")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if not a.out and not a.list:
        ap.error("give --out or --list")
    try:
        data = build(a.root, a.ref, a.which)
    except Refused as e:
        sys.exit("Refused: %s" % e)
    if git(a.root, "status", "--porcelain").strip():
        print("Note: uncommitted changes are not in this package.", file=sys.stderr)
    z = zipfile.ZipFile(io.BytesIO(data))
    if a.list:
        print("\n".join(z.namelist()))
    if a.out:
        Path(a.out).write_bytes(data)
    print("%d skills, %d files, %.1f MB zipped%s"
          % (sum(bool(re.fullmatch(r"skills/[^/]+/SKILL\.md", n)) for n in z.namelist()), len(z.namelist()),
             len(data) / 1e6, " -> " + a.out if a.out else ""), file=sys.stderr)


if __name__ == "__main__":
    main()
