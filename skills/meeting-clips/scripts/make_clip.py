#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["stable-ts", "pysubs2", "pillow", "fonttools", "brotli"]
# ///
"""Render captioned short clips (9:16 and 4:5) from a public-meeting recording.

Existing tools do the work: stable-ts regroups word timestamps into caption lines and writes the
SRT, pycaps burns word-focus captions (or pysubs2 writes libass captions as a fallback), Pillow
draws the hook, panel and end-card stills, and ffmpeg cuts, crops, mutes and composites.

    uv run make_clip.py fonts [--from SITE.woff2]            # static TTFs for the brand font, once
    uv run make_clip.py words WHISPER.json START END [--src KEY] > words/NAME.json   # then correct text
    uv run make_clip.py envelope SOURCE TIME                  # where a word really ends
    uv run make_clip.py check clips/NAME.json                 # validate before rendering
    uv run make_clip.py render clips/NAME.json [--format 916|45|both] [--frames 1,8] [--out-dir DIR]
    uv run make_clip.py sheet out/NAME-916.mp4 --band 916     # caption-band strip to check motion
    uv run make_clip.py probe out/NAME-916.mp4                # size, fps, loudness
    uv run make_clip.py describe clips/NAME.json              # YouTube description draft

The clip spec format is in templates/clip.example.json; brand settings come from
~/.claude/bayou-brand.md (templates/brand.example.md); shot presets from the nearest venues.json.
ffmpeg must have libass for `render`; set $FFMPEG to such a build. pycaps is found through $PYCAPS.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import clipcore as cc  # noqa: E402

SKILL = HERE.parent
PYCAPS_TEMPLATE = SKILL / "pycaps" / "word-focus"
FONT_CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "bayou" / "meeting-clips" / "fonts"
FONTSOURCE = "https://cdn.jsdelivr.net/fontsource/fonts/{family}:vf@latest/latin-wght-normal.woff2"
WEIGHT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
                600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}

# ---------------------------------------------------------------- tools


def ffmpeg_bin(need_ass: bool = True) -> str:
    exe = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not exe:
        sys.exit("ffmpeg not found; set $FFMPEG")
    if need_ass:
        filters = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        if not re.search(r"\sass\s", filters):
            sys.exit(f"{exe} has no libass 'ass' filter. Homebrew's ffmpeg lacks it; create a conda-forge build "
                     "(conda create -n video -c conda-forge ffmpeg) and set $FFMPEG to its ffmpeg.")
    return exe


def pycaps_bin() -> str:
    exe = os.environ.get("PYCAPS") or shutil.which("pycaps")
    if not exe:
        sys.exit("pycaps not found; set $PYCAPS or install it (references/pycaps.md), or use --captioner ass")
    return exe


def pycaps_preset_resources(exe: str) -> Path:
    """The installed pycaps word-focus resources folder (its font), so the plugin ships no binary."""
    first = Path(exe).read_text(errors="ignore").splitlines()[0] if Path(exe).is_file() else ""
    py = first[2:].strip().split()[0] if first.startswith("#!") else sys.executable
    out = subprocess.run([py, "-c", "import os, pycaps; print(os.path.dirname(pycaps.__file__))"],
                         capture_output=True, text=True)
    res = Path(out.stdout.strip()) / "template" / "preset" / "word-focus" / "resources"
    if out.returncode or not res.is_dir():
        sys.exit(f"could not find pycaps's word-focus resources through {py}: {out.stderr.strip()[-300:]}")
    return res


# ---------------------------------------------------------------- brand

class Style:
    def __init__(self, brand: dict):
        self.bg, self.accent, self.muted, self.text = (
            cc.hex_rgb(cc.brand_color(brand, r)) for r in ("background", "accent", "muted", "text"))
        self.highlight = cc.brand_color(brand, "caption_highlight")
        self.bold = resolve_font(brand["video"]["bold"])
        self.regular = resolve_font(brand["video"]["regular"])

    def family(self, path: Path) -> str:
        from PIL import ImageFont
        return ImageFont.truetype(str(path), 20).getname()[0]


def font_file(family: str, weight: int) -> Path:
    name = family.title().replace(" ", "").replace("-", "")
    return FONT_CACHE / f"{name}-{WEIGHT_NAMES.get(weight, str(weight))}.ttf"


def resolve_font(ref: str) -> Path:
    """A brand font: "family:weight" from the font cache, or a path to a static TTF/OTF."""
    m = re.fullmatch(r"([a-z0-9-]+):(\d{3})", ref)
    if m:
        p = font_file(m.group(1), int(m.group(2)))
        if not p.exists():
            sys.exit(f"{p} is missing; run `make_clip.py fonts --family {m.group(1)}` once")
        return p
    p = Path(ref).expanduser()
    if not p.exists():
        sys.exit(f"brand font not found: {ref}")
    return p


def fonts_cmd(family: str, weights: list[int], src: Path | None):
    """Instance static TTFs from a variable font. libass can't load woff2 or pick a variable weight."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    if src is None:
        url = FONTSOURCE.format(family=family)
        src = FONT_CACHE / f"{family}-vf.woff2"
        print(f"fetching {url}", file=sys.stderr)
        with urllib.request.urlopen(url, timeout=60) as r:
            src.write_bytes(r.read())
    pretty = family.replace("-", " ").title()
    for wt in weights:
        f = TTFont(str(src))
        if "fvar" not in f:
            sys.exit(f"{src} is not a variable font; give static TTF paths in the brand file instead")
        inst = instancer.instantiateVariableFont(f, {"wght": wt})
        style = WEIGHT_NAMES.get(wt, str(wt))
        fam = f"{pretty} {style}"
        names = inst["name"]
        for rec in list(names.names):
            if rec.nameID in (16, 17, 21, 22, 25):
                names.removeNames(nameID=rec.nameID)
        for nid, val in ((1, fam), (2, "Regular"), (4, fam), (6, fam.replace(" ", "-"))):
            names.setName(val, nid, 3, 1, 0x409)
            names.setName(val, nid, 1, 0, 0)
        inst.flavor = None
        out = font_file(family, wt)
        inst.save(str(out))
        print(out)


# ---------------------------------------------------------------- stills

def font(path: Path, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(path), size)


def wrap(text: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if f.getlength(trial) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_lines(d, lines, f, x, y, fill, gap=1.18) -> int:
    for line in lines:
        d.text((x, y), line, font=f, fill=fill)
        y += int(f.size * gap)
    return y


def text_width(L) -> int:
    return L["W"] - L["mx"] - max(L["mx"], L["safe_r"])


def base(L, st: Style, source_line: str):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (L["W"], L["H"]), st.bg)
    ImageDraw.Draw(img).text((L["mx"], L["src_y"]), source_line, font=font(st.regular, 32), fill=st.muted)
    return img


def hook_still(L, st, spec, text: str):
    from PIL import ImageDraw
    img = base(L, st, spec.get("source_line", ""))
    d = ImageDraw.Draw(img)
    f = font(st.bold, 78)
    lines = wrap(text, f, text_width(L))
    h = len(lines) * int(f.size * 1.18)
    y = L["panel_y0"] + max(0, (L["panel_y1"] - L["panel_y0"] - h) // 2)
    d.rectangle([L["mx"], y - 34, L["mx"] + 120, y - 24], fill=st.accent)
    draw_lines(d, lines, f, L["mx"], y, st.text)
    return img


def panel_still(L, st, spec, panel: dict, root: Path):
    from PIL import Image, ImageDraw
    img = base(L, st, spec.get("source_line", ""))
    d = ImageDraw.Draw(img)
    y = L["panel_y0"]
    if not panel.get("image"):
        # A text-only panel carries the point itself, so it gets the hook's size and centring.
        f = font(st.bold, 66)
        lines = wrap(panel.get("label", ""), f, text_width(L))
        h = len(lines) * int(f.size * 1.18)
        draw_lines(d, lines, f, L["mx"], y + max(0, (L["panel_y1"] - y - h) // 2), st.accent)
        return img
    if panel.get("label"):
        f = font(st.bold, 46)
        y = draw_lines(d, wrap(panel["label"], f, text_width(L)), f, L["mx"], y, st.accent) + 10
    src = Image.open(root / panel["image"]).convert("RGB")
    if panel.get("crop"):
        x0, y0, w, h = panel["crop"]
        src = src.crop((x0, y0, x0 + w, y0 + h))
    # Images may run under the platform UI at the bottom; only text must stay clear of it.
    scale = min(L["W"] / src.width, (L["img_y1"] - y) / src.height)
    src = src.resize((int(src.width * scale), int(src.height * scale)), Image.LANCZOS)
    img.paste(src, ((L["W"] - src.width) // 2, y))
    return img


def end_still(L, st, spec):
    from PIL import ImageDraw
    img = base(L, st, spec.get("source_line", ""))
    d = ImageDraw.Draw(img)
    end = spec["end"]
    ft, fl, fu = font(st.bold, 80), font(st.regular, 46), font(st.bold, 50)
    w = text_width(L)
    blocks = [(wrap(t, ft, w), ft, st.text) for t in end.get("title", [])]
    blocks += [(wrap(t, fl, w), fl, st.muted) for t in end.get("lines", [])]
    if end.get("url"):
        # A URL can't wrap at spaces, so shrink it to fit the safe width on one line.
        while fu.getlength(end["url"]) > w and fu.size > 28:
            fu = font(st.bold, fu.size - 2)
        blocks.append(([end["url"]], fu, st.accent))
    heights = [len(ls) * int(f.size * 1.18) + 36 for ls, f, _ in blocks]
    y = max(L["vid_y"], (L["H"] - L["unsafe_bottom"] - sum(heights)) // 2)
    for (ls, f, c), h in zip(blocks, heights):
        draw_lines(d, ls, f, L["mx"], y, c)
        y += h
    return img


# ---------------------------------------------------------------- captions

def hex_bgr(rgb) -> str:
    r, g, b = rgb
    return f"{b:02X}{g:02X}{r:02X}"


def stable_result(words, max_chars: int, max_words: int | None = None):
    import stable_whisper
    segs = []
    for g in cc.group_by_pause(words):
        g = [{k: w[k] for k in ("word", "start", "end")} for w in g]
        segs.append(dict(start=g[0]["start"], end=g[-1]["end"], text="".join(w["word"] for w in g), words=g))
    res = stable_whisper.WhisperResult(dict(segments=segs, language="en"))
    res.split_by_punctuation([(".", " "), "?", "!", (":", " "), (";", " ")])
    if max_words:
        res.split_by_length(max_chars=max_chars, max_words=max_words)
    else:
        res.split_by_length(max_chars=max_chars)
    return res


def write_ass(L, st: Style, spec, tl: cc.Timeline, res, path: Path, captions: bool):
    # Every word is its own event pinned at a fixed centre (\an5\pos), measured once per line with
    # the same font libass loads. The spoken word is a second, accent-coloured copy on a layer above
    # that grows about its own centre, so nothing else on the line moves. Scaling a word inline
    # makes libass re-centre the whole line on every word, which reads as the line jittering.
    import pysubs2
    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(L["W"]), str(L["H"])
    subs.info["WrapStyle"] = "2"
    subs.info["ScaledBorderAndShadow"] = "yes"
    subs.styles["Cap"] = pysubs2.SSAStyle(
        fontname=st.family(st.bold), fontsize=L["cap_size"], primarycolor=pysubs2.Color(*st.text),
        outlinecolor=pysubs2.Color(0, 0, 0), backcolor=pysubs2.Color(0, 0, 0, 128),
        outline=7, shadow=3, alignment=pysubs2.Alignment.MIDDLE_CENTER)
    avail = text_width(L)
    cy = (L["cap_y0"] + L["cap_y1"]) // 2
    accent = hex_bgr(st.accent)
    # libass treats \fs as the font's ascent+descent, Pillow as the em, so measure with Pillow at
    # the em size libass will actually draw.
    a, d = font(st.bold, 1000).getmetrics()
    em = 1000 / (a + d)
    segs = [s for s in res.segments if s.words] if captions else []
    for si, seg in enumerate(segs):
        words = [w for w in seg.words if w.word.strip()]
        if not words:
            continue
        size = L["cap_size"]
        f = font(st.bold, round(size * em))
        texts = [w.word.strip() for w in words]
        widths = [f.getlength(t) for t in texts]
        gap = f.getlength(" ")
        total = sum(widths) + gap * (len(texts) - 1)
        if total > avail:
            k = avail / total
            size = int(size * k)
            widths = [w * k for w in widths]
            gap *= k
            total = avail
        x = L["mx"] + (avail - total) / 2
        centres = []
        for wd in widths:
            centres.append(x + wd / 2)
            x += wd + gap
        start = words[0].start
        nxt = segs[si + 1].words[0].start if si + 1 < len(segs) else None
        # Hold a line a beat past its last word unless the next line is already due.
        end = words[-1].end + 0.35
        if nxt is not None:
            end = min(end, nxt)
        fs = "" if size == L["cap_size"] else f"\\fs{size}"
        for wi, (w, t, cx) in enumerate(zip(words, texts, centres)):
            pos = f"\\an5\\pos({cx:.0f},{cy}){fs}"
            w_end = words[wi + 1].start if wi + 1 < len(words) else end
            hi = w_end - w.start >= 0.04
            # The base word is left out while its enlarged copy is up; otherwise its edges show
            # through the copy's counters (the dot of an "i").
            spans = [(start, w.start), (w_end, end)] if hi else [(start, end)]
            for sa, sb in spans:
                if sb - sa < 0.01:
                    continue
                fade = "\\fad(90,0)" if sa == start else ""
                subs.append(pysubs2.SSAEvent(start=round(sa * 1000), end=round(sb * 1000), style="Cap",
                                             layer=0, text=f"{{{pos}{fade}}}{t}"))
            if hi:
                fade = "\\fad(90,0)" if w.start - start < 0.09 else ""
                subs.append(pysubs2.SSAEvent(
                    start=round(w.start * 1000), end=round(w_end * 1000), style="Cap", layer=1,
                    text=f"{{{pos}{fade}\\1c&H{accent}&\\t(0,120,0.5,\\fscx108\\fscy108)}}{t}"))
    subs.styles["Label"] = pysubs2.SSAStyle(
        fontname=st.family(st.regular), fontsize=40, primarycolor=pysubs2.Color(*st.text),
        outlinecolor=pysubs2.Color(*st.bg), backcolor=pysubs2.Color(*st.bg), borderstyle=3, outline=14,
        shadow=0, alignment=pysubs2.Alignment.BOTTOM_LEFT)
    an, label_y = (7, L["vid_y"] + 26) if L["label_top"] else (1, L["vid_y"] + cc.VID_H - 26)
    for lab in spec.get("labels", []):
        for s, e in tl.spans_out(float(lab["from"]), float(lab["to"]), lab.get("src")):
            subs.append(pysubs2.SSAEvent(
                start=int(s * 1000), end=int(e * 1000), style="Label", layer=2,
                text=f"{{\\an{an}\\pos({L['mx']},{label_y})\\fad(200,200)}}{lab['text']}"))
    subs.save(str(path))


def pycaps_captions(L, st: Style, fmt: str, base_mp4: Path, out_mp4: Path, words, work: Path, ffmpeg: str):
    """Burn pycaps captions onto a caption-free render, keeping the base render's audio."""
    exe = pycaps_bin()
    # Hand pycaps our corrected, privacy-filtered words. It must never transcribe the audio itself,
    # or muted names would come back as captions.
    transcript = work / f"{fmt}-pycaps-transcript.json"
    transcript.write_text(json.dumps(cc.pycaps_transcript(words), indent=1))
    cfg = json.loads((PYCAPS_TEMPLATE / "pycaps.template.json").read_text())
    css = PYCAPS_TEMPLATE / cfg["css"]
    if st.highlight:
        text = re.sub(r"(\.word-being-narrated\s*\{[^}]*background-color:\s*)[^;]+", rf"\g<1>{st.highlight}",
                      css.read_text())
        css = work / "pycaps-styles.css"
        css.write_text(text)
    cfg["css"] = str(css)
    cfg["resources"] = str(pycaps_preset_resources(exe))
    cfg.setdefault("layout", {}).update(cc.pycaps_layout(L))
    cfg_path = work / f"{fmt}-pycaps.json"
    cfg_path.write_text(json.dumps(cfg, indent=1))
    burned = work / f"{fmt}-pycaps-video.mp4"
    burned.unlink(missing_ok=True)  # pycaps refuses to overwrite its output
    r = subprocess.run([exe, "render", "--input", str(base_mp4), "--output", str(burned),
                        "--config", str(cfg_path), "--transcript", str(transcript),
                        "--transcript-format", "whisper_json", "--video-quality", "high"],
                       cwd=work, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"pycaps failed:\n{(r.stderr or r.stdout)[-2000:]}")
    # pycaps re-encodes the audio; take the video from it and the loudness-normalised audio
    # untouched from the base render.
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(burned), "-i", str(base_mp4),
                    "-map", "0:v", "-map", "1:a", "-c", "copy", "-shortest", "-movflags", "+faststart",
                    str(out_mp4)], check=True)


# ---------------------------------------------------------------- render

LOAD_ERRORS = (cc.SpecError, FileNotFoundError, KeyError, TypeError, ValueError)  # JSONDecodeError is a ValueError


def load(spec_path: Path, brand_path: Path | None):
    root = spec_path.parent
    try:
        spec = json.loads(spec_path.read_text())
    except ValueError as e:
        raise cc.SpecError(f"{spec_path.name} is not valid JSON: {e}") from e
    try:
        brand, origin = cc.load_brand(brand_path, spec)
    except ValueError as e:
        raise cc.SpecError(f"brand file JSON block does not parse: {e}") from e
    presets = cc.venue_presets(spec, root)
    try:
        words = cc.load_words(spec, root)
    except FileNotFoundError:
        words = []  # validate() names the missing file
    return root, spec, brand, origin, presets, words


def load_or_exit(spec_path: Path, brand_path: Path | None):
    try:
        return load(spec_path, brand_path)
    except LOAD_ERRORS as e:
        sys.exit(f"ERROR: {e}")


def check_images(spec, root: Path) -> list[str]:
    from PIL import Image
    errs = []
    for i, p in enumerate(spec.get("panels", [])):
        if p.get("image") and p.get("crop") and (root / p["image"]).exists():
            w, h = Image.open(root / p["image"]).size
            x0, y0, cw, ch = p["crop"]
            if x0 < 0 or y0 < 0 or x0 + cw > w or y0 + ch > h:
                errs.append(f"panel {i} crop {p['crop']} runs outside the {w}x{h} image")
    return errs


def check_cmd(spec_path: Path, brand_path: Path | None) -> bool:
    try:
        root, spec, brand, origin, presets, words = load(spec_path, brand_path)
    except LOAD_ERRORS as e:
        print(f"ERROR: {e}")
        return False
    errors, warns = cc.validate(spec, root, words, presets)
    if not errors:
        errors += check_images(spec, root)
    print(f"brand: {origin}")
    print(f"presets: {', '.join(presets) or 'none'}")
    if not errors:
        tl = cc.Timeline(spec["cuts"], cc.default_src(spec))
        print(f"length: {tl.total:.2f}s of speech + {float(spec.get('end', {}).get('dur', 4))}s end card")
        kept = cc.output_words(words, tl, spec.get("mute", []))
        print(f"caption words: {len(kept)}")
    for w in warns:
        print(f"warning: {w}")
    for e in errors:
        print(f"ERROR: {e}")
    return not errors


def render(spec_path: Path, fmt: str, frames: list[float], captioner: str, out_dir: Path | None,
           brand_path: Path | None):
    root, spec, brand, origin, presets, words = load_or_exit(spec_path, brand_path)
    errors, warns = cc.validate(spec, root, words, presets)
    if not errors:
        errors += check_images(spec, root)
    for w in warns:
        print(f"warning: {w}", file=sys.stderr)
    if errors:
        sys.exit("spec errors:\n  " + "\n  ".join(errors))
    st = Style(brand)
    srcs = cc.sources(spec)
    keys = list(srcs)
    tl = cc.Timeline(spec["cuts"], keys[0])
    end_dur = float(spec["end"].get("dur", 4))
    total = tl.total + end_dur
    out_base = (root / spec["out"]).resolve()
    if out_dir:
        out_base = out_dir.resolve() / out_base.name
    out_base.parent.mkdir(parents=True, exist_ok=True)
    work = out_base.parent / (out_base.name + "-work")
    work.mkdir(exist_ok=True)
    fontdir = work / "fonts"
    fontdir.mkdir(exist_ok=True)
    for p in (st.bold, st.regular):
        shutil.copy2(p, fontdir / p.name)

    ffmpeg = ffmpeg_bin()
    cap_words = cc.output_words(words, tl, spec.get("mute", []))
    # The SRT is the platform caption track (YouTube CC), read on its own, so it uses ordinary
    # subtitle lines of up to 42 characters rather than the burned-in 1-3 words.
    stable_result(cap_words, 42).to_srt_vtt(str(out_base.with_suffix(".srt")), segment_level=True, word_level=False)
    res = stable_result(cap_words, 16, cc.MAX_WORDS) if captioner == "ass" else None
    mute_out = []
    for m in spec.get("mute", []):
        s, a, b = cc.norm_span(m, keys[0])
        mute_out += tl.spans_out(a, b, s)
    mute_out.sort()

    for f in (["916", "45"] if fmt == "both" else [fmt]):
        L = cc.LAYOUTS[f]
        # Background schedule on the output timeline: hook, then panels, then end card.
        sched = []
        hook = spec.get("hook")
        hook_end = float(hook.get("dur", 2.5)) if hook else 0.0
        if hook:
            p = work / f"{f}-hook.png"
            hook_still(L, st, spec, hook["text"]).save(p)
            sched.append((0.0, p))
        for i, panel in enumerate(spec.get("panels", [])):
            p = work / f"{f}-panel{i}.png"
            panel_still(L, st, spec, panel, root).save(p)
            sched.append((max(hook_end, tl.clamp_out(float(panel["from"]), panel.get("src"))), p))
        if not sched or sched[0][0] > 0:
            p = work / f"{f}-blank.png"
            base(L, st, spec.get("source_line", "")).save(p)
            sched.insert(0, (0.0, p))
        p = work / f"{f}-end.png"
        end_still(L, st, spec).save(p)
        sched.sort(key=lambda x: x[0])
        # A panel that starts during the hook is pushed to the hook's end; keep only the last still
        # for any start time so the concat list has no zero-length entries.
        dedup = {}
        for t, pth in sched:
            dedup[round(t, 3)] = pth
        sched = sorted(dedup.items()) + [(tl.total, p)]
        concat = ["ffconcat version 1.0"]
        for i, (t, pth) in enumerate(sched):
            nxt = sched[i + 1][0] if i + 1 < len(sched) else total
            if nxt - t <= 0:
                continue
            concat += [f"file '{pth}'", f"duration {nxt - t:.3f}"]
        concat.append(f"file '{sched[-1][1]}'")
        cfile = work / f"{f}-bg.ffconcat"
        cfile.write_text("\n".join(concat) + "\n")

        ass = work / f"{f}.ass"
        write_ass(L, st, spec, tl, res, ass, captioner == "ass")

        fc = []
        for i, (s, a, b) in enumerate(tl.cuts):
            k = keys.index(s)
            d = b - a
            fc.append(f"[{k}:v]trim=start={a}:end={b},setpts=PTS-STARTPTS,fps={cc.FPS}[v{i}]")
            fc.append(f"[{k}:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:d=0.03,afade=t=out:st={max(0, d - 0.03):.3f}:d=0.03[a{i}]")
        n = len(tl.cuts)
        fc.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
        starts = cc.shot_starts(spec, tl, presets)
        fc.append(f"[vc]split={len(starts)}" + "".join(f"[sh{k}]" for k in range(len(starts))))
        for k, (t0, (x, y, w)) in enumerate(starts):
            t1 = starts[k + 1][0] if k + 1 < len(starts) else tl.total
            h = round(w * 9 / 16)
            fc.append(f"[sh{k}]trim=start={t0:.3f}:end={t1:.3f},setpts=PTS-STARTPTS,"
                      f"crop={w}:{h}:{x}:{y},scale={cc.VID_W}:{cc.VID_H}:flags=lanczos,setsar=1[c{k}]")
        fc.append("".join(f"[c{k}]" for k in range(len(starts))) + f"concat=n={len(starts)}:v=1:a=0[vs]")
        bg = len(keys)
        fc.append(f"[{bg}:v]fps={cc.FPS},format=yuv420p,setsar=1[bg]")
        fc.append(f"[bg][vs]overlay=0:{L['vid_y']}:eof_action=pass[ov]")
        fc.append(f"[ov]ass=filename='{ass}':fontsdir='{fontdir}',format=yuv420p[vout]")
        mute_expr = "+".join(f"between(t,{s:.3f},{e:.3f})" for s, e in mute_out)
        a = "[ac]"
        if mute_expr:
            fc.append(f"{a}volume=volume=0:enable='{mute_expr}'[am]")
            a = "[am]"
        fc.append(f"{a}highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,"
                  f"apad=whole_dur={total:.3f}[aout]")

        mp4 = out_base.parent / f"{out_base.name}-{f}{'-nocap' if captioner == 'none' else ''}.mp4"
        final = mp4
        if captioner == "pycaps":
            mp4 = work / f"{f}-base.mp4"
        inputs = []
        for k in keys:
            inputs += ["-i", str((root / srcs[k]["path"]).resolve())]
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs,
               "-f", "concat", "-safe", "0", "-i", str(cfile),
               "-filter_complex", ";".join(fc),
               "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}",
               "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
               "-r", str(cc.FPS), "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(mp4)]
        subprocess.run(cmd, check=True)
        if captioner == "pycaps":
            pycaps_captions(L, st, f, mp4, final, cap_words, work, ffmpeg)
        print(final)
        for t in frames:
            png = work / f"{f}-frame-{t:06.2f}.png"
            subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-ss", str(t), "-i", str(final),
                            "-frames:v", "1", str(png)], check=True)
            print(png)
    print(out_base.with_suffix(".srt"))


# ---------------------------------------------------------------- helpers

def words_cmd(whisper_json: Path, start: float, end: float, src: str | None):
    data = json.loads(whisper_json.read_text())
    out = []
    for seg in data["segments"]:
        for w in seg.get("words", []):
            if w["end"] >= start and w["start"] <= end:
                text = w["word"].strip()
                # Whisper emits "1" ",000" and "100" "-year" as separate tokens; one caption word each.
                if out and text[:1] in ",-" and len(text) > 1:
                    out[-1]["w"] += text
                    out[-1]["e"] = round(w["end"], 2)
                    continue
                item = {"w": text, "s": round(w["start"], 2), "e": round(w["end"], 2)}
                if src:
                    item["src"] = src
                out.append(item)
    # One word per line keeps hand correction and diffs readable.
    print("[\n" + ",\n".join(json.dumps(w, ensure_ascii=False) for w in out) + "\n]")


def envelope_cmd(source: Path, t: float, before: float, after: float, step: float):
    """RMS level per window around t, to place a cut after a word's audible end."""
    ffmpeg = ffmpeg_bin(need_ass=False)
    t0 = max(0.0, t - before)
    raw = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{t0:.3f}", "-t",
                          f"{before + after:.3f}", "-i", str(source), "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    samples = struct.unpack(f"<{len(raw) // 2}h", raw[: len(raw) // 2 * 2])
    n = int(16000 * step)
    for i in range(0, len(samples) - n + 1, n):
        chunk = samples[i:i + n]
        rms = math.sqrt(sum(x * x for x in chunk) / n) or 1e-9
        db = 20 * math.log10(rms / 32768)
        bar = "#" * max(0, int((db + 60) / 1.5))
        mark = " <" if abs(t0 + i / 16000 - t) < step / 2 else ""
        print(f"{t0 + i / 16000:9.2f}  {db:6.1f} dBFS  {bar}{mark}")


def sheet_cmd(mp4: Path, out: Path, t_from: float, t_to: float | None, fps: float, cols: int, band: str | None):
    """A tiled strip of frames, optionally cropped to a layout's caption band."""
    ffmpeg = ffmpeg_bin(need_ass=False)
    dur = float(subprocess.run([shutil.which("ffprobe") or ffmpeg.replace("ffmpeg", "ffprobe"), "-v", "error",
                                "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                               capture_output=True, text=True).stdout.strip() or 0)
    t_to = t_to if t_to is not None else dur
    count = max(1, int((t_to - t_from) * fps))
    rows = math.ceil(count / cols)
    vf = [f"fps={fps}"]
    if band:
        L = cc.LAYOUTS[band]
        y0, y1 = L["cap_y0"] - 20, L["cap_y1"] + 20
        vf.append(f"crop={L['W']}:{y1 - y0}:0:{y0}")
    vf += ["scale=360:-2", f"tile={cols}x{rows}"]
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t_from:.3f}", "-to",
                    f"{t_to:.3f}", "-i", str(mp4), "-vf", ",".join(vf), "-frames:v", "1", str(out)], check=True)
    print(out)


def probe_cmd(mp4: Path):
    ffmpeg = ffmpeg_bin(need_ass=False)
    ffprobe = shutil.which("ffprobe") or ffmpeg.replace("ffmpeg", "ffprobe")
    info = json.loads(subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json",
                                      str(mp4)], capture_output=True, text=True).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    log = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", str(mp4), "-map", "0:a", "-af", "ebur128",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
    print(f"{v['width']}x{v['height']}  {v['r_frame_rate']} fps  {float(info['format']['duration']):.2f}s  "
          f"{int(info['format']['size']) / 1e6:.1f} MB  integrated {lufs[-1] if lufs else '?'} LUFS"
          f"{'  true peak ' + peak[-1] + ' dBFS' if peak else ''}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--brand", type=Path, help="brand file (default ~/.claude/bayou-brand.md)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("fonts", help="instance static TTFs from a variable font into the font cache")
    s.add_argument("--family", default="overpass")
    s.add_argument("--weights", default="800,600")
    s.add_argument("--from", dest="src", type=Path, help="local variable font (e.g. the site's woff2)")
    s = sub.add_parser("words", help="extract words in a source window from a Whisper JSON")
    s.add_argument("json", type=Path)
    s.add_argument("start", type=float)
    s.add_argument("end", type=float)
    s.add_argument("--src", help="source key, for specs with several sources")
    s = sub.add_parser("envelope", help="audio level around a time, to find a word's real end")
    s.add_argument("source", type=Path)
    s.add_argument("time", type=float)
    s.add_argument("--before", type=float, default=0.5)
    s.add_argument("--after", type=float, default=1.0)
    s.add_argument("--step", type=float, default=0.05)
    s = sub.add_parser("check", help="validate a clip spec")
    s.add_argument("spec", type=Path)
    s = sub.add_parser("render", help="render a clip spec")
    s.add_argument("spec", type=Path)
    s.add_argument("--format", choices=["916", "45", "both"], default="both")
    s.add_argument("--frames", default="", help="output times to grab as PNG stills, comma-separated")
    s.add_argument("--captioner", choices=["pycaps", "ass", "none"], default="pycaps",
                   help="pycaps word-focus (default), the built-in libass captions, or none "
                        "(labels and panels only, written as NAME-FMT-nocap.mp4)")
    s.add_argument("--out-dir", type=Path, help="write here instead of the spec's `out` folder")
    s = sub.add_parser("sheet", help="contact sheet / caption-band strip of a render")
    s.add_argument("mp4", type=Path)
    s.add_argument("--out", type=Path)
    s.add_argument("--from", dest="t_from", type=float, default=0.0)
    s.add_argument("--to", dest="t_to", type=float)
    s.add_argument("--fps", type=float, default=6)
    s.add_argument("--cols", type=int, default=6)
    s.add_argument("--band", choices=list(cc.LAYOUTS), help="crop to this layout's caption band")
    s = sub.add_parser("probe", help="size, frame rate, length and loudness of a render")
    s.add_argument("mp4", type=Path)
    s = sub.add_parser("describe", help="YouTube description draft with timestamped official links")
    s.add_argument("spec", type=Path)
    a = ap.parse_args()
    if a.cmd == "fonts":
        fonts_cmd(a.family, [int(x) for x in a.weights.split(",")], a.src)
    elif a.cmd == "words":
        words_cmd(a.json, a.start, a.end, a.src)
    elif a.cmd == "envelope":
        envelope_cmd(a.source, a.time, a.before, a.after, a.step)
    elif a.cmd == "check":
        sys.exit(0 if check_cmd(a.spec.resolve(), a.brand) else 1)
    elif a.cmd == "render":
        frames = [float(x) for x in a.frames.split(",") if x.strip()]
        render(a.spec.resolve(), a.format, frames, a.captioner, a.out_dir, a.brand)
    elif a.cmd == "sheet":
        out = a.out or a.mp4.with_name(a.mp4.stem + f"-sheet{'-' + a.band if a.band else ''}.png")
        sheet_cmd(a.mp4, out, a.t_from, a.t_to, a.fps, a.cols, a.band)
    elif a.cmd == "probe":
        probe_cmd(a.mp4)
    else:
        root, spec, *_, words = load_or_exit(a.spec.resolve(), a.brand)
        errors, _ = cc.validate(spec, root, words)
        if errors:
            sys.exit("ERROR: " + "\nERROR: ".join(errors))
        print(cc.describe(spec, words))


if __name__ == "__main__":
    main()
