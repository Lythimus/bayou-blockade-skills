"""Conduit-issuer side of a bond: LPFA TEFRA notices, and LPFA, port and Ascension IDB board agendas
(la-bond-dockets issuer_agendas.py). Two sources share this module, as the LED sources share led.py."""
import datetime as dt
import types

from . import common as c

SCRIPT = "la-bond-dockets/issuer_agendas.py"
ISSUERS = ("lpfa", "portsl", "portnola", "portgbr", "ascension-idb")
AHEAD_DAYS = 60


# ---------------------------------------------------------------- LPFA TEFRA notices

def notice_item(r, matched):
    hearing = c.written_date(r.get("hearing"))
    it = {"key": r["url"], "date": r.get("posted") or "",
          "title": "LPFA notice %s: %s" % (r.get("posted"), r.get("title")),
          "url": r["url"], "flag": "TEFRA notice", "match": matched,
          "fields": {"borrower": r.get("borrower"), "par not to exceed": r.get("par_not_to_exceed"),
                     "location": r.get("project_location"), "IRC section cited": r.get("irc_section_cited"),
                     "hearing": r.get("hearing")},
          "track": {"title": r.get("title"), "hearing": r.get("hearing"), "par": r.get("par_not_to_exceed"),
                    "borrower": r.get("borrower"), "location": r.get("project_location")}}
    if hearing:
        it["deadline"] = {"date": hearing, "what": "LPFA TEFRA hearing; written views go to the Authority before it"}
    return it


def fetch_notices(cfg, since, until):
    terms, parishes = cfg.get("terms", []), cfg.get("parishes", [])
    rows = c.run_json(SCRIPT, ["lpfa-notices", "--since", since.isoformat(), "--json"], timeout=300)
    items = []
    for r in rows:
        if (r.get("posted") or "") > until.isoformat():
            continue
        text = " ".join(str(r.get(k) or "") for k in ("title", "borrower", "project_location"))
        matched = ["term %r" % t for t in c.matches(text, terms)]
        # The notice names a parish only in the project location line ("... in Ascension Parish").
        matched += ["parish %s" % p for p in c.matches(r.get("project_location") or "", parishes)]
        if matched:
            items.append(notice_item(r, matched))
    return {"items": items, "checked": ["%d LPFA public notices posted %s to %s" % (len(rows), since, until)], "gaps": []}


lpfa_notices = types.SimpleNamespace(
    NAME="lpfa-notices", NEEDS=("terms", "parishes"), INPUTS=("terms", "parishes"), COMPLETE=False, REPLAYABLE=True,
    SUMMARY="LPFA TEFRA public notices naming a term, or a watched parish in the project location, with the hearing date",
    fetch=fetch_notices)


# ---------------------------------------------------------------- issuer board agendas

def doc_item(d, issuer_name, terms, today):
    hits = d.get("user_term_hits") or []
    contexts = [h["context"][:240] for h in hits]
    it = {"key": d["url"], "date": d.get("date") or "",
          "title": "%s %s%s %s: %d passage(s) naming a term" % (issuer_name, d.get("kind"), " (%s)" % d["stage"] if d.get("stage") else "",
                                                                d.get("date"), len(hits)),
          "url": d["url"], "flag": "notice of sale" if any(h.get("notice_of_sale") for h in hits) else d.get("kind", ""),
          "match": ["term %r" % t for t in c.matches(" ".join(contexts), terms)],
          "fields": {"passages": " | ".join("p.%d: %s" % (h["page"], h["context"][:200]) for h in hits[:3])},
          "track": {"passages": contexts, "stage": d.get("stage")}}
    if d.get("kind") == "agenda" and (d.get("date") or "") >= today:
        it["deadline"] = {"date": d["date"], "what": "%s board meeting with a watched term on the agenda" % issuer_name}
    return it


def fetch_agendas(cfg, since, until):
    terms = cfg.get("terms", [])
    issuers = ((cfg.get("options") or {}).get("issuer-agendas") or {}).get("issuers") or ISSUERS
    today = dt.date.today()
    end = until + dt.timedelta(days=AHEAD_DAYS) if until >= today else until
    grep = "|".join(c.term_regex(t).pattern for t in terms)
    items, checked, gaps, read = [], [], [], 0
    for key in issuers:
        args = ["agendas", key, "--since", since.isoformat(), "--until", end.isoformat(), "--grep", grep, "--only", "--json"]
        try:
            j = c.run_json(SCRIPT, args)
        except c.GuardStop as e:
            gaps.append("%s: download guard (%s); run `issuer_agendas.py agendas %s --since %s --yes` once to fill the cache"
                        % (key, e, key, since))
            continue
        except Exception as e:  # a changed page layout at one issuer must not hide the others
            gaps.append("%s: %s" % (key, e))
            continue
        read += 1
        docs = j.get("documents", [])
        scanned = [d for d in docs if not d.get("text_layer")]
        items += [doc_item(d, j.get("issuer") or key, terms, today.isoformat()) for d in docs
                  if d.get("text_layer") and d.get("user_term_hits")]
        if scanned:
            # The Port of Greater Baton Rouge posts every agenda as a scan, so one line per issuer, newest first.
            scanned.sort(key=lambda d: d.get("date") or "", reverse=True)
            gaps.append("%s: %d scanned document(s) not searched (OCR with bayou:document-ocr), newest %s %s %s" % (
                key, len(scanned), scanned[0].get("kind"), scanned[0].get("date"), scanned[0]["url"]))
        checked.append("%s: %d document(s) %s to %s" % (key, len(docs), since, end))
    if not read:
        raise RuntimeError("no issuer could be read: " + "; ".join(gaps))
    return {"items": items, "checked": checked, "gaps": gaps}


issuer_agendas = types.SimpleNamespace(
    NAME="issuer-agendas", NEEDS=("terms",), INPUTS=("terms",), COMPLETE=False, REPLAYABLE=True,
    SUMMARY="LPFA, Port of South Louisiana, Port of New Orleans, Port of Greater Baton Rouge and Ascension IDB agendas "
            "and minutes naming a term (meetings in the window and the next 60 days); a notice of sale is flagged",
    fetch=fetch_agendas)

SOURCES = (lpfa_notices, issuer_agendas)
