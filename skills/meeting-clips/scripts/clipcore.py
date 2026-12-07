"""Standard-library core of the meeting-clips renderer: timeline, privacy filter, spec checks.

make_clip.py imports this module and adds the parts that need third-party packages (Pillow,
pysubs2, stable-ts) and ffmpeg. Everything here runs without them, so the offline tests can import
it with a bare `python3`.

Times in a clip spec are SOURCE seconds, keyed by source. A spec with one `source` uses the key
"main"; a spec with `sources` names each one, and every timed item (cut, word, mute span, label,
panel, shot) may carry a `src` key, defaulting to the first source.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

MAIN = "main"
FPS = 30
VID_W, VID_H = 1080, 608
MAX_WORDS = 3

# Platform UI covers the bottom ~340 px and right ~140 px of a 9:16 Short, so nothing that must be
# read sits there. A 4:5 feed post (Nextdoor, Facebook) has no overlay, so its margins are even.
LAYOUTS = {
    "916": dict(W=1080, H=1920, src_y=46, vid_y=110, cap_y0=718, cap_y1=990, cap_size=124,
                label_top=False, panel_y0=1010, panel_y1=1600, img_y1=1800,
                mx=60, safe_r=140, unsafe_bottom=340),
    # 4:5 has no room for a caption band, so captions sit over the bottom of the video (usually
    # the backs of the audience) and the speaker label moves to the top of the video.
    "45": dict(W=1080, H=1350, src_y=20, vid_y=72, cap_y0=530, cap_y1=665, cap_size=104,
               label_top=True, panel_y0=700, panel_y1=1320, img_y1=1350,
               mx=60, safe_r=60, unsafe_bottom=0),
}

# Defaults are the campaign-site template's tokens and fonts, so a campaign with no brand file still
# gets clips that look like a site built from the template. The palette keys are the site.css custom
# properties; `video` colours name a palette key or give a hex.
DEFAULT_BRAND = {
    "name": "",
    "site": "",
    "palette": {
        "survey": "#EDF0EC", "paper": "#FFFFFF", "bayou": "#12343B", "bayou-soft": "#4A6268",
        "industrial": "#6B3FA0", "residential": "#F2C230", "deadline": "#C3202F", "cane": "#5E7F3A",
        "rule": "#C9D1CC",
    },
    "fonts": {"sans": "overpass", "serif": "source-serif-4"},
    "video": {
        "background": "bayou",
        "accent": "residential",
        "muted": "rule",
        "text": "paper",
        "caption_highlight": None,  # None keeps the pycaps word-focus orange box
        "bold": "overpass:800",
        "regular": "overpass:600",
    },
}
BRAND_PATH = Path.home() / ".claude" / "bayou-brand.md"


class SpecError(ValueError):
    pass


# ---------------------------------------------------------------- brand and venues

def parse_brand_md(text: str) -> dict:
    """The first ```json fenced block of a brand file, or {} if it has none."""
    m = re.search(r"```json\s*\n(.*?)\n```", text, re.S)
    if not m:
        return {}
    return json.loads(m.group(1))


def merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def load_brand(path: Path | None = None, spec: dict | None = None) -> tuple[dict, str]:
    """Brand settings and where they came from. A spec's `brand` block overrides the file."""
    path = Path(path) if path else BRAND_PATH
    brand, origin = DEFAULT_BRAND, "plugin defaults (campaign-site palette)"
    if path.exists():
        brand, origin = merge(brand, parse_brand_md(path.read_text())), str(path)
    if spec and isinstance(spec.get("brand"), dict):
        brand, origin = merge(brand, spec["brand"]), origin + " + spec"
    return brand, origin


def brand_color(brand: dict, role: str) -> str | None:
    """A `video` colour role as #RRGGBB, resolving palette names ("bayou") to their hex."""
    value = brand["video"].get(role)
    if value is None:
        return None
    if not value.startswith("#"):
        if value not in brand.get("palette", {}):
            raise SpecError(f"video.{role} names {value!r}, which is not in the brand palette")
        value = brand["palette"][value]
    hex_rgb(value)
    return value


def hex_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", v):
        raise SpecError(f"colour {value!r} is not #RRGGBB")
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


def find_venues(spec_dir: Path, levels: int = 3) -> Path | None:
    """The nearest venues.json in the spec's folder or up to `levels` folders above it."""
    d = spec_dir.resolve()
    for _ in range(levels + 1):
        p = d / "venues.json"
        if p.exists():
            return p
        if d.parent == d:
            break
        d = d.parent
    return None


def venue_presets(spec: dict, spec_dir: Path) -> dict:
    """Named crops for `shots[].box`, from an inline `presets` block or a venues.json."""
    presets = {}
    vpath = find_venues(spec_dir)
    if vpath:
        venues = json.loads(vpath.read_text()).get("venues", {})
        name = spec.get("venue")
        if name is None and len(venues) == 1:
            name = next(iter(venues))
        if name is not None:
            if name not in venues:
                raise SpecError(f"venue {name!r} not in {vpath} (has: {', '.join(venues) or 'none'})")
            presets.update(venues[name].get("presets", {}))
    elif spec.get("venue"):
        raise SpecError(f"spec names venue {spec['venue']!r} but no venues.json was found near {spec_dir}")
    presets.update(spec.get("presets", {}))
    return presets


# ---------------------------------------------------------------- spec structure

def sources(spec: dict) -> dict[str, dict]:
    """{key: {"path": str, "show_offset": float}} for every source in the spec."""
    if "sources" in spec:
        out = {}
        for k, v in spec["sources"].items():
            v = {"path": v} if isinstance(v, str) else dict(v)
            v.setdefault("show_offset", 0.0)
            out[k] = v
        if not out:
            raise SpecError("`sources` is empty")
        return out
    if "source" not in spec:
        raise SpecError("spec needs `source` or `sources`")
    return {MAIN: {"path": spec["source"], "show_offset": float(spec.get("show_offset", 0.0))}}


def default_src(spec: dict) -> str:
    return next(iter(sources(spec)))


def norm_cut(cut, dsrc: str) -> tuple[str, float, float]:
    if isinstance(cut, dict):
        return cut.get("src", dsrc), float(cut["from"]), float(cut["to"])
    if len(cut) == 3:
        return str(cut[2]), float(cut[0]), float(cut[1])
    return dsrc, float(cut[0]), float(cut[1])


def norm_span(span, dsrc: str) -> tuple[str, float, float]:
    """A mute span: [a, b], [a, b, "src"] or {"from", "to", "src"}."""
    return norm_cut(span, dsrc)


def load_words(spec: dict, root: Path) -> list[dict]:
    """Corrected words from one file or a list of files, each word tagged with its source."""
    dsrc = default_src(spec)
    refs = spec.get("words", [])
    refs = [refs] if isinstance(refs, (str, dict)) else refs
    words = []
    for ref in refs:
        if isinstance(ref, dict):
            path, src = ref["path"], ref.get("src", dsrc)
        else:
            path, src = ref, dsrc
        for w in json.loads((root / path).read_text()):
            words.append({"w": w["w"], "s": float(w["s"]), "e": float(w["e"]), "src": w.get("src", src)})
    return words


# ---------------------------------------------------------------- timeline

class Timeline:
    """Maps (source, source second) to output seconds across a list of cuts."""

    def __init__(self, cuts, dsrc: str = MAIN):
        self.cuts = [norm_cut(c, dsrc) for c in cuts]
        if not self.cuts:
            raise SpecError("spec has no cuts")
        self.offsets, t = [], 0.0
        for _, a, b in self.cuts:
            self.offsets.append(t)
            t += b - a
        self.total = t
        self.dsrc = dsrc

    def to_out(self, t: float, src: str | None = None):
        """(output time, cut index) of source t, or (None, None) if t was cut away."""
        src = src or self.dsrc
        for i, ((s, a, b), off) in enumerate(zip(self.cuts, self.offsets)):
            if s == src and a <= t <= b:
                return off + (t - a), i
        return None, None

    def clamp_out(self, t: float, src: str | None = None) -> float:
        """Output time of source t, snapping forward into the next cut of that source (for start times).

        Cuts from one source may run out of source order (a clip can quote a later remark first),
        so "next" means the earliest output time among this source's cuts that end after t.
        """
        src = src or self.dsrc
        best = None
        for (s, a, b), off in zip(self.cuts, self.offsets):
            if s != src or t > b:
                continue
            cand = off + max(0.0, t - a)
            if a <= t:
                return cand
            if best is None or a < best[0]:
                best = (a, cand)
        return best[1] if best else self.total

    def spans_out(self, s: float, e: float, src: str | None = None):
        src = src or self.dsrc
        out = []
        for (cs, a, b), off in zip(self.cuts, self.offsets):
            if cs != src:
                continue
            lo, hi = max(a, s), min(b, e)
            if lo < hi:
                out.append((off + lo - a, off + hi - a))
        return sorted(out)

    def show_time(self, i: int, srcs: dict) -> float:
        """Show time (official recording) of cut i's start."""
        s, a, _ = self.cuts[i]
        return a + float(srcs[s].get("show_offset", 0.0))


def overlaps_mute(w: dict, mutes: list[tuple[str, float, float]]) -> bool:
    # Any overlap at all drops the word: a name that straddles the edge of a mute span would
    # otherwise be captioned while its audio is half-silenced.
    return any(w["src"] == s and w["s"] < b and w["e"] > a for s, a, b in mutes)


def output_words(words: list[dict], tl: Timeline, mutes) -> list[dict]:
    """Corrected words moved onto the output timeline; muted and cut-away words dropped."""
    mutes = [norm_span(m, tl.dsrc) for m in mutes]
    out = []
    for w in words:
        if overlaps_mute(w, mutes):
            continue
        mid = (w["s"] + w["e"]) / 2
        _, ci = tl.to_out(mid, w["src"])
        if ci is None:
            continue
        _, a, b = tl.cuts[ci]
        off = tl.offsets[ci]
        text = w["w"].strip()
        if text:
            out.append(dict(word=" " + text, start=off + max(w["s"], a) - a,
                            end=off + min(w["e"], b) - a, cut=ci))
    return out


def group_by_pause(words: list[dict], gap: float = 0.6) -> list[list[dict]]:
    """Segments split at any pause over `gap` on the output timeline.

    A sub-second jump cut that drops a stutter leaves no pause, so its sentence stays together.
    """
    groups = []
    for w in words:
        if not groups or w["start"] - groups[-1][-1]["end"] > gap:
            groups.append([])
        groups[-1].append(w)
    return groups


def pycaps_transcript(words: list[dict]) -> dict:
    """Whisper-JSON transcript for `pycaps render --transcript-format whisper_json`."""
    segs = []
    for i, g in enumerate(group_by_pause(words)):
        ws = [dict(word=w["word"].strip(), start=round(w["start"], 3), end=round(w["end"], 3)) for w in g]
        segs.append(dict(id=i, text=" ".join(x["word"] for x in ws), start=ws[0]["start"],
                         end=ws[-1]["end"], words=ws))
    return dict(language="en", segments=segs)


def pycaps_layout(L: dict, line_ratio: float = 0.052) -> dict:
    """pycaps layout keys that put one caption line in the layout's caption band.

    pycaps centres a line across the full width and places it vertically by a fraction of the
    frame: for align "center", top = (H - h) * (offset + 0.5). One word-focus line is about 5% of
    the frame height tall, because pycaps scales its CSS with frame height.
    """
    W, H = L["W"], L["H"]
    side = max(L["mx"], L["safe_r"])
    h = line_ratio * H
    cy = (L["cap_y0"] + L["cap_y1"]) / 2
    return {"max_width_ratio": round((W - 2 * side) / W, 3),
            "vertical_align": {"align": "center", "offset": round((cy - h / 2) / (H - h) - 0.5, 4)}}


def shot_starts(spec: dict, tl: Timeline, presets: dict) -> list[tuple[float, list]]:
    """(output start, [x, y, width]) for each shot, hard cuts on the output timeline."""
    shots = spec.get("shots") or [{"from": tl.cuts[0][1], "box": "wide", "src": tl.cuts[0][0]}]
    starts = []
    for sh in shots:
        box = sh["box"]
        if isinstance(box, str):
            if box not in presets:
                raise SpecError(f"shot box {box!r} is not a preset (have: {', '.join(presets) or 'none'}); "
                                "name a venue or give [x, y, width]")
            box = presets[box]
        starts.append((tl.clamp_out(float(sh["from"]), sh.get("src")), list(box)))
    starts.sort(key=lambda x: x[0])
    starts[0] = (0.0, starts[0][1])
    return [st for k, st in enumerate(starts) if k == 0 or st[0] > starts[k - 1][0]]


# ---------------------------------------------------------------- validation

def validate(spec: dict, root: Path, words: list[dict] | None = None, presets: dict | None = None):
    """(errors, warnings) for a spec. Errors stop a render; warnings are for the editor to read."""
    errors, warns = [], []
    try:
        srcs = sources(spec)
        dsrc = default_src(spec)
        tl = Timeline(spec.get("cuts", []), dsrc)
    except (SpecError, KeyError, TypeError, ValueError) as e:
        return [str(e)], warns

    for k, s in srcs.items():
        if not (root / s["path"]).exists():
            errors.append(f"source {k!r} not found: {s['path']}")
    for i, (s, a, b) in enumerate(tl.cuts):
        if s not in srcs:
            errors.append(f"cut {i} names unknown source {s!r}")
        if not a < b:
            errors.append(f"cut {i} [{a}, {b}] does not run forward")
    for i in range(len(tl.cuts)):
        for j in range(i + 1, len(tl.cuts)):
            si, ai, bi = tl.cuts[i]
            sj, aj, bj = tl.cuts[j]
            if si == sj and ai < bj and aj < bi:
                errors.append(f"cuts {i} and {j} overlap in source {si!r}; a source second must map to one output time")

    def inside(t, src):
        return tl.to_out(t, src)[1] is not None

    refs = spec.get("words", [])
    refs = [refs] if isinstance(refs, (str, dict)) else refs
    for ref in refs:
        p = ref["path"] if isinstance(ref, dict) else ref
        if not (root / p).exists():
            errors.append(f"words file not found: {p}")

    mutes = []
    for m in spec.get("mute", []):
        s, a, b = norm_span(m, dsrc)
        mutes.append((s, a, b))
        if not a < b:
            errors.append(f"mute span [{a}, {b}] does not run forward")
        elif not tl.spans_out(a, b, s):
            warns.append(f"mute span [{a}, {b}] lies outside every cut (nothing to silence)")

    for lab in spec.get("labels", []):
        s = lab.get("src", dsrc)
        if not float(lab["from"]) < float(lab["to"]):
            errors.append(f"label {lab.get('text')!r} does not run forward")
        elif not tl.spans_out(float(lab["from"]), float(lab["to"]), s):
            errors.append(f"label {lab.get('text')!r} lies outside every cut")

    hook_dur = float(spec["hook"].get("dur", 2.5)) if spec.get("hook") else 0.0
    last = -1.0
    for i, p in enumerate(spec.get("panels", [])):
        s = p.get("src", dsrc)
        t = float(p["from"])
        if not inside(t, s):
            warns.append(f"panel {i} starts at {t} outside a cut; it shows from the next cut")
        out_t = max(hook_dur, tl.clamp_out(t, s))
        if out_t < last:
            errors.append(f"panel {i} ({p.get('label', '')[:40]!r}) is out of order on the output timeline")
        last = out_t
        if p.get("image") and not (root / p["image"]).exists():
            errors.append(f"panel {i} image not found: {p['image']}")
        if p.get("crop") and len(p["crop"]) != 4:
            errors.append(f"panel {i} crop must be [x, y, width, height]")

    for i, sh in enumerate(spec.get("shots", [])):
        if not inside(float(sh["from"]), sh.get("src", dsrc)):
            warns.append(f"shot {i} starts at {sh['from']} outside a cut; it starts at the next cut")
        box = sh.get("box")
        if isinstance(box, str) and presets is not None and box not in presets:
            errors.append(f"shot {i} box {box!r} is not a preset (have: {', '.join(presets) or 'none'})")
        if isinstance(box, list) and len(box) != 3:
            errors.append(f"shot {i} box must be a preset name or [x, y, width]")

    if hook_dur >= tl.total:
        errors.append(f"hook ({hook_dur}s) is as long as the clip ({tl.total:.2f}s)")
    if "end" not in spec:
        errors.append("spec has no `end` card")
    if "source_line" not in spec:
        warns.append("spec has no `source_line`; viewers won't see where the footage is from")
    if tl.total > 180:
        warns.append(f"clip runs {tl.total:.0f}s; YouTube treats vertical uploads over 3 minutes as long-form")

    if words is not None:
        for w in words:
            if overlaps_mute(w, mutes):
                continue
            for i, (s, a, b) in enumerate(tl.cuts):
                if w["src"] == s and w["s"] < b < w["e"]:
                    warns.append(f"cut {i} ends at {b} inside {w['w']!r} ({w['s']}-{w['e']}); "
                                 "check the audio envelope, Whisper word ends run early")
                if w["src"] == s and w["s"] < a < w["e"]:
                    warns.append(f"cut {i} starts at {a} inside {w['w']!r} ({w['s']}-{w['e']})")
        straddle = [w["w"] for w in words if overlaps_mute(w, mutes)
                    and any(w["src"] == s and (w["s"] < a or w["e"] > b) for s, a, b in mutes
                            if w["s"] < b and w["e"] > a)]
        if straddle:
            # The caption is dropped, but the part of the word outside the span would still be heard.
            errors.append(f"words straddle a mute edge and would be partly audible: {', '.join(straddle)}; "
                          "widen the span to cover each whole word")
    return errors, warns


# ---------------------------------------------------------------- describe

def clock(t: float) -> str:
    t = int(round(t))
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def describe(spec: dict, words: list[dict]) -> str:
    """A YouTube description draft: the clip's lines, each cut linked to the official recording."""
    srcs = sources(spec)
    tl = Timeline(spec["cuts"], default_src(spec))
    ow = output_words(words, tl, spec.get("mute", []))
    lines = ["Title (100 characters at most): <write; no future dates>", ""]
    if spec.get("hook"):
        lines += [spec["hook"]["text"], ""]
    lines.append("What was said:")
    for i, (s, a, b) in enumerate(tl.cuts):
        text = "".join(w["word"] for w in ow if w["cut"] == i).strip()
        label = next((lab["text"] for lab in spec.get("labels", [])
                      if lab.get("src", tl.dsrc) == s and float(lab["from"]) < b and float(lab["to"]) > a), "")
        show = tl.show_time(i, srcs)
        url = srcs[s].get("url") or spec.get("official_url")
        # Some hosts (Cablecast) have no time parameter; then the time alone is given per line.
        link = f" {url.replace('{t}', str(int(show)))}" if url and "{t}" in url else ""
        who = f"{label}: " if label else ""
        lines.append(f"- [{clock(show)}]{link} {who}“{text}”")
    end = spec.get("end", {})
    lines += [""] + end.get("title", []) + end.get("lines", [])
    if end.get("url"):
        u = end["url"]
        lines.append(u if u.startswith("http") else f"https://{u}")
    if spec.get("source_line"):
        lines += ["", f"Source: {spec['source_line']}"]
    full = spec.get("official_url")
    if full:
        bare = re.sub(r"[?&]t=\{t\}", "", full)
        lines.append(f"Full meeting: {bare}")
    lines += ["", "Check before posting: every line against the campaign fact base; dates in this text, "
              "never burned into the video; residents named nowhere."]
    return "\n".join(lines)
