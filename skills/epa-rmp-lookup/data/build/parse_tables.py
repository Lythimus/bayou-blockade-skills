"""Extract EPA OCA guidance (2009) Reference Tables 1-12 from pdftotext -layout output."""
import json, re, sys
lines = open(sys.argv[1], errors="ignore").read().split("\n")
starts = {}
for i, l in enumerate(lines):
    m = re.match(r"^\s*Reference Table (\d+)\s*$", l)
    if m and int(m.group(1)) <= 13 and int(m.group(1)) not in starts:
        starts[int(m.group(1))] = i
def block(n):
    return lines[starts[n]:starts[n + 1]]
def page(b):
    for l in reversed(b):
        m = re.search(r"(\d+)\s*-\s*(\d+)\s*$", l.strip())
        if m and len(l.strip()) < 70 and ("April" in l or l.strip().startswith(m.group(0)) or True):
            pass
    pages = [re.search(r"(\d+ ?- ?\d+)\s*$", l.strip()).group(1).replace(" ", "") for l in b
             if re.search(r"^(April 15, 1999\s+)?\d+ ?- ?\d+\s*$", l.strip())]
    return pages[-1] if pages else None
num = lambda s: float(s.replace(",", ""))
def dist(tok):
    tok = tok.strip()
    if tok in ("*", "**", ">25", ">25*"): return 25.0, True       # table: report as 25 miles
    if tok in ("#", "<0.1", "<0.1*"): return 0.1, False           # table: report as 0.1 mile
    return float(tok), False
out = {}
for n in (1, 2, 3, 4):
    b = block(n); rows = []
    for l in b:
        for lo, hi, d in re.findall(r"([\d,.]+)\s*-\s*([\d,.]+)\s+([\d.]+)(?=\s|$)", l):
            rows.append([num(lo), num(hi), float(d)])
        m = re.search(r">\s*([\d,]+)\s+>25", l)
        if m: rows.append([num(m.group(1)), None, 25.0])
    rows.sort(key=lambda r: r[0])
    out[str(n)] = {"title": " ".join(x.strip() for x in b[1:3]), "kind": "ratio", "page": page(b), "rows": rows}
for n in (5, 6, 7, 8):
    b = block(n); ends = None; rows = []
    for l in b:
        t = l.split()
        if ends is None and len(t) >= 10 and all(re.match(r"^0\.\d+$|^\d$", x) for x in t):
            ends = [float(x) for x in t]; continue
        if ends and t and re.match(r"^[\d,]+$", t[0]) and len(t) == len(ends) + 1:
            rows.append([num(t[0])] + [dist(x)[0] for x in t[1:]])
    out[str(n)] = {"title": " ".join(x.strip() for x in b[1:3]), "kind": "dense", "page": page(b), "endpoints": ends, "rows": rows}
for n in (9, 10, 11, 12):
    b = block(n); rows = []
    tok = r"^(<0\.1\*?|\*{1,2}|[\d.]+)$"
    for l in b:
        if "April" in l:
            continue
        t = l.split()
        if not t or not re.match(r"^[\d,]+$", t[0]) or not all(re.match(tok, x) or re.match(r"^[\d,]+$", x) for x in t):
            continue
        if len(t) == 6:
            groups = [t[0:3], t[3:6]]
        elif len(t) == 5:   # a merged "<0.1*" urban cell spans the first rows of Table 10
            groups = [t[0:2] + ["<0.1*"], t[2:5]]
        elif len(t) == 3:
            groups = [t]
        else:
            raise SystemExit("table %d: unexpected row %r" % (n, l))
        for r, ru, ur in groups:
            star = lambda x: dist(">25" if x in ("*", "**") else x)[0]
            rows.append([num(r), star(ru), star(ur)])
    rows.sort(key=lambda x: x[0])
    out[str(n)] = {"title": " ".join(x.strip() for x in b[1:3]), "kind": "chemical", "page": page(b), "rows": rows}
json.dump(out, open(sys.argv[2], "w"), indent=0)
for k, v in out.items():
    print(k, v["kind"], v["page"], len(v["rows"]), v.get("endpoints") and len(v["endpoints"]), v["title"][:110])
