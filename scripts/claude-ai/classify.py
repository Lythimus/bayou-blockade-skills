#!/usr/bin/env python3
"""Draft and check surfaces.csv, the record of where each skill of a plugin can run.

surfaces.csv sits at the plugin's root, one row per skill, plus a `_plugin` row whose
short_description describes the packaged plugin. `hosts`, `keys`, `programs` and `needs` are read from
the skill's code and refreshed by --update. The other columns are decided by a person and never
overwritten:

  tier               0 text and local files; 1 public web data; 2 needs a key; 3 browser, CAPTCHA or
                     login; 4 only on the user's computer
  action             ship; ship+overlay (has a claude-ai.md); handoff (a stub that says what to ask the
                     computer for); omit
  set                "core" puts the skill in the first package
  short_description  replaces the SKILL.md description in the package; blank keeps the original
  handoff            for handoff rows: what the stub tells Claude to do
  tested             date and outcome of the last comparison between Claude Code and claude.ai

Usage:
  python3 classify.py [--root PLUGIN]            print a summary by tier and action
  python3 classify.py [--root PLUGIN] --update   add missing rows and refresh the four code columns
  python3 classify.py [--root PLUGIN] --lint     exit 1 if the file and the skills disagree
"""
import argparse
import ast
import collections
import csv
import importlib.util
import re
import sys
from pathlib import Path

BAYOU = Path(__file__).resolve().parents[2]
COLUMNS = ["skill", "tier", "action", "set", "hosts", "keys", "programs", "needs",
           "short_description", "handoff", "tested"]
CODE_COLUMNS = ("hosts", "keys", "programs", "needs")
ACTIONS = {"ship", "ship+overlay", "handoff", "omit"}
TIERS = {"0", "1", "2", "3", "4"}
MAX_DESCRIPTION = 1024  # claude.com/docs/skills/how-to
MAX_PLUGIN_DESCRIPTION = 500  # claude.ai upload error, 2026-12-13
# claude.ai refuses a skill whose description holds anything shaped like an XML tag ("<stem>").
# A bare "<" followed by a space is not a tag.
TAG = re.compile(r"<[A-Za-z!/?][^<>\s]*>?")

# curl, git and python3 are left out: every environment that can run a script at all has them.
PROGRAMS = {"pdftotext", "pdftoppm", "pdfinfo", "pdfimages", "tesseract", "ocrmypdf", "ffmpeg", "ffprobe",
            "magick", "soffice", "pandoc", "xelatex", "lualatex", "uv", "uvx", "node", "npx", "npm", "jq", "rg",
            "rsync", "ssh", "scp", "docker", "conda", "az", "ogr2ogr", "gdalinfo", "gdal_translate", "gdalwarp",
            "whisper", "whisper-cli", "yt-dlp", "pycaps", "osascript", "pbcopy", "open"}
# Addresses that appear in code without being contacted for data.
NOT_HOSTS = re.compile(r"(^|\.)(example\.(com|org|gov)|w3\.org|localhost|schemas\..*|json-schema\.org)$|^[\d.]+$")
URL = re.compile(r"https?://([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
FENCE = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```", re.S | re.M)
SECRET_NAME = r"[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|USERNAME|EMAIL|CLIENT_ID)"
ENV_READ = re.compile(r"(?:environ(?:\.get)?\s*[\[(]\s*|getenv\(\s*|process\.env\.)[\"']?(%s)\b" % SECRET_NAME)
COMMAND = r"(?:^|[|;&(`]|\$\(|\bxargs |\bsudo |\bexec |\bdo |\bthen )\s*(?:[A-Z_]+=\S+ )*(%s)(?=\s|$)"


def template_keys():
    text = (BAYOU / "bayou-credentials.example.md").read_text()
    names = set(re.findall(r"^([A-Z][A-Z0-9_]+):", text, re.M)) | {"COURTLISTENER_TOKEN"}
    return {n for n in names if not n.endswith("_URL")}


def frontmatter(text):
    """Top-level keys of the YAML frontmatter, values exactly as written. {} when there is none."""
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return {}
    out = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return out
        if line and not line[0].isspace() and ":" in line:
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip()
    return {}


def unquote(v):
    if len(v) > 1 and v[0] == v[-1] == '"':
        return v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if len(v) > 1 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def skill_names(root):
    return sorted(p.parent.name for p in Path(root).glob("skills/*/SKILL.md"))


def skill_files(root, skill):
    base = Path(root) / "skills" / skill
    skip = {"tests", "node_modules", "__pycache__", "cache", "data"}
    for p in sorted(base.rglob("*")):
        if p.is_file() and not skip & set(p.relative_to(base).parts[:-1]):
            yield p


# The plugin's own top-level modules. Skill code imports them inside try/except ImportError, so a
# skill folder packaged alone still runs without them.
PLUGIN_MODULES = {"bayou_creds"}


def third_party_imports(source, local):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            mods.add(node.module.split(".")[0])
    return {m for m in mods - local - PLUGIN_MODULES if not _is_stdlib(m)}


def _is_stdlib(mod):
    if mod in sys.builtin_module_names or mod in {"tomllib", "zoneinfo", "__future__"}:
        return True
    try:
        spec = importlib.util.find_spec(mod)
    except (ImportError, ValueError):
        return False
    where = (spec and spec.origin) or ""
    return bool(spec) and "site-packages" not in where and "dist-packages" not in where


def scan(root, skill):
    """What the skill's code contacts, reads and runs. Prose is ignored, except for paths into other skills."""
    root = Path(root)
    others = set(skill_names(root)) - {skill}
    files = list(skill_files(root, skill))
    local = {p.stem for p in files if p.suffix == ".py"} | {p.parent.name for p in files if p.suffix == ".py"}
    # Scripts import modules from sibling skills by putting the sibling's folder on sys.path.
    local |= {p.stem for o in others for p in (root / "skills" / o).rglob("*.py")}
    known = template_keys()
    hosts, keys, programs, needs = set(), set(), set(), set()
    for p in files:
        text = p.read_text(errors="replace")
        if p.suffix == ".md":
            needs |= {o for o in re.findall(r"(?:skills|\.\.)/([a-z0-9-]+)/", text) if o in others}
            code = "\n".join(FENCE.findall(text))
        elif p.suffix in {".py", ".js", ".mjs", ".sh"}:
            code = text
            needs |= {o for o in re.findall(r"(?:skills|\.\.)/([a-z0-9-]+)/", text) if o in others}
            needs |= {o for o in re.findall(r"/\s*[\"']([a-z0-9-]+)[\"']", text) if o in others}
        else:
            continue
        hosts |= {h.lower() for h in URL.findall(code) if not NOT_HOSTS.search(h.lower())}
        # Comments mention other skills' keys; docs name their own in backticks as often as in a block.
        key_text = re.sub(r"^\s*(?:#|//).*$", "", code, flags=re.M)
        if p.suffix == ".md":
            key_text += "\n" + "\n".join(re.findall(r"`([^`\n]+)`", text))
        keys |= {k for k in re.findall(r"\b[A-Z][A-Z0-9_]{4,}\b", key_text) if k in known}
        keys |= set(ENV_READ.findall(code))
        if p.suffix == ".py":
            programs |= {"py:" + m for m in third_party_imports(text, local)}
            programs |= {x for x in re.findall(r"[\"']([a-z0-9_-]+)[\"']", code)
                         if x in PROGRAMS and re.search(r"subprocess|shutil\.which|os\.system", code)
                         and re.search(r"(?:\[\s*|which\(\s*)[\"']%s[\"']" % re.escape(x), code)}
        elif p.suffix in {".js", ".mjs"}:
            programs.add("node")
            programs |= {"playwright"} if re.search(r"[\"']playwright[\"'-]", code) else set()
        if p.suffix in {".sh", ".md"}:
            pat = COMMAND % "|".join(sorted(map(re.escape, PROGRAMS), key=len, reverse=True))
            programs |= set(re.findall(pat, code, re.M))
    return {"hosts": sorted(hosts), "keys": sorted(keys), "programs": sorted(programs), "needs": sorted(needs)}


def read_rows(root):
    path = Path(root) / "surfaces.csv"
    if not path.exists():
        return {}
    return parse_rows(path.read_text())


def parse_rows(text):
    return collections.OrderedDict((r["skill"], r) for r in csv.DictReader(text.splitlines(keepends=True)))


def write_rows(root, rows):
    order = sorted(rows.values(), key=lambda r: (r["skill"] != "_plugin", r["skill"]))
    with open(Path(root) / "surfaces.csv", "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(order)


def update(root):
    rows = read_rows(root)
    for name in ["_plugin"] + skill_names(root):
        r = rows.setdefault(name, dict.fromkeys(COLUMNS, ""))
        r["skill"] = name
        if name != "_plugin":
            r.update({k: " ".join(v) for k, v in scan(root, name).items()})
    write_rows(root, rows)
    return rows


def lint(root):
    """Problems that would make the package wrong. A list of strings, empty when clean."""
    root, out = Path(root), []
    rows, names = read_rows(root), skill_names(root)
    plugin_desc = rows.get("_plugin", {}).get("short_description", "")
    if not plugin_desc:
        out.append("_plugin: needs a short_description")
    elif len(plugin_desc) > MAX_PLUGIN_DESCRIPTION:
        out.append("_plugin: short_description is %d characters, over %d"
                   % (len(plugin_desc), MAX_PLUGIN_DESCRIPTION))
    out += ["%s: row but no skill" % n for n in rows if n != "_plugin" and n not in names]
    for name in names:
        r = rows.get(name)
        if r is None:
            out.append("%s: no row in surfaces.csv" % name)
            continue
        if r["tier"] not in TIERS:
            out.append("%s: tier %r is not 0-4" % (name, r["tier"]))
        if r["action"] not in ACTIONS:
            out.append("%s: action %r is not one of %s" % (name, r["action"], ", ".join(sorted(ACTIONS))))
        for key in scan(root, name)["keys"]:
            if key not in r["keys"].split():
                out.append("%s: uses %s, which its row doesn't list (run --update)" % (name, key))
        overlay = (root / "skills" / name / "claude-ai.md").exists()
        if r["action"] == "ship+overlay" and not overlay:
            out.append("%s: action ship+overlay but no claude-ai.md" % name)
        if overlay and r["action"] != "ship+overlay":
            out.append("%s: has claude-ai.md but action is %s" % (name, r["action"]))
        if r["action"] == "handoff" and not r["handoff"]:
            out.append("%s: handoff needs the text the stub gives Claude" % name)
        if r["action"] != "omit":
            own = unquote(frontmatter((root / "skills" / name / "SKILL.md").read_text()).get("description", ""))
            used = r["short_description"] or own
            if len(used) > MAX_DESCRIPTION:
                out.append("%s: description is %d characters, over %d; write a short_description"
                           % (name, len(used), MAX_DESCRIPTION))
            tag = TAG.search(used)
            if tag:
                out.append("%s: description contains %s, which claude.ai refuses as an XML tag; "
                           "write a short_description" % (name, tag.group()))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(BAYOU), help="plugin root (default: bayou)")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--lint", action="store_true")
    a = ap.parse_args()
    if a.update:
        print("%d rows written to %s" % (len(update(a.root)) - 1, Path(a.root) / "surfaces.csv"))
    if a.lint:
        problems = lint(a.root)
        print("\n".join(problems) or "surfaces.csv: clean")
        sys.exit(1 if problems else 0)
    if not a.update:
        rows = [r for n, r in read_rows(a.root).items() if n != "_plugin"]
        for (tier, action), n in sorted(collections.Counter((r["tier"], r["action"]) for r in rows).items()):
            print("tier %s  %-13s %d" % (tier or "?", action or "(undecided)", n))
        print("core set: %d; compared on claude.ai: %d; total: %d"
              % (sum(r["set"] == "core" for r in rows), sum(bool(r["tested"]) for r in rows), len(rows)))


if __name__ == "__main__":
    main()
