"""State Bond Commission agenda items that match a watched term."""
from . import common as c

NAME = "sbc"
NEEDS = ("terms",)
INPUTS = ("terms",)  # config keys whose change alters what fetch returns
COMPLETE = False
REPLAYABLE = True
SUMMARY = "State Bond Commission agenda items matching a term, for meetings in the window (and the next 60 days); caption, par or stage changes are reported"

SCRIPT = "la-bond-dockets/sbc_dockets.py"
AHEAD_DAYS = 60  # the Preliminary agenda posts about a week before a meeting


def fetch(cfg, since, until):
    import datetime as dt
    terms = cfg.get("terms", [])
    # Upcoming meetings matter most, so read past `until` unless replaying a past window.
    end = until + dt.timedelta(days=AHEAD_DAYS) if until >= dt.date.today() else until
    try:
        j = c.run_json(SCRIPT, ["search"] + terms + ["--from", since.isoformat(), "--to", end.isoformat(), "--json"])
    except c.GuardStop as e:
        raise RuntimeError("download guard stopped the search (%s); shorten the window or run "
                           "`sbc_dockets.py --yes search ...` once to fill the cache" % e)
    items = []
    for h in j.get("hits", []):
        key = "%s|%s" % (h.get("docket") or "item %s%s" % (h.get("item_no"), h.get("sub_item") or ""), h.get("meeting_date"))
        it = {"key": key, "date": h.get("meeting_date") or "",
              "title": "%s item %s, %s: %s (%s) %s" % (h.get("meeting_date"), h.get("item_no"), h.get("docket") or "no docket",
                                                    h.get("issuer") or "?", h.get("project_caption") or "no caption",
                                                    "$%s" % format(h["par_amount"], ",") if h.get("par_amount") else ""),
              "url": h.get("url") or "", "flag": h.get("status_stamp") or "",
              "match": c.matches(h.get("raw_text"), terms),
              "fields": {"bond type": h.get("bond_type"), "volume cap": "yes" if h.get("volume_cap") else "no",
                         "agenda stage": h.get("stage"), "section": h.get("section")},
              "track": {"caption": h.get("project_caption"), "par": h.get("par_amount"), "stage": h.get("stage"),
                        "stamp": h.get("status_stamp"), "text": h.get("raw_text")}}
        if (h.get("meeting_date") or "") >= dt.date.today().isoformat():
            it["deadline"] = {"date": h["meeting_date"], "what": "State Bond Commission meeting; written comments go by the "
                                                                  "agenda footer's instructions, usually the day before"}
        items.append(it)
    gaps = ["not searched (agenda not parsed): %s" % u for u in j.get("not_searched", [])]
    checked = ["%d SBC agendas: %s" % (len(j.get("searched", [])), ", ".join(j.get("searched", [])) or "none")]
    return {"items": items, "checked": checked, "gaps": gaps}
