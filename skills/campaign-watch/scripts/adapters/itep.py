"""ITEP project applications and QJ/EZ advance notifications received on LED FastLane."""
from . import common as c

NAME = "itep"
NEEDS = ("parishes", "terms")
INPUTS = ("parishes", "terms")  # config keys whose change alters what fetch returns
COMPLETE = False
REPLAYABLE = True
SUMMARY = "FastLane ITEP project applications (2025 rules) and QJ/EZ advance notifications received in the window, by parish and by term, with the Local ITEP Committee due date"

SCRIPT = "itep-lookup/fastlane.py"
PUBLIC = "https://fastlaneng.louisianaeconomicdevelopment.com/public/reports"
# RTA filers are mostly homeowners restoring a house, named on the record; opt in with
# cfg["options"]["itep"]["programs"].
DEFAULT_PROGRAMS = ("ITE", "QJ", "EZ")


def money(v):
    return "$%s" % format(int(v), ",") if v else None


REREAD_MAX = 60  # projects re-read by ID each run once they leave the received-date window


def pull(report, programs, since, until, parishes=None, term=None):
    args = ["--json", "search"] + ([term] if term else []) + ["--report", report, "--program", ",".join(programs)]
    if since:
        args += ["--received-from", since.isoformat(), "--received-to", until.isoformat()]
    if parishes:
        args += ["--parish", ",".join(parishes)]
    return c.run_json(SCRIPT, args)


def item(r, why):
    conf = bool(r.get("confidential"))
    name = "confidential project" if conf else "%s — %s" % (r.get("company") or "?", r.get("project_name") or "?")
    it = {"key": r["id"], "date": r.get("received") or "",
          "title": "%s %s (%s, %s rules): %s" % (r["id"], r.get("program"), r.get("parish") or "parish not given",
                                                 (r.get("rules") or "?").replace(" Rules", ""), name),
          "url": PUBLIC, "flag": "confidential" if conf else ("application" if r.get("form") == "projectApplication" else "advance notification"),
          "match": [why],
          "fields": {"est. investment": money(r.get("est_investment")), "LED est. benefit": money(r.get("est_benefit")),
                     "product": (r.get("product") or "")[:120], "NAICS": r.get("naics"), "city": r.get("city"),
                     "project start": r.get("project_start"), "status": r.get("status")},
          "track": {"status": r.get("status"), "board_dates": r.get("board_dates"), "est_investment": r.get("est_investment"),
                    "lic_due": r.get("lic_due"), "company": r.get("company"), "confidential": conf}}
    if r.get("lic_due"):
        it["deadline"] = {"date": r["lic_due"], "what": "Local ITEP Committee due date (FastLane field; confirm with the parish)"}
    elif r.get("board_dates"):
        future = [d for d in r["board_dates"] if d >= (r.get("received") or "")]
        if future:
            it["deadline"] = {"date": future[-1], "what": "Board of Commerce & Industry date on FastLane"}
    return it


def fetch(cfg, since, until):
    programs = list(((cfg.get("options") or {}).get("itep") or {}).get("programs") or DEFAULT_PROGRAMS)
    adv_programs = [p for p in programs if p != "ITE"]
    items, checked, gaps = [], [], []

    def run(label, **kw):
        out = []
        for report, progs in (("application", ["ITE"] if "ITE" in programs else []), ("advance", adv_programs)):
            if not progs:
                continue
            try:
                rows = pull(report, progs, since, until, **kw)
            except c.GuardStop as e:
                gaps.append("%s %s: %s" % (label, report, e))
                continue
            checked.append("%s, %s %s: %d" % (label, "/".join(progs), "applications" if report == "application" else "advance notifications", len(rows)))
            out += rows
        return out

    parishes = cfg.get("parishes", [])
    if parishes:
        items += [item(r, "parish %s" % r.get("parish")) for r in run("parishes " + ", ".join(parishes), parishes=parishes)]
    for t in cfg.get("terms", []):
        items += [item(r, "term %r" % t) for r in run("term %r statewide" % t, term=t)]
    # The received-date window drops a project a month after filing, but its status, board date and
    # LIC date keep moving, so every project already in the snapshot is read again by its ID.
    have = {i["key"] for i in items}
    tracked = [k for k in sorted((cfg.get("snapshots") or {}).get(NAME, {})) if k not in have]
    if len(tracked) > REREAD_MAX:
        gaps.append("%d tracked projects; only the newest %d re-read by ID" % (len(tracked), REREAD_MAX))
        tracked = tracked[-REREAD_MAX:]
    for pid in tracked:
        program = pid.rsplit("-", 1)[-1].upper()
        report = "application" if program == "ITE" else "advance"
        try:
            rows = [r for r in pull(report, [program], None, None, term=pid) if r.get("id") == pid]
        except (c.GuardStop, RuntimeError) as e:
            gaps.append("%s not re-read: %s" % (pid, e))
            continue
        items += [item(r, "tracked") for r in rows]
    if tracked:
        checked.append("%d tracked project(s) re-read by ID" % len(tracked))
    conf = sum(1 for i in items if i["flag"] == "confidential")
    if conf:
        checked.append("%d confidential record(s): parish, program and amount only" % conf)
    return {"items": items, "checked": checked, "gaps": gaps}
