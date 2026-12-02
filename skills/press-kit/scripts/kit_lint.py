#!/usr/bin/env python3
"""Mechanical checks on press-kit pieces (and nextdoor-campaign output) against the
campaign's campaign.json. Stdlib only.

Usage:
  kit_lint.py --campaign <campaign.json> [--site <site dir>] [--fact-base <fact-base.md>]
              [--today YYYY-MM-DD] [--allow M-2,C-3] [--nextdoor <posts.md>]... [--json]
              piece.md [piece.md ...]

A translated nextdoor-campaign file is named <stem>.<lang>.md (posts.vi.md) or carries
"lang:" front matter; pass it with --nextdoor beside the English file and each post's
numbers are compared with the English post of the same number.

A piece file starts with a front-matter block:
  ---
  piece: flyer            (flyer, door-hanger, church-bulletin, radio-15, radio-30, radio-60,
                           radio-calendar, event-post, press-release, media-advisory)
  lang: en                (default en; a translation names its language, e.g. es, vi)
  reviewed_by:            (translations only: the fluent reviewer, once one has read it)
  ---
and ends with a "## Facts used" section: one "- fact — source" line for every number,
date, time and place the piece states.

Errors (exit 1) are things that are wrong: a weekday that doesn't match its date, a
missing date or place, a number with no source line, a threat phrase, a "Don't say"
phrase, an event date in the past. Warnings are things a person should look at. The word
and time budgets are this plugin's heuristic (radio at about 2.5 words a second), not a
station or platform rule.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
PLAIN = os.path.join(HERE, "..", "..", "ej-meme", "references", "plain-language.md")

PRINTED = {"flyer", "door-hanger"}
PLAIN_LANGUAGE = {"flyer", "door-hanger", "church-bulletin", "radio-15", "radio-30", "radio-60",
                  "radio-calendar", "event-post", "nextdoor-post"}
RADIO = {"radio-15", "radio-30", "radio-60", "radio-calendar"}
# (min words, max words); the radio maxima are 15/30/60 s at about 2.5 words a second.
BUDGET = {"flyer": (0, 150), "door-hanger": (0, 90), "church-bulletin": (0, 80),
          "radio-15": (0, 37), "radio-30": (0, 75), "radio-60": (0, 150), "radio-calendar": (0, 60),
          "event-post": (0, 180), "press-release": (250, 700), "media-advisory": (0, 250),
          "nextdoor-post": (0, 10**6)}
# Words that mean the church parish. Louisiana's civil parish rendered with them reads as
# "the church" on a flyer that says it is not from the parish. Louisiana French "paroisse"
# is the civil term and is not listed.
CHURCH_PARISH = {"vi": ["giáo xứ"], "es": ["parroquia"], "pt": ["paróquia"], "tl": ["parokya"]}
LANG_SUFFIX = re.compile(r"\.([a-z]{2,3}(?:-[A-Za-z]{2,4})?)\.md$")
# Only these suffixes count as a language, so posts.old.md or flyer.v2.md stay English.
KNOWN_LANGS = {"es", "vi", "fr", "frc", "ht", "zh", "ko", "tl", "ar", "pt", "km", "lo", "de", "it", "ru"}


def lang_of(path, meta):
    if meta.get("lang"):
        return meta["lang"]
    m = LANG_SUFFIX.search(os.path.basename(path))
    return m.group(1) if m and m.group(1).split("-")[0] in KNOWN_LANGS else "en"

NEEDS = {  # which event facts each piece must state
    "flyer": {"date", "time", "place", "address", "ask", "group", "not_official"},
    "door-hanger": {"date", "time", "place", "address", "ask", "group", "not_official"},
    "church-bulletin": {"date", "time", "place", "group"},
    "radio-15": {"date", "time", "place", "group"},
    "radio-30": {"date", "time", "place", "group", "ask"},
    "radio-60": {"date", "time", "place", "group", "ask"},
    "radio-calendar": {"date", "time", "place"},
    "event-post": {"date", "time", "place", "address", "ask"},
    "press-release": {"date", "time", "place", "group", "contact"},
    "media-advisory": {"date", "time", "place", "address", "group", "contact", "advisory_heads"},
    "nextdoor-post": set(),
}

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_UNITS = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve"]
_ORD = ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
        "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth",
        "seventeenth", "eighteenth", "nineteenth", "twentieth"]
ORDINALS = {w: i for i, w in enumerate(_ORD) if w}
ORDINALS.update({f"twenty-{_ORD[i]}": 20 + i for i in range(1, 10)})
ORDINALS.update({"thirtieth": 30, "thirty-first": 31})
DAY_RE = r"(\d{1,2}(?:st|nd|rd|th)?|" + "|".join(sorted(ORDINALS, key=len, reverse=True)) + r")"
DATE_RE = re.compile(rf"\b{MONTH_RE}\.?\s+{DAY_RE}\b(?:,?\s+(\d{{4}}))?", re.I)
WEEKDAY_DATE_RE = re.compile(rf"\b({'|'.join(WEEKDAYS)}),?\s+{MONTH_RE}\.?\s+{DAY_RE}\b(?:,?\s+(\d{{4}}))?", re.I)
TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?\s?m\.?|p\.?\s?m\.?)(?![a-z])", re.I)
WORD_TIME_RE = re.compile(r"\b(" + "|".join(_UNITS[1:]) + r")(?:\s+(?:o'clock|o’clock))?\s+(a\.?\s?m\.?|p\.?\s?m\.?|in the (?:evening|morning))", re.I)
NUMBER_RE = re.compile(r"\d[\d,.]*\d|\d")
ACRONYM = re.compile(r"\b[A-Z][A-Z0-9&.-]*[A-Z0-9]\b")
URL_EMAIL = re.compile(r"https?://\S+|\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b|\b[\w-]+\.(?:com|org|net|gov)\b(?:/\S*)?")

THREATS = [
    r"\bblock(?:ing|ade)?\s+(?:the\s+|their\s+|a\s+)?(?:road|roads|gate|gates|entrance|entrances|highway|street|river road|traffic|trucks?|driveway)\b",
    r"\bblockade\b", r"\bshut\s+(?:it|them|this|the\s+\w+)\s+down\b", r"\bsomeone\s+should\b",
    r"\bblow\s+(?:it|them)?\s*up\b", r"\btake\s+(?:them|it)\s+out\b", r"\bby\s+any\s+means\b",
    r"\bchain\s+(?:ourselves|yourselves|yourself)\b", r"\bsabotag", r"\bstorm\s+the\b",
    r"\b(?:onto|on to)\s+the\s+(?:site|property|plant|levee)\b",
    r"\bfly\s+(?:a|your|our)\s+drone", r"\bdrones?\b[^.!?\n]{0,40}\b(?:over|above)\b",
]
# Words with ordinary uses ("they burn waste", "no drones") that still need a reader's look.
SOFT_THREATS = [r"\bburn(?:\s+it)?\b", r"\bdrones?\b", r"\boccupy\b", r"\bfight\s+back\b"]
OFFICIAL = [r"\bofficial\s+notice\b", r"\bpublic\s+notice\b", r"\bnotice\s+of\s+public\s+hearing\b",
            r"\blegal\s+notice\b"]
DONATION = [r"\bdonat(?:e|ion|ions)\b", r"\bchip\s+in\b", r"\bfundrais", r"\bvenmo\b", r"\bcash\s*app\b"]
CONGREGATION = [r"\b(?:our|this)\s+(?:church|parish\s+church|congregation|ministry)\s+(?:opposes|supports|stands|endorses)",
                r"\bendorsed\s+by\b", r"\bpastor\s+(?:supports|endorses|opposes)\b"]
ASK_TERMS = {"deny": r"\bden(?:y|ial|ied)\b", "strike": r"\bstrik(?:e|ing)\b", "defer": r"\bdefer",
             "postpone": r"\bpostpone", "reject": r"\breject", "vote no": r"\bvote\s+no\b",
             "hold": r"\bhold\b", "comment": r"\bcomment", "email": r"\be-?mail\b",
             "write": r"\bwrit(?:e|ing)\b", "speak": r"\bspeak"}
NOT_OFFICIAL = re.compile(r"\bnot\s+(?:from|by|an?\s+official|affiliated|sent\s+by|a\s+notice\s+from)\b", re.I)


# --- parsing ---

def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def split_piece(text):
    """Front matter, body without the facts section, and the facts lines."""
    meta = {}
    m = re.match(r"\A---\s*\n(.*?)\n---\s*\n", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        text = text[m.end():]
    parts = re.split(r"^#{2,3}\s+Facts used\s*$", text, maxsplit=1, flags=re.M | re.I)
    body = parts[0]
    facts = []
    if len(parts) > 1:
        facts = [ln.strip()[1:].strip() for ln in parts[1].splitlines() if ln.strip().startswith(("-", "*"))]
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    return meta, body, facts, len(parts) > 1


def split_nextdoor(text):
    """Each '**Post N — Day, Month Date**' block of a nextdoor-campaign file as its own piece."""
    heads = list(re.finditer(r"^\*\*Post\s+(\d+)[^—\n]*—\s+([^*\n]+)\*\*.*$", text, re.M))
    out = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        out.append((f"Post {h.group(1)}", text[h.end():end], h.group(2)))
    return out


def norm_num(tok):
    tok = tok.strip(".,")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", tok):
        return re.sub(r"[.,]", "", tok)
    return tok.replace(",", "")


def apos(text):
    return text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')


def numbers(text):
    # Zoning district names (M-2, C-3) are names, not quantities needing a source.
    text = re.sub(r"\b[A-Z]{1,3}-\d{1,2}\b", " ", URL_EMAIL.sub(" ", text))
    text = re.sub(r"\b(\d{1,2}):00\b", r"\1", text)
    return {norm_num(t) for t in NUMBER_RE.findall(text)}


def words(text):
    text = re.sub(r"^#+\s.*$|^\[.*?\]\s*$", "", text, flags=re.M)
    return re.findall(r"[A-Za-zÀ-ỹ0-9$%][\wÀ-ỹ$%.,'’/-]*", text)


def day_num(s):
    s = s.lower()
    if s in ORDINALS:
        return ORDINALS[s]
    return int(re.match(r"\d+", s).group())


def month_num(s):
    s = s.lower().rstrip(".")
    return next(i + 1 for i, m in enumerate(MONTHS) if m.startswith(s[:3]))


def dates_in(text, year):
    out = []
    for m in DATE_RE.finditer(text):
        try:
            out.append(dt.date(int(m.group(3) or year), month_num(m.group(1)), day_num(m.group(2))))
        except ValueError:
            continue
    return out


def times_in(text):
    out = set()
    for m in TIME_RE.finditer(text):
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower()
        if 1 <= h <= 12:
            out.add(((h % 12) + (12 if ap.startswith("p") else 0), mi))
    for m in WORD_TIME_RE.finditer(text):
        h, ap = _UNITS.index(m.group(1).lower()), m.group(2).lower()
        pm = ap.startswith("p") or "evening" in ap
        out.add(((h % 12) + (12 if pm else 0), 0))
    return out


def allowlist():
    try:
        text = read(PLAIN)
    except OSError:
        return set()
    m = re.search(r"^## Acronym allowlist\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return set(re.findall(r"`([^`]+)`", m.group(1))) if m else set()


_DICT = None


def is_english(token):
    global _DICT
    if _DICT is None:
        _DICT = set()
        for p in ("/usr/share/dict/words", "/usr/dict/words"):
            if os.path.exists(p):
                with open(p, encoding="utf-8", errors="ignore") as f:
                    _DICT = {w.strip().lower() for w in f if w.strip().islower()}
                break
    return len(token) >= 3 and token.lower() in _DICT


def dont_say(path):
    """Quoted phrases in the bold lead of each bullet under the fact base's 'Don't say' heading,
    plus the unquoted leads as reminders for the reviewer."""
    text = read(path)
    m = re.search(r"^#+\s[^\n]*Don[’']t say[^\n]*$(.*?)(?=^#{1,2}\s|\Z)", text, re.M | re.S | re.I)
    if not m:
        return [], []
    phrases, reminders = [], []
    for line in m.group(1).splitlines():
        lead = re.match(r"\s*[-*]\s+\*\*(.+?)\*\*", line)
        if not lead:
            continue
        q = re.findall(r"[\"“]([^\"”]+)[\"”]", lead.group(1))
        if q:
            phrases.extend(p.strip(" .,;") for p in q)
        else:
            reminders.append(lead.group(1).strip(" ."))
    return phrases, reminders


# --- the campaign ---

class Event:
    def __init__(self, campaign, site=None, group=None):
        a = campaign.get("action") or {}
        if not a.get("deadline"):
            raise ValueError("campaign.json has no action.deadline")
        self.when = dt.datetime.strptime(a["deadline"], "%Y-%m-%dT%H:%M")
        self.date, self.time = self.when.date(), (self.when.hour, self.when.minute)
        self.confirmed = a.get("date_confirmed", True)
        self.ask = a.get("ask", "")
        self.ask_terms = [k for k, pat in ASK_TERMS.items() if re.search(pat, self.ask, re.I)]
        where = [s.strip() for s in (a.get("where") or "").split(",") if s.strip()]
        self.address = next((s for s in where if re.match(r"\d+\s", s)), None)
        state_i = next((i for i, s in enumerate(where) if re.fullmatch(r"[A-Z]{2}|Louisiana", s)), len(where))
        self.town = where[state_i - 1] if state_i >= 1 and where[state_i - 1] != self.address else None
        self.venues = [s for s in where if s not in (self.address, self.town) and not re.fullmatch(r"[A-Z]{2}|Louisiana", s)]
        self.group = group or (site or {}).get("name")
        self.contact = None
        foot = (site or {}).get("footer_html", "")
        mm = re.search(r"mailto:([^\"'>]+)", foot)
        if mm:
            self.contact = mm.group(1)
        text = json.dumps([campaign.get("notice"), self.ask, campaign.get("headline")])
        self.local_acronyms = set(ACRONYM.findall(text))


# --- checks ---

def lint_piece(name, kind, body, facts, has_facts, ev, opts, meta=None, posted=None):
    errs, warns = [], []
    meta = meta or {}
    lang = meta.get("lang", "en")
    low = body.lower()
    if kind not in BUDGET:
        return [f"unknown piece type {kind!r}"], []

    if lang != "en":
        if not meta.get("reviewed_by"):
            warns.append(f"translation ({lang}) has no reviewed_by: keep it marked DRAFT until a fluent reader checks it")
        # Addresses stay as written so a driver's map app and the English piece agree.
        if "address" in NEEDS[kind] and ev.address and ev.address.lower() not in low:
            errs.append(f"translation doesn't give the street address as written ({ev.address})")
        nfc = unicodedata.normalize("NFC", low)
        for w in CHURCH_PARISH.get(lang.split("-")[0], []):
            if w in nfc:
                warns.append(f"'{w}' means the church parish; name the civil parish as translation.md says")
        return errs, warns

    n = len(words(body))
    lo, hi = BUDGET[kind]
    if n > hi:
        errs.append(f"{n} words; budget for {kind} is {hi} (plugin heuristic)")
    if n < lo:
        warns.append(f"{n} words; a {kind} usually runs at least {lo}")

    need = NEEDS[kind]
    mentions = [d for d in dates_in(body, ev.date.year)]
    if "date" in need and ev.date not in mentions:
        errs.append(f"doesn't state the event date ({ev.date:%b. %-d})")
    if "time" in need and ev.time not in times_in(body):
        errs.append(f"doesn't state the event time ({ev.when:%-I:%M %p})")
    if "place" in need:
        tokens = [t for t in [ev.town] + ev.venues if t]
        if tokens and not any(t.lower() in low for t in tokens):
            errs.append(f"doesn't name the place (any of: {', '.join(tokens)})")
    if "address" in need and ev.address and ev.address.lower() not in low:
        errs.append(f"doesn't give the street address ({ev.address})")
    if "ask" in need and ev.ask_terms and not any(re.search(ASK_TERMS[t], body, re.I) for t in ev.ask_terms):
        errs.append(f"doesn't carry the campaign's ask (expected one of: {', '.join(ev.ask_terms)})")
    if "group" in need and ev.group and ev.group.lower() not in low:
        errs.append(f"doesn't name who it's from ({ev.group})")
    if "not_official" in need and not NOT_OFFICIAL.search(body):
        errs.append("no line saying it is not from the parish or agency (e.g. 'From Bayou Blockade, "
                    "neighbors in Destrehan, not from St. Charles Parish')")
    if "contact" in need and ev.contact and ev.contact.lower() not in low:
        errs.append(f"no contact line ({ev.contact})")
    if "advisory_heads" in need:
        for h in ("what", "when", "where"):
            if not re.search(rf"^\W*{h}\b", body, re.I | re.M):
                errs.append(f"media advisory has no {h.upper()} line")

    for m in WEEKDAY_DATE_RE.finditer(body):
        try:
            d = dt.date(int(m.group(4) or ev.date.year), month_num(m.group(2)), day_num(m.group(3)))
        except ValueError:
            errs.append(f"not a real date: {m.group(0)!r}")
            continue
        if WEEKDAYS[d.weekday()] != m.group(1).lower():
            errs.append(f"{m.group(0)!r}: {d:%B %-d, %Y} is a {d:%A}")
        elif d != ev.date and kind != "nextdoor-post":
            warns.append(f"another dated day {m.group(0)!r}: confirm it's meant")
    if posted:
        pm = re.match(rf"({'|'.join(WEEKDAYS)}),?\s+{MONTH_RE}\.?\s+{DAY_RE}", posted, re.I)
        if pm:
            d = dt.date(ev.date.year, month_num(pm.group(2)), day_num(pm.group(3)))
            if WEEKDAYS[d.weekday()] != pm.group(1).lower():
                errs.append(f"heading {posted!r}: {d:%B %-d} is a {d:%A}")
            if d > ev.date:
                warns.append(f"posted {d:%b %-d}, after the event")
    for t in times_in(body) - {ev.time}:
        warns.append(f"another time {t[0]:02d}:{t[1]:02d}: confirm it isn't the event's")
    if not ev.confirmed and ev.date in mentions and not re.search(r"\b(expected|tentative|planned)\b", low):
        errs.append("date_confirmed is false: say the date is expected")

    scrub = re.sub(re.escape(ev.group or "\x00"), " ", body, flags=re.I)
    for pat in THREATS:
        m = re.search(pat, scrub, re.I)
        if m:
            errs.append(f"reads as a threat, obstruction or trespass: {m.group(0)!r} "
                        "(references/organizer-legal-risk.md rules 1, 2, 4)")
    for pat in SOFT_THREATS:
        m = re.search(pat, scrub, re.I)
        if m:
            warns.append(f"{m.group(0)!r}: make sure it can't read as a threat or an invitation onto a site")
    if kind in PRINTED:
        for pat in OFFICIAL:
            m = re.search(pat, body, re.I)
            if m:
                errs.append(f"could be mistaken for official material: {m.group(0)!r}")
    if not opts.allow_donations:
        for pat in DONATION:
            m = re.search(pat, body, re.I)
            if m:
                errs.append(f"asks for money: {m.group(0)!r} (the group is not a registered organization)")
    if kind == "church-bulletin":
        for pat in CONGREGATION:
            m = re.search(pat, body, re.I)
            if m:
                errs.append(f"implies the congregation's position: {m.group(0)!r}")
    for p in opts.dont_say:
        if apos(p).lower() in apos(low):
            errs.append(f"fact base 'Don't say': {p!r}")

    if kind in PLAIN_LANGUAGE:
        allow = opts.allow | ev.local_acronyms
        stripped = re.sub(re.escape(ev.group or "\x00"), " ", URL_EMAIL.sub(" ", body))
        for t in sorted(set(ACRONYM.findall(stripped))):
            bare = t.replace(".", "")
            if t in allow or bare in allow or t.rstrip("s") in allow or is_english(bare):
                continue
            # Roman numerals, interstates and state routes read as names, not jargon.
            if re.fullmatch(r"[IVXLC]+|I-\d+|US-?\d+|LA-?\d+", t):
                continue
            # A long post can define a term in its own text; a flyer or a spot can't.
            (warns if kind == "nextdoor-post" else errs).append(f"acronym {t!r}: spell it out or --allow it")
    if kind in RADIO and NUMBER_RE.search(URL_EMAIL.sub(" ", body)):
        warns.append("radio copy has digits: write numbers as they should be read aloud")

    if kind != "nextdoor-post":
        if not has_facts:
            errs.append("no '## Facts used' section")
        else:
            footer = " ".join(facts)
            have = numbers(footer)
            missing = sorted(numbers(body) - have)
            if missing:
                errs.append(f"numbers with no 'Facts used' line: {', '.join(missing)}")
            for f in facts:
                if not re.search(r"\s[—–-]\s+\S|:\s+\S", f):
                    errs.append(f"'Facts used' line has no source: {f!r}")
    return errs, warns


# Vietnamese, Chinese, Japanese and Korean number their months ("tháng 12", "12月"), so a
# correct date carries a number the English piece doesn't. Those are checked against the
# English month names instead of being counted as extra numbers.
MONTH_NUMBER = re.compile(r"tháng\s+(\d{1,2})\b|(\d{1,2})\s*[月월]", re.I)


def month_names(text):
    low = text.lower()
    return {i + 1 for i, m in enumerate(MONTHS) if re.search(rf"\b(?:{m}|{m[:3]}\.|{m[:4]}\.)", low)}


def number_diff(src_name, src_body, body):
    body = unicodedata.normalize("NFC", body)
    months = {int(x or y) for x, y in MONTH_NUMBER.findall(body)}
    a, b = numbers(src_body), numbers(MONTH_NUMBER.sub(" ", body))
    out = []
    if a != b:
        out.append(f"numbers differ from {src_name}: missing {sorted(a - b) or '-'}, extra {sorted(b - a) or '-'}")
    wrong = months - month_names(src_body)
    if wrong:
        out.append(f"month number(s) {sorted(wrong)} don't match the months named in {src_name}")
    return "; ".join(out) or None


def lint_translations(pieces, key="kind"):
    """Numbers in a translation must match its English piece's numbers. Pieces pair by
    piece type, or by post label for nextdoor files (key="label")."""
    errs = {}
    en = {p[key]: p for p in pieces if p["lang"] == "en"}
    for p in pieces:
        if p["lang"] == "en":
            continue
        src = en.get(p[key])
        if not src:
            errs.setdefault(p["name"], []).append(f"no English {p[key]} to compare against")
            continue
        d = number_diff(src["name"], src["body"], p["body"])
        if d:
            errs.setdefault(p["name"], []).append(d)
    return errs


def run(a):
    campaign = json.loads(read(a.campaign))
    site = None
    if a.site:
        site = json.loads(read(os.path.join(a.site, "site.json")))
    ev = Event(campaign, site, a.group)
    phrases, reminders = dont_say(a.fact_base) if a.fact_base else ([], [])
    opts = argparse.Namespace(allow={x.strip() for x in a.allow.split(",") if x.strip()} | allowlist(),
                              dont_say=phrases, allow_donations=a.allow_donations)
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    report = {"event": f"{ev.when:%A, %B %-d, %Y, %-I:%M %p}", "global": [], "files": {}, "reminders": reminders}
    if ev.date < today:
        report["global"].append(f"ERROR event date {ev.date} has passed (today {today})")
    if not ev.confirmed:
        report["global"].append("WARN date_confirmed is false: every piece must say 'expected'")
    pieces = []
    for path in a.pieces:
        meta, body, facts, has = split_piece(read(path))
        kind = meta.get("piece") or os.path.splitext(os.path.basename(path))[0].split(".")[0]
        name = os.path.basename(path)
        meta["lang"] = lang_of(path, meta)
        e, w = lint_piece(name, kind, body, facts, has, ev, opts, meta)
        report["files"][name] = {"piece": kind, "lang": meta["lang"], "errors": e, "warnings": w}
        pieces.append({"name": name, "kind": kind, "lang": meta["lang"], "body": body})
    for name, es in lint_translations(pieces).items():
        report["files"][name]["errors"].extend(es)
    posts = []
    for path in a.nextdoor or []:
        text = read(path)
        meta = split_piece(text)[0]
        lang = lang_of(path, meta)
        for label, body, posted in split_nextdoor(text):
            name = f"{os.path.basename(path)}: {label}"
            e, w = lint_piece(label, "nextdoor-post", body, [], True, ev, opts,
                              meta={"lang": lang, "reviewed_by": meta.get("reviewed_by")}, posted=posted)
            report["files"][name] = {"piece": "nextdoor-post", "lang": lang, "errors": e, "warnings": w}
            posts.append({"name": name, "label": label, "lang": lang, "body": body})
    for name, es in lint_translations(posts, key="label").items():
        report["files"][name]["errors"].extend(es)
    return report


def print_report(r):
    print(f"Event: {r['event']}")
    for g in r["global"]:
        print(g)
    for name, f in r["files"].items():
        status = "FAIL" if f["errors"] else "ok"
        print(f"\n{name} [{f['piece']}, {f['lang']}]: {status}")
        for e in f["errors"]:
            print(f"  ERROR {e}")
        for w in f["warnings"]:
            print(f"  warn  {w}")
    if r["reminders"]:
        print("\nFact base 'Don't say' items a reviewer must check by reading (not phrase-matchable):")
        for x in r["reminders"]:
            print(f"  - {x}")


def failed(r):
    return any(g.startswith("ERROR") for g in r["global"]) or any(f["errors"] for f in r["files"].values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pieces", nargs="*")
    ap.add_argument("--campaign", required=True)
    ap.add_argument("--site", help="site folder holding site.json (group name, contact email)")
    ap.add_argument("--group", help="overrides site.json's name")
    ap.add_argument("--fact-base")
    ap.add_argument("--nextdoor", action="append", help="a nextdoor-campaign output file")
    ap.add_argument("--today")
    ap.add_argument("--allow", default="", help="comma-separated acronyms allowed in plain-language pieces")
    ap.add_argument("--allow-donations", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.pieces and not a.nextdoor:
        ap.error("give piece files or --nextdoor")
    r = run(a)
    if a.json:
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if failed(r) else 0


if __name__ == "__main__":
    sys.exit(main())
