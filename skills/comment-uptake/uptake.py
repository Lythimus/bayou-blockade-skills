#!/usr/bin/env python3
"""Compare a draft and a final permit and propose which response to comments promised each change.

Input is page-marked OCR text from bayou:document-ocr. The output is a list of proposals: a person or
Claude checks every row on the page image before anyone says a comment changed a permit.

  uptake.py table --draft D.txt --final F.txt --response R.txt [--csv out.csv]
  uptake.py conditions F.txt
  uptake.py promises R.txt
"""
import argparse
import collections
import csv
import difflib
import math
import re
import sys

Cond = collections.namedtuple("Cond", "num unit cite text page members")
Change = collections.namedtuple("Change", "kind unit cite old new")
Promise = collections.namedtuple("Promise", "comment sentence page units check_draft context")
Row = collections.namedtuple("Row", "change promise score")

PAGE = re.compile(r"(?m)^=== PAGE (?:p-)?0*(\d+)\b.*$")
UNIT = re.compile(r"\s*(EQT|FUG|UN[FE]|GRP|CRG|RLP|ARE|SCN|TRT)\s?(\d{4})\b")
COND = re.compile(r"\s*([\dOoIl|)\]St]{1,4}|\?)([.,]?)\s*[\[({]\s*((?:LAC|40\s?CFR)[^\n]*)")
LONE_NUM = re.compile(r"\s*(?=\D*\d)([\dOoIl|)\]St]{1,4})[.,]?\s*$")
LONE_CITE = re.compile(r"\s*[\[{]\s*((?:LAC|40\s?CFR)[^\n]*[\])|}])\s*$")
MEMBER = re.compile(r"\b(EQT|FUG|UNF|ARE|RLP|SCN|TRT) ?(\d{1,4})\b")
FURNITURE = re.compile(r"\s*(AI\s?D?\s?I?D?:|A[lIL1]\s?ID|Activity N|Permit N|Air -|SPECIFIC REQ|Page \d+ of|=== )", re.I)
RESPONSE = re.compile(r"(?mi)^\s*LDEQ(?:'s)? Response to (?:Comment|Issue)s?\s*(?:Nos?\.?|#)?\s*(\d+)\s*[:.]?\s*$")
COMMENT = re.compile(r"(?mi)^\s*(?:Comment|Issue)\s*(?:No\.?|#)\s*(\d+)\S*\s*[\*\W]*$")
VERB = r"(?:add(?!ress)|amend|revis|includ|remov|incorporat|correct|updat|modif|chang|delet|replac|requir)"
# "the permit", "Permit No. 0180-00231-00", "proposed Specific Requirement 52"
THING = r"(?:permits?|specific (?:requirement|condition)s?)(?:\s+Nos?\.?)?(?:\s+[\w-]*\d[\w-]*(?:\s\d[\w-]*)?)?"
FUTURE = re.compile(r"\b(?:(?:LDEQ|the (?:department|office))\s+will\s+(?:also\s+|be\s+)*%s|"
                    r"%s\s+will\s+(?:also\s+)?be\s+%s|"
                    r"will\s+be\s+(?:added|incorporated)\s+(?:in|to|into)\s+the\s+(?:final\s+)?permit)\w*" % (VERB, THING, VERB), re.I)
PAST = re.compile(r"\b(?:LDEQ|the (?:department|office))\s+has\s+(?:also\s+)?%s\w*d\b|"
                  r"\band\s+has\s+amended\s+(?:the\s+)?(?:final\s+|proposed\s+)?permit|"
                  r"\b%s\s+(?:has|have)\s+(?:also\s+)?been\s+%s\w*d\b|"
                  r"\b(?:has|have)\s+been\s+(?:removed|deleted)\s+from\s+(?:the\s+(?:final\s+)?permit|(?:proposed\s+)?specific (?:requirement|condition))|"
                  r"\b(?:has|have)\s+been\s+(?:added|included|incorporated)\s+(?:in|to|into)\s+the\s+(?:final\s+)?permit" % (VERB, THING, VERB), re.I)
AGREES = re.compile(r"\bLDEQ\s+agrees\b[^.]*\b(?:(?:should|must|will)\s+be\s+%s|permit\b[^.]*\bshould\s+(?:explicitly\s+)?(?:includ|requir|restrict|limit))" % VERB, re.I)
STOP = set("a an the of to in and or for by be is are will that this with at on as it its from which was were has have "
           "shall not any all each than if do does under per these those such other ldeq ube permit permits requirement "
           "requirements condition conditions add added include included amend also comment comments response lac cfr "
           "require requiring required final proposed provision provisions".split())


class NoText(Exception):
    pass


def pages(text):
    """[(page number, text)]. Raises NoText when the file holds no readable words."""
    marks = list(PAGE.finditer(text))
    out = [(int(m[1]), text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)])
           for i, m in enumerate(marks)] or [(1, text)]
    if not re.search(r"[A-Za-z]{3}", "".join(t for _, t in out)):
        raise NoText("no text found; run bayou:document-ocr on the PDF first")
    return out


def norm_cite(raw):
    """OCR reads the roman numeral III as 111, 1I1, H1 and so on. Real numerals (IX, V, I) are left alone."""
    s = re.sub(r"\s+", " ", raw).strip(" []{}")
    if s.count("(") < s.count(")"):
        s = s.rstrip(")")
    m = re.match(r"LAC ?33[:;.] ?([^.\s]*)\.(.*)", s)
    if m:
        part = m[1]
        if part not in ("I", "V", "VII", "IX", "XI", "XV") and re.fullmatch(r"[1IlLiH\]|!0O/:]*", part):
            part = "III"
        return "LAC 33:%s.%s" % (part, m[2].replace(" ", ""))
    m = re.match(r"40 ?CFR ?(.*)", s)
    if m:
        rest = re.sub(r"(?<=[\d.]) (?=\d)", "", m[1].replace(",", ".").replace("¢", "c"))
        return "40 CFR " + rest
    return s


def _split_cite(rest):
    """A citation ends at its bracket, but a misread bracket can sit inside it ('33:11].2107.E.1]')."""
    for m in re.finditer(r"[\])}]+", rest):
        tail = rest[m.end():]
        if "]" not in m[0] and "}" not in m[0]:
            continue
        if re.match(r"[\dIl]*\.\d", tail):
            continue
        return rest[:m.start()] + m[0].rstrip("]}"), tail.strip()
    m = re.match(r"(\S+(?: CFR)? \S+)\s*(.*)", rest)
    return (m[1], m[2]) if m else (rest, "")


def _heading(line):
    """True for SPECIFIC REQUIREMENTS, including when OCR lost some of its letters."""
    line = line.strip(" :.|")
    return line.isupper() and difflib.SequenceMatcher(None, line, "SPECIFIC REQUIREMENTS", autojunk=False).ratio() >= 0.75


def _condition_pages(text):
    """Page numbers that hold numbered conditions. A page whose heading OCR dropped counts when it follows
    a condition page, has numbered conditions itself, and another headed page comes later."""
    pp = pages(text)
    headed = [bool(re.search(r"SPECIFIC\s+REQUIREMENTS", t[:600])) or any(map(_heading, t[:600].splitlines())) for _, t in pp]
    last = max((i for i, h in enumerate(headed) if h), default=-1)
    for i in range(1, last):
        if headed[i - 1] and any(map(COND.match, pp[i][1].splitlines())):
            headed[i] = True
    return {n for (n, _), h in zip(pp, headed) if h}


def _lines(body):
    return [l for l in re.sub(r"(?m)^(\s*[\[{]\s*(?:LAC|40\s?CFR))\s*\n", r"\1 ", body).splitlines() if l.strip()]


def _split_headings(body):
    """How many conditions on a page have their number and citation on separate lines."""
    lines = _lines(body)
    return sum(bool(LONE_NUM.match(a) and LONE_CITE.match(b) or LONE_CITE.match(a) and LONE_NUM.match(b))
               for a, b in zip(lines, lines[1:]))


def _join_headings(body, columns):
    """Lines of a page, with a condition's number and citation put back on one line when OCR read the
    columns separately. A citation with no number starts a condition only in a file laid out that way
    (columns), and only when it isn't the wrapped end of the condition above it."""
    lines = _lines(body)
    out, last, i = [], "", 0
    while i < len(lines):
        a, b = lines[i], lines[i + 1] if i + 1 < len(lines) else ""
        num, cite = (a, b) if LONE_NUM.match(a) and LONE_CITE.match(b) else (b, a) if LONE_CITE.match(a) and LONE_NUM.match(b) else ("", "")
        # The end of one condition ("[40 CFR 60.18]") can sit right above the next one's number and citation.
        if num is b and num and i + 2 < len(lines) and LONE_CITE.match(lines[i + 2]):
            num = ""
        if num:
            out.append("%s %s" % (num.strip().rstrip(".,"), cite.strip()))
            i += 2
        elif columns and LONE_CITE.match(a) and norm_cite(LONE_CITE.match(a)[1]) != last:
            out.append("? " + a.strip())
            i += 1
        else:
            out.append(a)
            i += 1
        m = COND.match(out[-1])
        if m:
            last = norm_cite(_split_cite(m[3])[0])
    return out


def conditions(text):
    """Numbered conditions from the pages headed SPECIFIC REQUIREMENTS."""
    out, unit, cur, wanted, members, listing = [], "", None, _condition_pages(text), (), False
    split = {n: _split_headings(t) for n, t in pages(text) if n in wanted}
    for n, body in pages(text):
        if n not in wanted:
            cur = None
            continue
        for line in _join_headings(body, split[n] or sum(split.values()) >= 5):
            if FURNITURE.match(line) or _heading(line):
                continue
            # A group's member list can wrap onto lines that hold nothing but unit numbers.
            head = re.match(r"\s*Group Members?\s*:?", line, re.I)
            if head or (listing and not MEMBER.sub("", line).strip()):
                members = (() if head else members) + tuple("%s %04d" % (k, int(n)) for k, n in MEMBER.findall(line))
                listing = True
                continue
            listing = False
            m = UNIT.match(line)
            if m:
                members = ()
                unit, cur = "%s %s" % (m[1].replace("UNE", "UNF"), m[2]), None
                continue
            m = COND.match(line)
            if m:
                cite, rest = _split_cite(m[3])
                # "Subpart IIII. [40 CFR ...]" can wrap so that the roman numeral starts a line.
                if cur and m[1] != "?" and not re.search(r"\d", m[1]) and (m[2] or not rest):
                    cur["text"].append(line.strip())
                    continue
                cur = {"num": m[1], "unit": unit, "cite": norm_cite(cite), "text": [rest], "page": n,
                       "members": members}
                out.append(cur)
            elif cur:
                cur["text"].append(line.strip())
    return _number([Cond(c["num"], c["unit"], c["cite"], " ".join(c["text"]), c["page"], c["members"]) for c in out])


def _number(conds):
    """Read each number, using its neighbours to settle a digit the OCR got wrong."""
    def read(s):
        s = s.translate(str.maketrans("OoIl|)]St", "001111151"))
        return int(s) if s.isdigit() else None
    nums = [read(c.num) for c in conds]
    # Trust the longest run of numbers that rises at least as fast as the conditions do; fill in the rest.
    best = [1 if n is not None else 0 for n in nums]
    prev = [None] * len(nums)
    for i, n in enumerate(nums):
        for k in range(i):
            if n is not None and nums[k] is not None and n - nums[k] >= i - k and best[k] + 1 > best[i]:
                best[i], prev[i] = best[k] + 1, k
    trusted, k = set(), max(range(len(nums)), key=best.__getitem__, default=None)
    while k is not None:
        trusted.add(k)
        k = prev[k]
    first = min(trusted, default=0)
    for i in range(len(nums)):
        if i not in trusted:
            nums[i] = (nums[first] or first + 1) - (first - i) if i < first else nums[i - 1] + 1
    return [c._replace(num=k) for c, k in zip(conds, nums)]


def gaps(conds):
    """Condition numbers that should exist but were not read: check these pages by eye."""
    have = {c.num for c in conds}
    return [n for n in range(min(have), max(have)) if n not in have] if have else []


def low_count(text, conds):
    """Why this list of conditions can't be trusted, or an empty string."""
    why, have = [], {c.page for c in conds}
    wanted = _condition_pages(text)
    if conds:
        top = max(c.num for c in conds)
        lost = top - len({c.num for c in conds if c.num <= top})
        # A permit cut to its own pages starts at 1; a missing start counts as unread too.
        if top >= 10 and lost > top * 0.1:
            why.append("%d of %d condition numbers were not read" % (lost, top))
    blank = wanted - have
    if len(blank) > max(1, len(wanted) * 0.1):
        why.append("%d of %d SPECIFIC REQUIREMENTS pages gave no condition" % (len(blank), len(wanted)))
    late = [n for n, t in pages(text) if n not in wanted and any(re.fullmatch(r"\W*SPECIFIC\s+REQUIREMENTS\W*", l) for l in t.splitlines())]
    if late:
        why.append("%d pages have that heading in the middle of the page, so their lines are scrambled" % len(late))
    return "; ".join(why)


def inventory_diff(draft, final):
    """([units only in the final], [units only in the draft]) as (unit, page, description), or None when
    either file has no INVENTORIES page. A unit counts as present if it appears anywhere in the other file,
    because OCR loses rows of the inventory table itself."""
    # A table rule beside the unit is often read as J.
    unit = re.compile(r"(?<![A-IK-Za-z])(EQT|FUG|UNF|GRP|CRG|RLP|ARE) ?(\d{4})\b[ |\[{_]*(.*)")

    def read(text):
        if not re.search(r"(?m)^\W*INVENTORIES\W*$", text):
            return None
        seen = {}
        for n, t in pages(text):
            for line in t.splitlines():
                for m in unit.finditer(line):
                    seen.setdefault("%s %s" % (m[1], m[2]), (n, m[3].strip()))
        return seen
    a, b = read(draft), read(final)
    if a is None or b is None:
        return None
    only = lambda x, y: [(u, *x[u]) for u in sorted(set(x) - set(y))]
    return only(b, a), only(a, b)


def _plain(s):
    s = re.sub(r"(?:LAC ?33|40 ?CFR)[^\s\]]*(?: ?[\d.]+\w*(?:\(\w+\))*)?", " ", s)
    s = re.sub(r"[il|!]", "1", s.lower()).replace("o", "0")
    return re.sub(r"[^a-z0-9.]+", " ", s).strip()


def _ratio(a, b):
    return difflib.SequenceMatcher(None, _plain(a), _plain(b), autojunk=False).ratio()


def _limits(s):
    """Numbers with a decimal or two or more digits, outside citations: a changed one is a changed limit."""
    s = re.sub(r"\[[^\]]*\]|\b(?:LAC ?33|40 ?CFR|CFR)\S*(?: ?[\d.]+\S*)?|\b\d+\.\d+\w*\(\S*", " ", s)
    return sorted(re.findall(r"(?<![\w.])\d+\.\d+|(?<![\w.])\d{2,}(?![\w.]*\()", s))


def diff(draft, final):
    """Changes between two condition lists. Condition numbers are ignored: they shift."""
    def section(c):
        return re.sub(r"[^a-z0-9.]", "", c.cite.lower())
    pairs, a_left, b_left = [], set(range(len(draft))), set(range(len(final)))

    def take(same_unit, same_cite, floor):
        cand = []
        for i in a_left:
            for j in b_left:
                a, b = draft[i], final[j]
                if (same_unit and a.unit != b.unit) or (same_cite and section(a) != section(b)):
                    continue
                r = _ratio(a.text, b.text)
                if r >= floor:
                    cand.append((r, i, j))
        for r, i, j in sorted(cand, key=lambda t: (-t[0], t[1], t[2])):
            if i in a_left and j in b_left:
                a_left.discard(i)
                b_left.discard(j)
                pairs.append((r, i, j))
    take(True, True, 0.6)
    take(True, False, 0.85)
    take(False, True, 0.85)
    out = []
    for r, i, j in pairs:
        a, b = draft[i], final[j]
        if r < 0.85 or _limits(a.text) != _limits(b.text):
            out.append((j, Change("reworded", b.unit, b.cite, a, b)))
        elif a.unit != b.unit:
            out.append((j, Change("moved", b.unit, b.cite, a, b)))
    out += [(j, Change("added", final[j].unit, final[j].cite, None, final[j])) for j in b_left]
    out += [(len(final) + i, Change("removed", draft[i].unit, draft[i].cite, draft[i], None)) for i in a_left]
    return [c for _, c in sorted(out, key=lambda t: t[0])]


def fold(changes, at_least=4):
    """Split off federal-rule swaps. Returns (kept changes, [(rule family, added, removed)])."""
    def family(c):
        m = re.match(r"40 CFR (\d+\.\d+)\d([a-z]*)", c.cite)
        return "40 CFR %sx%s" % (m[1], m[2]) if m and c.kind in ("added", "removed") else None
    count = collections.Counter(family(c) for c in changes)
    big = {f for f, n in count.items() if f and n >= at_least}
    folded = [(f, sum(family(c) == f and c.kind == "added" for c in changes),
               sum(family(c) == f and c.kind == "removed" for c in changes)) for f in sorted(big)]
    return [c for c in changes if family(c) not in big], folded


def _flow(text):
    """One string of running text plus a function giving the page at each offset."""
    pp = pages(text)
    seen = collections.Counter(l.strip() for _, t in pp for l in set(t.splitlines()) if l.strip())
    furniture = {l for l, n in seen.items() if n >= 3 and n > len(pp) * 0.3}
    buf, starts, at = [], [], 0
    for n, t in pp:
        starts.append((at, n))
        for line in t.splitlines():
            line = line.strip()
            if line and line not in furniture and not re.fullmatch(r"\W*\d{1,3}\W*", line):
                buf.append(line + "\n")
                at += len(line) + 1
    return "".join(buf), lambda pos: max(s for s in starts if s[0] <= pos)[1]


def _sentences(text, base=0):
    """(offset, sentence). Abbreviations such as 'No.' and 'Nos.' don't end one."""
    start = 0
    for m in re.finditer(r"[.!?][^\w\s]{0,3}(?=\s+[A-Z(“\"*]|\s*$)", text):
        if re.search(r"\b(?:Nos?|Inc|Dr|Mr|Ms|Mrs|St|U\.S|v|p|pp|Dept|Envtl|Att)\.$", text[start:m.end()]):
            continue
        s = text[start:m.end()]
        yield base + start + len(s) - len(s.lstrip()), re.sub(r"\s+", " ", s).strip()
        start = m.end()
    if text[start:].strip():
        yield base + start, re.sub(r"\s+", " ", text[start:]).strip()


def _refusal(s):
    return re.search(r"\bno\b[^.;]*\b(?:has|have|will)\s+(?:be|been)\b", s, re.I)


def _units(s):
    return ["%s %s" % u for u in re.findall(r"\b(EQT|FUG|UNF|GRP|CRG|RLP)S?\s?(\d{4})\b", s)]


def _headings(pattern, flow):
    """Heading matches. A wrapped cross-reference ('... see LDEQ Response to / Comment No. 22.') ends in a
    period and is out of sequence, which tells it from a real heading."""
    last = 0
    for m in pattern.finditer(flow):
        if re.search(r"\d\.\s*$", m[0]) and int(m[1]) != last + 1:
            continue
        last = int(m[1])
        yield m


def _footnote_promises(flow, page_at, marks):
    """Changes LDEQ announces in a footnote. A note at the foot of a page can sit under the next comment's
    heading or annotate the comment itself, so every comment on that page is named as a candidate."""
    named = [(m[0], m[2] or re.search(r"(\d+)\D*$", flow[m[0]:m[1]])[1]) for m in marks]
    ends = [m[0] for m in marks[1:]] + [len(flow)]
    for (start, end, no), stop in zip(marks, ends):
        if no:
            continue
        for m in re.finditer(r"(?m)^(?=[^\sA-Za-z]*[\d\u00b0\u00ae%*])[^\sA-Za-z]{1,5} +(?=LDEQ (?:has|will)\b)", flow[end:stop]):
            at = end + m.end()
            _, s = next(_sentences(flow[at:stop], at))
            past = PAST.search(s)
            if (past or FUTURE.search(s)) and not _refusal(s):
                n = page_at(at)
                on = [c for i, (b, c) in enumerate(named) if page_at(b) <= n and page_at((named[i + 1][0] if i + 1 < len(named) else len(flow)) - 1) >= n]
                label = "%s, footnote" % " or ".join(dict.fromkeys(on))
                yield Promise(label, s, n, tuple(_units(s)), bool(past), "")


def promises(text):
    """Sentences where LDEQ says it changed or will change the permit. When the document has numbered
    responses, only their text counts, because LDEQ reprints the comments."""
    flow, page_at = _flow(text)
    marks = sorted([(m.start(), m.end(), m[1]) for m in _headings(RESPONSE, flow)] +
                   [(m.start(), m.end(), None) for m in _headings(COMMENT, flow)])
    if any(m[2] for m in marks):
        blocks = [(e, marks[i + 1][0] if i + 1 < len(marks) else len(flow), no)
                  for i, (_, e, no) in enumerate(marks) if no]
    else:
        blocks = [(0, len(flow), "")]
    out = []
    for lo, hi, no in blocks:
        last, every, before = [], [], ""
        for pos, s in _sentences(flow[lo:hi], lo):
            here = _units(s)
            every += [u for u in here if u not in every]
            past = PAST.search(s)
            if (past or FUTURE.search(s) or AGREES.search(s)) and not _refusal(s):
                back = re.search(r"\b(?:aforementioned|these|those|each) (?:control |emission )?(?:devices?|units?|sources?|tanks?)", s)
                out.append(Promise(no, s, page_at(pos), tuple(every if back else here or last), bool(past), before))
            last, before = here or last, s
    if any(m[2] for m in marks):
        out += _footnote_promises(flow, page_at, marks)
    return out


def _words(s):
    s = re.sub(r"\b(?:EQT|FUG|UNF|GRP|CRG|RLP)S?\s?\d{4}", " ", re.sub(r"(?:LAC ?33|40 ?CFR)\S*(?: [\d.]+\S*)?", " ", s))
    s = s.lower().replace("nitrogen oxides", "nox")
    return {re.sub(r"(?:ations?|ing|ed|es|s|e)$", "", w) for w in re.findall(r"[a-z]{2,}", s) if w not in STOP}


def propose(changes, proms, floor=0.18):
    """Give each change its best-matching promise, or none. Returns (rows, promises with no change)."""
    texts = [_words((c.new or c.old).text) for c in changes]
    df = collections.Counter(w for t in texts for w in t)
    idf = lambda w: math.log(1 + len(texts) / (df[w] or 1))
    sections = lambda t: set(re.findall(r"40 ?CFR ?(\d+\.\d+[a-z]*)", t))
    rows, used = [], set()
    for c, words in zip(changes, texts):
        best = (0.0, None)
        for k, p in enumerate(proms if c.kind != "moved" else ()):
            if p.units and not {c.unit, *(c.new or c.old).members} & set(p.units):
                continue
            # A 40 CFR condition comes from the federal rule itself. LDEQ's own additions cite state authority.
            if c.cite.startswith("40 CFR") and "CFR" not in p.sentence:
                continue
            named = sections(p.sentence)
            if c.cite.startswith("40 CFR") and named:
                # The promise names the federal sections, so the section decides and not the wording.
                score = 0.9 if sections(c.cite) & named else 0.0
            else:
                want = _words(p.sentence)
                score = sum(idf(w) for w in want & words) / (sum(idf(w) for w in want) or 1.0)
                if len(want & words) < 2 and not named & sections((c.new or c.old).text):
                    score = 0.0
            if score > best[0]:
                best = (score, k)
        hit = best[1] is not None and best[0] >= floor
        if hit:
            used.add(best[1])
        rows.append(Row(c, proms[best[1]] if hit else None, round(best[0], 2)))
    met = {(proms[k].comment, proms[k].units) for k in used}
    return rows, [p for k, p in enumerate(proms) if k not in used and (p.comment, p.units) not in met]


def narrative(draft, final):
    """(page, sentence) for sentences in the final's running text that the draft lacks. Conditions are skipped."""
    def prose(text):
        # LDEQ sometimes binds the response to comments into the final permit.
        qa = [n for n, t in pages(text) if RESPONSE.search(t) or COMMENT.search(t)] if RESPONSE.search(text) else []
        skip = _condition_pages(text) | (set(range(min(qa), max(qa) + 1)) if qa else set())
        keep = "".join("=== PAGE %d ===\n%s\n" % (n, t) for n, t in pages(text)
                       if n not in skip and not re.search(r"INVENTORIES|EMISSION RATES|(?i:ROUTING/APPROVAL|basis for decision|public comments? response)", t[:600]))
        flow, page_at = _flow(keep or "=== PAGE 1 ===\nnone")
        return [(page_at(p), s) for p, s in _sentences(flow)]
    squash = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    flow = squash(" ".join(t for _, t in pages(draft)))
    shingles = {flow[i:i + 12] for i in range(len(flow))}
    out = []
    for n, s in prose(final):
        q = squash(s)
        if len(q) < 25 or q in flow:
            continue
        grams = [q[i:i + 12] for i in range(len(q) - 11)]
        if sum(g in shingles for g in grams) / len(grams) < 0.75:
            out.append((n, s))
    return out


def text_match(promise, new_text, floor=0.4):
    """The new running-text sentence that best fits a promise, or None."""
    want = _words(promise.sentence)
    # One file can hold both the final permit and the response, so the promise itself turns up as new text.
    best = max(((len(want & _words(s)) / (len(want) or 1), n, s) for n, s in new_text if s != promise.sentence), default=(0, 0, ""))
    return (best[1], best[2]) if best[0] >= floor else None


def in_draft(promise, draft):
    """(page, share of the promise's terms found there) for the draft page that best matches it."""
    want = _words(promise.sentence) - {"modifi", "modify", "month", "facility"}
    return max(((n, round(len(want & _words(t)) / (len(want) or 1), 2)) for n, t in pages(draft)), key=lambda x: x[1])


def draft_note(promise, draft, floor=0.65):
    """A warning when a promise worded in the past tense may describe something the draft already had."""
    n, share = in_draft(promise, draft)
    if not promise.check_draft or share < floor:
        return ""
    return "  CHECK DRAFT p. %d: it holds %d%% of these terms, so the change may predate the comments." % (n, round(share * 100))


def _load(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _clip(s, n=150):
    return s if len(s) <= n else s[:n - 1] + "…"


def table(a):
    draft, final, response = _load(a.draft), _load(a.final), _load(a.response)
    dc, fc, proms = conditions(draft), conditions(final), promises(response)
    print("PROPOSALS ONLY: check every row on the page images.\n")
    print("Conditions read: draft %d, final %d. Promises read: %d." % (len(dc), len(fc), len(proms)))
    for name, c in (("draft", dc), ("final", fc)):
        if gaps(c):
            print("Condition numbers not read in the %s (check by eye): %s" % (name, ", ".join(map(str, gaps(c)))))
    if not (dc and fc):
        print("No numbered conditions in one of the permits, so only promises and running text are compared.")
    bad = [(name, low_count(t, c)) for name, t, c in (("draft", draft, dc), ("final", final, fc)) if low_count(t, c)]
    for name, why in bad:
        print("WARNING, %s: %s." % (name, why))
    if bad:
        print("The condition comparison below isn't reliable. Render the text again with document-ocr's render-txt.py\n"
              "(it keeps printed rows together and handles sideways pages), or OCR those pages again. If the file\n"
              "holds more than one permit, cut it to one.")
    rows, unmet = propose(diff(dc, fc) if dc and fc else [], proms)
    linked = [r for r in rows if r.promise]
    kept, folded = fold([r.change for r in rows if not r.promise])
    moved = sum(c.kind == "moved" for c in kept)
    kept = [c for c in kept if c.kind != "moved"]
    print("\n## Changes that match a promise (%d)" % len(linked))
    for r in linked:
        c, x = r.change, r.change.new or r.change.old
        print("- %s %s %s, no. %d, p. %d: %s\n    comment %s, response p. %d (score %.2f): %s" % (
            c.kind, c.unit, c.cite, x.num, x.page, _clip(x.text), r.promise.comment or "(letter)", r.promise.page,
            r.score, _clip(r.promise.sentence, 260)))
    prose = narrative(draft, final)
    print("\n## Promises with no matching condition (%d)" % len(unmet))
    for p in unmet:
        print("- comment %s, response p. %d: %s%s" % (p.comment or "(letter)", p.page, _clip(p.sentence, 260), draft_note(p, draft)))
        hit = text_match(p, prose)
        if hit:
            print("    possible match in the final's running text, p. %d: %s" % (hit[0], _clip(hit[1], 260)))
    print("\n## Rule changes, grouped")
    for f, plus, minus in folded:
        print("- %s: %d added, %d removed" % (f, plus, minus))
    print("\n## Other condition changes (%d; %d more only changed unit)" % (len(kept), moved))
    for c in kept:
        x = c.new or c.old
        print("- %s %s %s, no. %d, %s p. %d: %s" % (c.kind, c.unit, c.cite, x.num, "final" if c.new else "draft", x.page, _clip(x.text)))
    units = inventory_diff(draft, final)
    print("\n## Emission units in only one permit%s" % ("" if units else ": not compared, no INVENTORIES page in one of them"))
    for name, found in zip(("final", "draft"), units or ()):
        for u, n, what in found:
            print("- only in the %s: %s, p. %d: %s" % (name, u, n, _clip(what, 80)))
    print("\n## New sentences in the final's running text (%d)" % len(prose))
    for n, s in prose[:a.limit]:
        print("- p. %d: %s" % (n, _clip(s, 260)))
    if len(prose) > a.limit:
        print("  … %d more; raise --limit" % (len(prose) - a.limit))
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow("change unit citation draft_page final_page text comment response_page response_text score link delivery".split())
            for r in rows:
                c, p = r.change, r.promise
                w.writerow([c.kind, c.unit, c.cite, c.old.page if c.old else "", c.new.page if c.new else "",
                            (c.new or c.old).text, p.comment if p else "", p.page if p else "", p.sentence if p else "", r.score, "", ""])
        print("\nWrote %s; fill in link and delivery after checking." % a.csv)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table")
    for f in ("draft", "final", "response"):
        t.add_argument("--" + f, required=True)
    t.add_argument("--csv")
    t.add_argument("--limit", type=int, default=40)
    for f in ("conditions", "promises"):
        sub.add_parser(f).add_argument("file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "table":
            table(a)
        elif a.cmd == "conditions":
            text = _load(a.file)
            conds = conditions(text)
            if low_count(text, conds):
                print("WARNING: %s." % low_count(text, conds), file=sys.stderr)
            for c in conds:
                print("p. %d  %s  %d [%s] %s" % (c.page, c.unit, c.num, c.cite, _clip(c.text)))
        else:
            for p in promises(_load(a.file)):
                print("p. %d  comment %s  %s  %s" % (p.page, p.comment or "(letter)", ",".join(p.units), p.sentence))
    except NoText as e:
        sys.exit("uptake.py: %s" % e)


if __name__ == "__main__":
    main()
