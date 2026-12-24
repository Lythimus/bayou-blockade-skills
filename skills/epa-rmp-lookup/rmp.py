#!/usr/bin/env python3
"""EPA Risk Management Program (CAA 112(r)) data for a facility: regulated substances and quantities by
process, program levels, prevention program, emergency response, executive summary, accident history.

Source: the Data Liberation Project's FOIA'd copy of EPA's RMP database, published as static JSON
(https://data-liberation-project.github.io/epa-rmp-viewer/). CC BY-SA 4.0. EPA itself no longer
publishes RMP data online. Off-site consequence analysis (worst-case / alternative scenarios) and
facility emergency-contact names are not in this data.

Run with: uv run -q --no-project python -I rmp.py <command> ...
Cache: ~/.cache/bayou/epa-rmp-lookup/ (state lists, facility indexes, lookups: 7 days; submissions:
kept, since a validated submission never changes).

  rmp.py health                                       sources up, data vintage
  rmp.py search "<name>" [--state LA] [--city X]      facilities by current or previous name
  rmp.py near <lat> <lon> --radius-km N [--state LA]  facilities by distance from a point
  rmp.py facility <EPAFacilityID> [--submission ID]   chemicals, processes, prevention, ER, accidents
  rmp.py accidents <EPAFacilityID> [--csv out.csv]    every accident across all submissions, deduped
  rmp.py summary <EPAFacilityID|submission ID>        executive summary text
  rmp.py crosswalk <EPAFacilityID>                    FRS registry ID and other program IDs
  rmp.py oca                                          how to see worst-case scenario data (not online)
  rmp.py estimate <EPAFacilityID> [--receptors]       screening worst-case distances by EPA's 2009 OCA
         [--radius-mi N] [--extra list.csv]           guidance method (toxic gases, toxic liquids by pool
                                                      evaporation, flammables) from the reported quantities
  rmp.py receptors (<lat> <lon> | --facility ID) --radius-km N [--extra list.csv]
                                                      schools, colleges (NCES), nursing homes, hospitals (CMS),
                                                      plus any list the user supplies (child care, say)

The screening estimate is computed here from public section-1 quantities. It is not the facility's own
off-site consequence analysis (RMP sections 2-5, 40 CFR 1400.2(i)), which stays reading-room only.
"""
import argparse
import csv
import datetime
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CACHE = os.path.expanduser("~/.cache/bayou/epa-rmp-lookup")
TTL = 7 * 24 * 3600
UA = "Mozilla/5.0 (bayou-epa-rmp-lookup)"
BASE = "https://data-liberation-project.github.io/epa-rmp-viewer/data/"
VIEWER = "https://data-liberation-project.github.io/epa-rmp-viewer/#/"
CHANGES = "https://api.github.com/repos/data-liberation-project/epa-rmp-spreadsheets/contents/data/changes"
FRS = "https://data.epa.gov/efservice/FRS_PROGRAM_FACILITY/"
ATTRIB = "EPA RMP database via the Data Liberation Project (FOIA), CC BY-SA 4.0"
# Territories east of the antimeridian legitimately carry positive longitudes.
EAST_LON_STATES = {"GU", "MP"}
NOT_IN_DATA = ("Not in this data: the facility's own off-site consequence analysis (worst-case and alternative "
               "release scenarios; federal reading rooms only, see `oca`; `estimate` computes an independent "
               "screening estimate instead) and facility emergency-contact names, titles and 24-hour phones "
               "(only the coordinating response agency and LEPC are present).")
HERE = os.path.dirname(os.path.abspath(__file__))
NCES = "https://services1.arcgis.com/Ua5sjt3LWTPigjyD/arcgis/rest/services/%s/FeatureServer/0/query"
NCES_LAYERS = (("Public_School_Locations_Current", "public school"),
               ("Private_School_Locations_Current", "private school"),
               ("Postsecondary_School_Locations_Current", "college"))
CMS = "https://data.cms.gov/provider-data/api/1/datastore/query/%s/0"
CMS_NURSING, CMS_HOSPITAL = "4pq5-n9py", "xubh-q36u"
GEOCODER_BATCH = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
MI_PER_KM = 0.621371
NOT_COVERED = ("Not covered: child care centers, jails and prisons, parks, churches, and homes. HIFLD's "
               "statewide child care and nursing home layers no longer answer (checked 2026-12-08), and no "
               "statewide public child care layer with points was found. In Louisiana, request the licensed "
               "early learning center list (name, address, license type) from the LDOE Division of Licensing "
               "and merge it with --extra. A receptor missing here is not absent: check the parish's own list.")
ESTIMATE_FRAME = (
    "Screening estimate by EPA's 2009 Offsite Consequence Analysis guidance (reference tables, pool "
    "evaporation Equations 3-3 to 3-5, and Equation C-2), computed by this skill from the quantity the facility reported for each process. It is NOT the "
    "facility's worst-case scenario: the rule (40 CFR 68.25(b)) uses the largest single vessel or pipe, which "
    "can be much smaller than the process total used here, and the facility may model with passive "
    "mitigation or another method. Worst-case weather (F stability, 1.5 m/s wind). Confirm the facility's own "
    "figure through a federal reading room or EPA's Vulnerable Zone Indicator System (`oca`).")
ACC_NOTE = ("Each RMP submission lists only accidents in the 5 years before it, so the all-time list is built "
            "from every submission; accidents on the same day are treated as one event and the newest "
            "submission's version is kept (the Data Liberation Project's rule). A facility listing none is "
            "'none reported', not 'none occurred'. RMP accident criteria (on-site deaths, injuries or significant "
            "property damage; known off-site deaths, injuries, evacuations, sheltering in place, property or "
            "environmental damage) are far narrower than NRC reportable-quantity releases.")


class SourceDown(Exception):
    pass


def die(msg, code=2):
    print(msg, file=sys.stderr)
    sys.exit(code)


def today():
    return datetime.date.today().isoformat()


# ---------------------------------------------------------------- HTTP and cache

def _get(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise SourceDown("%s: HTTP %s" % (url, e.code))
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise SourceDown("%s: %s" % (url, e))


def fetch_json(rel, ttl=TTL, refresh=False):
    """JSON at BASE+rel, or None when the file does not exist (unknown ID)."""
    path = os.path.join(CACHE, rel)
    fresh = os.path.exists(path) and (ttl is None or time.time() - os.path.getmtime(path) < ttl)
    if fresh and not refresh:
        with open(path) as fh:
            return json.load(fh)
    try:
        body = _get(BASE + rel)
    except SourceDown:
        if os.path.exists(path):
            print("note: %s unreachable; using cached copy" % (BASE + rel), file=sys.stderr)
            with open(path) as fh:
                return json.load(fh)
        raise
    if body is None:
        return None
    data = json.loads(body)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as fh:
        fh.write(body)
    os.replace(path + ".part", path)
    return data


_lookups = None


def lookups(refresh=False):
    global _lookups
    if _lookups is None:
        _lookups = fetch_json("lookups/lookups.json", refresh=refresh) or {}
    return _lookups


def decode(kind, code):
    if code is None:
        return None
    return lookups().get(kind, {}).get(str(code), str(code))


def submission(sid, refresh=False):
    return fetch_json("submissions/%s.json" % sid, ttl=None, refresh=refresh)


def detail(fid, refresh=False):
    d = fetch_json("facilities/detail/%s.json" % fid, refresh=refresh)
    if d is None:
        die("EPAFacilityID %s not found in the RMP data (vintage: see `health`)" % fid, 3)
    return d


def state_facilities(state, refresh=False):
    st = fetch_json("facilities/by-state/%s.json" % state.upper(), refresh=refresh)
    if st is None:
        die("no RMP state file for %r (use a two-letter code)" % state, 3)
    out = []
    for c in st.get("counties", []):
        for f in c.get("facilities", []):
            f = dict(f)
            f["county"] = c.get("name")
            f["state"] = state.upper()
            out.append(f)
    return out


def fix_lon(lat, lon, state):
    """Longitude with a dropped minus sign restored; second value says whether it was flipped."""
    if lon is None:
        return lon, False
    if lon > 0 and state not in EAST_LON_STATES:
        return -lon, True
    return lon, False


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def vintage(facs):
    dates = [f["sub_last"]["date_val"] for f in facs if f.get("sub_last", {}).get("date_val")]
    return max(dates) if dates else None


def src(rel):
    return {"source": BASE + rel, "attribution": ATTRIB, "retrieved": today()}


def yes_flags(rec, prefix):
    """Names of Yes-valued flags with a prefix, plus any free-text 'Other' entry."""
    out = []
    for k, v in rec.items():
        if not k.startswith(prefix):
            continue
        if v == "Yes" and not k.endswith(("None", "NoneRequired")):
            out.append(k[len(prefix):])
        elif "Other" in k and v not in (None, "", "No", "Yes"):
            out.append("other: %s" % v)
    return out


def d10(s):
    return s[:10] if isinstance(s, str) else s


# ---------------------------------------------------------------- commands

def cmd_health(a):
    res = {"retrieved": today(), "checks": []}
    states = fetch_json("facilities/states.json", refresh=a.refresh)
    res["checks"].append({"what": "states.json", "ok": bool(states),
                          "facilities": sum(s["count"] for s in states or []), "states": len(states or [])})
    la = state_facilities("LA", a.refresh)
    res["checks"].append({"what": "by-state/LA.json", "ok": bool(la), "facilities": len(la),
                          "active": sum(1 for f in la if not f["sub_last"].get("date_dereg")),
                          "latest_validation": vintage(la)})
    lk = lookups(a.refresh)
    res["checks"].append({"what": "lookups.json", "ok": bool(lk), "chemicals": len(lk.get("ChemicalID", {}))})
    try:
        ch = json.loads(_get(CHANGES) or b"[]")
        months = sorted(x["name"] for x in ch if x.get("type") == "dir")
        res["checks"].append({"what": "DLP data updates (epa-rmp-spreadsheets/data/changes)", "ok": bool(months),
                              "latest_update": months[-1] if months else None})
    except (SourceDown, ValueError) as e:
        res["checks"].append({"what": "DLP data updates", "ok": False, "error": str(e)})
    return res


def cmd_search(a):
    q = norm(a.name)
    words = q.split()
    states = [s.strip().upper() for s in a.state.split(",")]
    hits, allf = [], []
    for st in states:
        facs = state_facilities(st, a.refresh)
        allf += facs
        for f in facs:
            names = [f["name"]] + f.get("names_prev", [])
            hay = " | ".join(norm(n) for n in names) + " | " + norm(f.get("address")) + " | " + norm(f.get("city"))
            if not all(w in hay for w in words):
                continue
            if a.city and norm(a.city) not in norm(f.get("city")):
                continue
            if f["sub_last"].get("date_dereg") and not a.include_dereg:
                continue
            hits.append(row(f))
    hits.sort(key=lambda r: (r["deregistered"] is not None, r["name"]))
    out = {"query": a.name, "states": states, "results": hits, "data_through": vintage(allf)}
    out.update(src("facilities/by-state/"))
    if not hits:
        out["hint"] = ("no match; RMP names are the operator's own (e.g. 'Equilon Enterprises LLC dba Shell-NORCO'), "
                       "so search a distinctive word, add --include-dereg, or use `near`")
    return out


def row(f, extra=None):
    s = f["sub_last"]
    lon, flipped = fix_lon(s.get("lat_sub"), s.get("lon_sub"), f.get("state"))
    r = {"EPAFacilityID": f["EPAFacilityID"], "name": f["name"], "names_prev": f.get("names_prev", []),
         "address": f.get("address"), "city": f.get("city"), "county": f.get("county"),
         "latest_submission": s.get("id"), "validated": s.get("date_val"), "deregistered": s.get("date_dereg"),
         "lat": s.get("lat_sub"), "lon": lon, "lon_sign_fixed": flipped,
         "accidents_latest_sub": s.get("num_accidents"), "latest_accident": s.get("latest_accident")}
    if extra:
        r.update(extra)
    return r


def cmd_near(a):
    states = [s.strip().upper() for s in a.state.split(",")]
    hits, allf = [], []
    for st in states:
        facs = state_facilities(st, a.refresh)
        allf += facs
        for f in facs:
            s = f["sub_last"]
            if s.get("lat_sub") is None or s.get("lon_sub") is None:
                continue
            lon, _ = fix_lon(s["lat_sub"], s["lon_sub"], st)
            d = haversine_km(a.lat, a.lon, s["lat_sub"], lon)
            if d <= a.radius_km and (a.include_dereg or not s.get("date_dereg")):
                hits.append(row(f, {"distance_km": round(d, 3)}))
    hits.sort(key=lambda r: r["distance_km"])
    out = {"point": [a.lat, a.lon], "radius_km": a.radius_km, "states": states, "results": hits,
           "data_through": vintage(allf),
           "note": ("Distances use the coordinate in the latest RMP submission (often an office or process "
                    "unit, self-reported); check `facility` for FRS_Lat/FRS_Long and the location method.")}
    out.update(src("facilities/by-state/"))
    return out


def chem_rows(proc):
    out = []
    for c in proc.get("_chemicals", []):
        r = {"chemical": decode("ChemicalID", c.get("ChemicalID")), "chemical_id": c.get("ChemicalID"),
             "quantity_lb": c.get("Quantity"), "cbi": c.get("CBI_Flag")}
        mix = [decode("ChemicalID", m.get("ChemicalID")) for m in c.get("_flam_mix_chemicals", [])]
        if mix:
            r["mixture_components"] = mix
        out.append(r)
    return out


def prevention(proc):
    out = []
    for n in proc.get("_naics", []):
        for key, lvl in (("_prev_prog_3", 3), ("_prev_prog_2", 2)):
            for p in n.get(key, []):
                out.append({
                    "naics": n.get("NAICSCode"), "program": lvl,
                    "pha_date": d10(p.get("PHA_Date")),
                    # The expected date for resolving the PHA's recommendations, so it can be in the future.
                    "pha_changes_complete_by": d10(p.get("PHACompletionDate")),
                    "pha_techniques": [k[4:] for k in p if k.startswith("PHA_") and p[k] == "Yes"],
                    "hazards": yes_flags(p, "MH_"), "process_controls": yes_flags(p, "PC_"),
                    "mitigation": yes_flags(p, "MS_"), "detection": yes_flags(p, "MD_"),
                    "changes_since_pha": yes_flags(p, "CH_"),
                    "compliance_audit": d10(p.get("ComplianceAuditDate")),
                    "incident_investigation": d10(p.get("IncidentInvestigationDate")),
                    "safety_review": d10(p.get("SafetyReviewDate"))})
    return out


def accident_row(acc, sub_id):
    chems = []
    for c in acc.get("_chemicals", []):
        chems.append({"chemical": decode("ChemicalID", c.get("ChemicalID")), "quantity_lb": c.get("QuantityReleased"),
                      "percent_weight": c.get("PercentWeight"),
                      "mixture_components": [decode("ChemicalID", m.get("ChemicalID"))
                                             for m in c.get("_flam_mix_chemicals", [])] or None})
    num = lambda k: acc.get(k) or 0
    return {
        "date": d10(acc.get("AccidentDate")), "time": acc.get("AccidentTime"), "from_submission": sub_id,
        "duration_min": acc.get("AccidentReleaseDuration"), "naics": acc.get("NAICSCode"),
        "chemicals": chems, "release_events": yes_flags(acc, "RE_"), "release_sources": yes_flags(acc, "RS_"),
        "deaths": {"workers": num("DeathsWorkers"), "public_responders": num("DeathsPublicResponders"),
                   "public": num("DeathsPublic"), "offsite": num("OffsiteDeaths")},
        "injuries": {"workers": num("InjuriesWorkers"), "public_responders": num("InjuriesPublicResponders"),
                     "public": num("InjuriesPublic")},
        "offsite": {"hospitalization": num("Hospitalization"), "medical_treatment": num("MedicalTreatment"),
                    "evacuated": num("Evacuated"), "sheltered_in_place": num("ShelteredInPlace"),
                    "property_damage_usd": num("OffsitePropertyDamage")},
        "onsite_property_damage_usd": num("OnsitePropertyDamage"),
        "environmental_damage": yes_flags(acc, "ED_"),
        "initiating_event": decode("InitiatingEvent", acc.get("InitiatingEvent")),
        "contributing_factors": yes_flags(acc, "CF_"), "changes_made": yes_flags(acc, "CI_"),
        "offsite_responders": acc.get("OffsiteRespondersNotify"),
        "weather": {"wind_speed": acc.get("WindSpeed"), "wind_dir": acc.get("WindDirection"),
                    "temp_f": acc.get("Temperature"), "stability": acc.get("StabilityClass")},
    }


def all_accidents(det, refresh=False):
    """Accidents from every submission; same-day reports collapse to the newest submission's version."""
    subs = sorted(det.get("submissions", []), key=lambda s: (s.get("date_val") or "", s["id"]), reverse=True)
    seen, out, per_sub = set(), [], []
    for s in subs:
        sub = submission(s["id"], refresh) or {}
        accs = sub.get("_accidents", [])
        per_sub.append({"submission": s["id"], "validated": s.get("date_val"), "listed": len(accs),
                        "NoAccidents_flag": sub.get("NoAccidents")})
        within = set()
        for acc in accs:
            day = d10(acc.get("AccidentDate"))
            # Two accidents in one submission on the same day are distinct events (DLP rule).
            if day in seen and day not in within:
                continue
            within.add(day)
            out.append(accident_row(acc, s["id"]))
        seen |= within
    out.sort(key=lambda r: r["date"] or "", reverse=True)
    return out, per_sub


def cmd_facility(a):
    det = detail(a.id, a.refresh)
    subs = det.get("submissions", [])
    sid = a.submission or (subs[0]["id"] if subs else None)
    sub = submission(sid, a.refresh) if sid else None
    if not sub:
        die("submission %s not found" % sid, 3)
    lon, flipped = fix_lon(sub.get("FacilityLatDecDegs"), sub.get("FacilityLongDecDegs"), sub.get("FacilityState"))
    procs = [{"process": p.get("AltID"), "program_level": p.get("ProgramLevel"),
              "naics": [n.get("NAICSCode") for n in p.get("_naics", [])],
              "naics_desc": [decode("NAICSCode", n.get("NAICSCode")) for n in p.get("_naics", [])],
              "chemicals": chem_rows(p), "prevention": prevention(p)} for p in sub.get("_processes", [])]
    by_chem = {}
    for p in procs:
        for c in p["chemicals"]:
            b = by_chem.setdefault(c["chemical"], {"chemical": c["chemical"], "processes": 0, "max_in_one_process_lb": 0})
            b["processes"] += 1
            b["max_in_one_process_lb"] = max(b["max_in_one_process_lb"], c["quantity_lb"] or 0)
    er = sub.get("_emerg_resp") or {}
    accs, per_sub = all_accidents(det, a.refresh)
    res = {
        "EPAFacilityID": det["EPAFacilityID"], "name": det["name"], "submission": sid,
        "submission_type": sub.get("SubmissionType"),
        "submission_reason": decode("RMPSubmissionReasonCode", sub.get("RMPSubmissionReasonCode")),
        "received": d10(sub.get("ReceiptDate")), "validated": next((s.get("date_val") for s in subs if s["id"] == sid), None),
        "anniversary_due": d10(sub.get("AnniversaryDate")),
        "deregistered": d10(sub.get("DeRegistrationDate")),
        "dereg_reason": decode("DeregistrationReasonCode", sub.get("DeregistrationReasonCode")),
        "dereg_other": sub.get("DeregistrationReasonOtherText"),
        "address": ", ".join(x for x in (sub.get("FacilityStr1"), sub.get("FacilityStr2"), sub.get("FacilityCity"),
                                          sub.get("FacilityState"), sub.get("FacilityZipCode")) if x),
        "county_fips": sub.get("FacilityCountyFIPS"), "lepc": sub.get("LEPC"),
        "lat": sub.get("FacilityLatDecDegs"), "lon": lon, "lon_sign_fixed": flipped,
        "latlon_method": decode("LatLongMethod", sub.get("LatLongMethod")),
        "latlon_describes": decode("LatLongDescription", sub.get("LatLongDescription")),
        "frs_lat": sub.get("FRS_Lat"), "frs_lon": sub.get("FRS_Long"),
        "parent": sub.get("ParentCompanyName"), "parent_2": sub.get("Company2Name"), "operator": sub.get("OperatorName"),
        "fte": sub.get("FTE"), "osha_psm": sub.get("OSHA_PSM"), "epcra_302": sub.get("EPCRA_302"),
        "title_v": sub.get("CAA_TitleV"), "title_v_permit": sub.get("ClearAirOpPermitID"),
        "last_safety_inspection": d10(sub.get("SafetyInspectionDate")), "inspected_by": sub.get("SafetyInspectionBy"),
        "other_epa_id": sub.get("OtherEPAFacilityID"), "duns": sub.get("FacilityDUNS"),
        "processes": procs, "chemicals_summary": sorted(by_chem.values(), key=lambda c: -c["max_in_one_process_lb"]),
        "emergency_response": {
            "community_plan": er.get("ER_CommunityPlan"), "facility_plan": er.get("ER_FacilityPlan"),
            "response_actions": er.get("ER_ResponseActions"), "public_info_procedures": er.get("ER_PublicInfoProcedures"),
            "emergency_health_care": er.get("ER_EmergencyHealthCare"), "plan_review": d10(er.get("ER_ReviewDate")),
            "training": d10(er.get("ERTrainingDate")),
            "coordinating_agency": er.get("CoordinatingAgencyName"), "coordinating_agency_phone": er.get("CoordinatingAgencyPhone"),
            "other_regulations": yes_flags(er, "FR_"),
            "exercise_plan": [er.get("ExercisePlan"), d10(er.get("ExercisePlanDate"))],
            "notification_drill": [er.get("NotificationDrill"), d10(er.get("NotificationDrillDate"))],
            "tabletop": [er.get("TabletopExercise"), d10(er.get("TabletopExerciseDate"))],
            "lepc_coordination": [er.get("LEPCCoordination"), d10(er.get("LEPCCoordinationDate")), er.get("LEPCCoordinationReason")],
            "local_agency_coordination": [er.get("LocalResponseAgencyCoordination"),
                                          d10(er.get("LocalResponseAgencyCoordinationDate")),
                                          er.get("LocalResponseAgencyCoordinationReason")],
            "responds_itself": er.get("StationarySource")} if er else None,
        "submissions": [{"id": s["id"], "received": s.get("date_rec"), "validated": s.get("date_val"),
                         "deregistered": s.get("date_dereg"), "name": s.get("name"), "operator": s.get("operator"),
                         "accidents_listed": s.get("num_accidents")} for s in subs],
        "accidents": accs, "accidents_per_submission": per_sub,
        "exec_summary_chars": sum(len(x.get("SummaryText") or "") for x in sub.get("_exec_summary", [])),
        "not_in_data": NOT_IN_DATA, "accident_note": ACC_NOTE,
        "viewer": VIEWER + "submission:%s" % sid,
    }
    res.update(src("submissions/%s.json" % sid))
    return res


def cmd_accidents(a):
    det = detail(a.id, a.refresh)
    accs, per_sub = all_accidents(det, a.refresh)
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["EPAFacilityID", "facility", "date", "time", "from_submission", "chemical", "quantity_lb",
                        "deaths_total", "injuries_total", "offsite_evacuated", "offsite_sheltered",
                        "onsite_damage_usd", "offsite_damage_usd", "initiating_event", "contributing_factors"])
            for r in accs:
                for c in r["chemicals"] or [{}]:
                    w.writerow([det["EPAFacilityID"], det["name"], r["date"], r["time"], r["from_submission"],
                                c.get("chemical"), c.get("quantity_lb"), sum(r["deaths"].values()),
                                sum(r["injuries"].values()), r["offsite"]["evacuated"], r["offsite"]["sheltered_in_place"],
                                r["onsite_property_damage_usd"], r["offsite"]["property_damage_usd"],
                                r["initiating_event"], "; ".join(r["contributing_factors"])])
    res = {"EPAFacilityID": det["EPAFacilityID"], "name": det["name"], "accidents": accs,
           "accidents_per_submission": per_sub, "accident_note": ACC_NOTE, "csv": a.csv}
    res.update(src("submissions/"))
    return res


def cmd_summary(a):
    sid = a.id
    if len(str(a.id)) == 12 and str(a.id).startswith("1000"):
        det = detail(a.id, a.refresh)
        sid = det["submissions"][0]["id"]
    sub = submission(sid, a.refresh)
    if not sub:
        die("submission %s not found" % sid, 3)
    parts = sorted(sub.get("_exec_summary", []), key=lambda x: x.get("ESSeqNum") or 0)
    res = {"EPAFacilityID": sub.get("EPAFacilityID"), "name": sub.get("FacilityName"), "submission": sid,
           "text": "".join(p.get("SummaryText") or "" for p in parts),
           "note": ("The executive summary is the facility's own narrative. Any worst-case or alternative "
                    "scenario it describes is the operator's summary, not the OCA data, which is reading-room only.")}
    res.update(src("submissions/%s.json" % sid))
    return res


def frs(path):
    body = _get(FRS + path + "/JSON", timeout=120)
    return json.loads(body) if body else []


def cmd_crosswalk(a):
    det = detail(a.id, a.refresh)
    sid = det["submissions"][0]["id"]
    sub = submission(sid, a.refresh) or {}
    other = (sub.get("OtherEPAFacilityID") or "").strip()
    res = {"EPAFacilityID": det["EPAFacilityID"], "name": det["name"], "other_epa_id": other or None,
           "frs_lat": sub.get("FRS_Lat"), "frs_lon": sub.get("FRS_Long"), "registries": [],
           "note": ("FRS carries no RMP program records, so the bridge is the OtherEPAFacilityID the facility "
                    "entered in its RMP (usually its RCRA handler ID or TRI facility ID). One ID can map to more than one registry "
                    "(e.g. a SEMS site record); pick the registry whose programs and address fit."),
           "retrieved": today()}
    if not other:
        res["hint"] = "no OtherEPAFacilityID in the RMP; resolve by name and address with epa-frs-crosswalk"
        return res
    rows = frs("PGM_SYS_ID/%s" % other)
    for rid in sorted({r["registry_id"] for r in rows}):
        progs = frs("REGISTRY_ID/%s" % rid)
        res["registries"].append({
            "registry_id": rid, "matched_as": sorted({r["pgm_sys_acrnm"] for r in rows if r["registry_id"] == rid}),
            "primary_name": next((r.get("primary_name") for r in progs), None),
            "programs": sorted({(r["pgm_sys_acrnm"], r["pgm_sys_id"]) for r in progs})})
    res["registries"].sort(key=lambda r: -len(r["programs"]))
    if not res["registries"]:
        res["hint"] = "%s not found in FRS; resolve by name and address with epa-frs-crosswalk" % other
    return res


def cmd_oca(a):
    return {"retrieved": today(), "checked_any_data": False, "routes": [
        "Off-site consequence analysis (OCA: worst-case and alternative release scenarios, distance to "
        "endpoint, residential population and public receptors within it) is kept off the internet under "
        "CAA 112(r)(7)(H) and 40 CFR Part 1400. It is NOT in the FOIA'd data this skill reads. `estimate` "
        "computes an independent screening estimate from the public process quantities by EPA's own guidance "
        "method; that estimate is not the facility's OCA and must never be described as it.",
        "Federal Reading Rooms (epa.gov/rmp/federal-reading-rooms-risk-management-plans-rmp): read and take "
        "notes on OCA, no copying, for up to 10 facilities a calendar month anywhere (government photo ID, "
        "signed certification), plus every facility located in or potentially affecting the LEPC jurisdiction "
        "where you live or work (bring proof of address). 'By appointment' rooms need several days' notice and "
        "the facility list in advance; call walk-in rooms ahead too. Reading rooms also give the current non-OCA "
        "RMP on request, which may postdate this skill's FOIA copy.",
        "Vulnerable Zone Indicator System (epa.gov/rmp/forms/vulnerable-zone-indicator-system): enter a street "
        "address or lat/lon and EPA answers by e-mail whether it may lie within the vulnerable zone of one or "
        "more RMP facilities; also through the RMP Reporting Center, 703-227-7650, RMPRC@epacdx.net. No PO "
        "boxes. Use it to show a home is inside a zone, and to qualify for the local reading-room allowance.",
        "State and local government officials receive OCA for official use (40 CFR 1400.9), so parish emergency "
        "managers may hold it. Ask the parish LEPC or emergency "
        "management office (the `lepc` field in `facility`).",
        "FOIA through EPA's PAL for non-OCA RMP records. EPA's online RMP Public Data Tool is offline pending "
        "the Common Sense Approach proposal (91 FR 8970, Feb. 24, 2026, docket EPA-HQ-OLEM-2025-0313).",
        "The 2024 rule's 40 CFR 68.210(d)-(h) duty to give residents within 6 miles hazard information on "
        "request has a compliance date of May 10, 2028, and the 2026 proposal may change it, so it cannot be "
        "invoked yet. Check ecfr.gov before citing it.",
    ]}


# ---------------------------------------------------------------- screening estimate (EPA 2009 OCA guidance)

_oca = None


def oca_data():
    global _oca
    if _oca is None:
        with open(os.path.join(HERE, "data", "oca.json")) as fh:
            _oca = json.load(fh)
    return _oca


def closest(values, x, tie_high):
    """Index of the value closest to x; on an exact tie take the higher (tie_high) or lower value."""
    best = None
    for i, v in enumerate(values):
        d = abs(v - x)
        if best is None or d < best[0] - 1e-12:
            best = (d, i)
        elif abs(d - best[0]) <= 1e-12 and (v > values[best[1]]) == tie_high:
            best = (d, i)
    return best[1]


def lookup_ratio(table, ratio):
    """Reference Tables 1-4: the range of release rate / endpoint that holds `ratio`. On a shared
    boundary the larger distance is taken."""
    hit = None
    for lo, hi, d in table["rows"]:
        if lo <= ratio and (hi is None or ratio <= hi):
            hit = d if hit is None else max(hit, d)
    return hit if hit is not None else table["rows"][-1][2]


def lookup_dense(table, rate, endpoint):
    """Reference Tables 5-8, by the guidance's rule: nearest endpoint across the top (halfway: the smaller
    endpoint), nearest release rate down the side (halfway: the larger rate)."""
    j = closest(table["endpoints"], endpoint, tie_high=False)
    i = closest([r[0] for r in table["rows"]], rate, tie_high=True)
    return table["rows"][i][1 + j]


def lookup_chem(table, rate, urban):
    """Reference Tables 9-12: nearest release rate (halfway: the larger); rural or urban column."""
    i = closest([r[0] for r in table["rows"]], rate, tie_high=True)
    return table["rows"][i][2 if urban else 1]


def toxic_estimate(cid, qty_lb):
    """Worst-case toxic-gas distance (miles), rural and urban, for a gas released over 10 minutes
    (40 CFR 68.25(c)(1): rate = quantity / 10)."""
    d = oca_data()
    g = d["toxic_gases"][str(cid)]
    t = d["tables"]
    rate = qty_lb / 10.0
    runs = []
    if g["table"] == "chemical":
        for n in g["chemical_tables"]:
            tb = t[str(n)]
            runs.append({"table": n, "rural": lookup_chem(tb, rate, False), "urban": lookup_chem(tb, rate, True)})
    if g["table"] in ("buoyant", "dense", "both"):
        runs += generic_runs(rate, g["endpoint_mg_l"], g["table"], 10)
    rural = max(r["rural"] for r in runs)
    urban = max(r["urban"] for r in runs)
    return {"chemical": g["name"], "endpoint_mg_l": g["endpoint_mg_l"], "release_rate_lb_min": round(rate, 1),
            "rural_mi": rural, "urban_mi": urban, "capped": rural >= 25 or urban >= 25, "tables": runs}


# Generic reference tables by plume type and release duration: (rural, urban).
GENERIC = {("buoyant", 10): ("1", "3"), ("buoyant", 60): ("2", "4"),
           ("dense", 10): ("5", "7"), ("dense", 60): ("6", "8")}


def generic_runs(rate, endpoint, kind, minutes):
    """Reference Tables 1-8 for one release; kind "both" runs the buoyant and the dense tables."""
    t = oca_data()["tables"]
    runs = []
    for k in (("buoyant", "dense") if kind == "both" else (kind,)):
        ru, ur = GENERIC[(k, minutes)]
        if k == "buoyant":
            ratio = rate / endpoint
            runs.append({"table": ru + "/" + ur, "rural": lookup_ratio(t[ru], ratio), "urban": lookup_ratio(t[ur], ratio)})
        else:
            runs.append({"table": ru + "/" + ur, "rural": lookup_dense(t[ru], rate, endpoint),
                         "urban": lookup_dense(t[ur], rate, endpoint)})
    return runs


def liquid_case(qty_lb, lf, df, endpoint, kind):
    """One pool-evaporation case: Equation 3-3/3-4 rate, Equation 3-5 duration, then the 10- or 60-minute
    tables (Chapter 4: 10-minute if the pool is gone in 10 minutes or less)."""
    rate = qty_lb * 1.4 * lf * df
    minutes = qty_lb / rate
    runs = generic_runs(rate, endpoint, kind, 10 if minutes <= 10 else 60)
    rural = max(r["rural"] for r in runs)
    urban = max(r["urban"] for r in runs)
    return {"release_rate_lb_min": round(rate, 1), "duration_min": round(minutes, 1), "rural_mi": rural,
            "urban_mi": urban, "tables": runs}


def liquid_estimate(cid, qty_lb):
    """Worst-case toxic-liquid distance: the whole quantity spills into an undiked pool 1 cm deep
    (40 CFR 68.25(d); guidance Section 3.2.2). The RMP doesn't record storage temperature, so both of the
    guidance's cases are given: ambient (25 C, LFA) and elevated or near boiling (LFB). The ambient case is
    the headline figure; the elevated case is the upper end if the liquid is kept hot."""
    v = oca_data()["toxic_liquids"][str(cid)]
    amb = liquid_case(qty_lb, v["lfa"], v["df"], v["endpoint_mg_l"], v["table"])
    hot = liquid_case(qty_lb, v["lfb"], v["df"], v["endpoint_mg_l"], v["table_elevated"])
    return {"chemical": v["name"], "endpoint_mg_l": v["endpoint_mg_l"], "liquid": True,
            "release_rate_lb_min": amb["release_rate_lb_min"], "duration_min": amb["duration_min"],
            "rural_mi": amb["rural_mi"], "urban_mi": amb["urban_mi"], "tables": amb["tables"],
            "elevated": hot, "capped": max(amb["rural_mi"], amb["urban_mi"], hot["rural_mi"], hot["urban_mi"]) >= 25}


def flammable_miles(w_lb, hc):
    """Appendix C, Equation C-2: distance (miles) to 1 psi overpressure for a vapor cloud explosion of the
    whole quantity, 10% yield, TNT heat of explosion 4,680 kJ/kg."""
    return 0.0081 * (0.1 * w_lb * hc / 4680.0) ** (1.0 / 3.0)


def flammable_estimate(cid, qty_lb, components=()):
    """Vapor cloud explosion distance for a listed flammable, or a range for a Flammable Mixture whose
    component fractions the RMP does not give."""
    fl = oca_data()["flammables"]
    if str(cid) in fl:
        f = fl[str(cid)]
        return {"chemical": f["name"], "hc_kj_kg": f["hc_kj_kg"], "miles": round(flammable_miles(qty_lb, f["hc_kj_kg"]), 2)}
    hcs = [(fl[str(c)]["name"], fl[str(c)]["hc_kj_kg"]) for c in components if str(c) in fl]
    if not hcs:
        return None
    lo, hi = min(h for _, h in hcs), max(h for _, h in hcs)
    return {"chemical": "Flammable Mixture (%s)" % ", ".join(n.split("[")[0].strip() for n, _ in hcs),
            "hc_kj_kg": [lo, hi], "miles": [round(flammable_miles(qty_lb, lo), 2), round(flammable_miles(qty_lb, hi), 2)],
            "unlisted_components": len(components) - len(hcs)}


def estimate_items(items):
    """Screen each item: dict(process, program_level, chemical_id, quantity_lb, components, cbi)."""
    d = oca_data()
    toxic, flam, skipped = [], [], []
    for it in items:
        cid, qty = it["chemical_id"], it.get("quantity_lb") or 0
        name = decode("ChemicalID", cid)
        base = {"process": it.get("process"), "program_level": it.get("program_level"), "quantity_lb": qty}
        if not qty or it.get("cbi") in (True, 1, "1", "Yes", "Y"):
            # a missing quantity would otherwise fall to the tables' smallest row and print a false distance
            skipped.append(dict(base, chemical=name, why="quantity not reported or claimed CBI"))
        elif str(cid) in d["toxic_gases"]:
            toxic.append(dict(base, **toxic_estimate(cid, qty)))
        elif str(cid) in d["toxic_liquids"]:
            toxic.append(dict(base, **liquid_estimate(cid, qty)))
        elif str(cid) in d["flammables"] or str(cid) == "155":
            e = flammable_estimate(cid, qty, it.get("components") or [])
            if e:
                flam.append(dict(base, **e))
            else:
                skipped.append(dict(base, chemical=name, why="mixture with no listed component, or CBI"))
        else:
            # Water solutions and oleum (Exhibit B-3) need the solution's concentration, which the RMP
            # doesn't carry; nitrogen tetroxide is not in the 1999 guidance's exhibits.
            why = ("CBI chemical identity" if name and name.startswith("CBI")
                   else "water solution or oleum: concentration not reported, not estimated here; use RMP*Comp"
                   if re.search(r"conc |solution|Oleum", name or "")
                   else "no OCA guidance data for this substance; use RMP*Comp")
            skipped.append(dict(base, chemical=name, why=why))
    far = lambda r: r["miles"][1] if isinstance(r["miles"], list) else r["miles"]
    toxic.sort(key=lambda r: (-r["rural_mi"], -r["urban_mi"]))
    flam.sort(key=lambda r: -far(r))
    return {"toxic": toxic, "flammable": flam, "not_estimated": skipped,
            "worst_toxic": toxic[0] if toxic else None, "worst_flammable": flam[0] if flam else None,
            "largest_rural_mi": max([toxic[0]["rural_mi"] if toxic else 0] + [far(r) for r in flam] + [0])}


def resolve_chemical(text):
    """RMP ChemicalID from an id or a name; exact name (before any bracket) first, then a unique substring."""
    names = lookups().get("ChemicalID", {})
    if text.isdigit() and text in names:
        return text
    t = text.strip().lower()
    base = lambda n: re.sub(r"\s+", " ", n.split("[")[0]).strip().lower()
    exact = [k for k, n in names.items() if base(n) == t]
    if len(exact) == 1:
        return exact[0]
    part = [k for k, n in names.items() if t in n.lower()]
    if len(part) == 1:
        return part[0]
    die("chemical %r matches %s; give the ChemicalID or a fuller name: %s" % (
        text, "nothing" if not part else "%d substances" % len(part),
        "; ".join("%s %s" % (k, names[k]) for k in part[:12])), 2)


def cmd_estimate(a):
    d = oca_data()
    if a.chemical:
        # Manual mode: a proposed facility (quantities from its application), or an existing one's
        # largest single vessel, which is what 40 CFR 68.25(b) actually models.
        if a.id:
            die("give either an EPAFacilityID or --chemical/--quantity-lb, not both")
        if len(a.chemical) != len(a.quantity_lb or []):
            die("give one --quantity-lb for each --chemical")
        items = [{"process": "as entered", "chemical_id": resolve_chemical(c), "quantity_lb": q}
                 for c, q in zip(a.chemical, a.quantity_lb)]
        res = {"EPAFacilityID": None, "name": a.label or "quantities entered by the user", "submission": None,
               "validated": None, "deregistered": None, "point": [a.lat, a.lon], "lon_sign_fixed": False,
               "point_describes": "entered" if a.lat is not None else None, "state": a.state,
               "quantity_basis": "entered by the user; cite where each quantity came from"}
        lat, lon = a.lat, a.lon
    else:
        if not a.id:
            die("give an EPAFacilityID, or --chemical NAME --quantity-lb N")
        det = detail(a.id, a.refresh)
        subs = det.get("submissions", [])
        sid = a.submission or (subs[0]["id"] if subs else None)
        sub = submission(sid, a.refresh) if sid else None
        if not sub:
            die("submission %s not found" % sid, 3)
        items = [{"process": p.get("AltID"), "program_level": p.get("ProgramLevel"), "chemical_id": c.get("ChemicalID"),
                  "quantity_lb": c.get("Quantity"), "cbi": c.get("CBI_Flag"),
                  "components": [m.get("ChemicalID") for m in c.get("_flam_mix_chemicals", [])]}
                 for p in sub.get("_processes", []) for c in p.get("_chemicals", [])]
        lat = sub.get("FacilityLatDecDegs")
        lon, flipped = fix_lon(lat, sub.get("FacilityLongDecDegs"), sub.get("FacilityState"))
        res = {"EPAFacilityID": det["EPAFacilityID"], "name": det["name"], "submission": sid,
               "validated": next((s.get("date_val") for s in subs if s["id"] == sid), None),
               "deregistered": d10(sub.get("DeRegistrationDate")),
               "dereg_reason": decode("DeregistrationReasonCode", sub.get("DeregistrationReasonCode")),
               "point": [lat, lon], "lon_sign_fixed": flipped,
               "point_describes": decode("LatLongDescription", sub.get("LatLongDescription")),
               "state": sub.get("FacilityState"),
               "quantity_basis": "largest quantity in one process, from the RMP",
               "viewer": VIEWER + "submission:%s" % sid}
        res.update(src("submissions/%s.json" % sid))
    res.update(estimate_items(items))
    res.update({"frame": ESTIMATE_FRAME, "method_source": d["source"], "rmp_comp": "https://cdxapps.epa.gov/olem-rmp-comp/",
                "retrieved": today()})
    if a.receptors:
        miles = getattr(a, "radius_mi", None) or res["largest_rural_mi"]
        if lat is None or lon is None:
            res["receptors_note"] = "no point: give --lat and --lon to list receptors"
        elif miles:
            res["receptors"] = receptors_near(lat, lon, miles / MI_PER_KM, [res["state"] or "LA"], a.refresh,
                                              getattr(a, "extra", None))
            res["receptors"]["radius_basis"] = (
                "radius given with --radius-mi, %.1f mi" % miles if getattr(a, "radius_mi", None)
                else "largest screening distance, %.1f mi (rural toxic or flammable)" % miles)
    return res


# ---------------------------------------------------------------- sensitive receptors (NCES, CMS)

def cached_fetch(key, fn, ttl, refresh):
    path = os.path.join(CACHE, "receptors", key)
    if not refresh and os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path) as fh:
            return json.load(fh)
    data = fn()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w") as fh:
        json.dump(data, fh)
    os.replace(path + ".part", path)
    return data


def _get_plain(url, data=None, headers=None, timeout=120):
    """GET/POST with urllib's default User-Agent: CMS answers 403 to a descriptive one (checked 2026-12-08)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers or {}), timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError) as e:
        raise SourceDown("%s: %s" % (url.split("?")[0], e))


def nces_near(layer, lat, lon, km):
    out, offset, seen = [], 0, set()
    for _ in range(50):  # 50 pages of 1,000 is far beyond any state's schools within 25 miles
        q = urllib.parse.urlencode({"geometry": "%f,%f" % (lon, lat), "geometryType": "esriGeometryPoint",
                                    "inSR": 4326, "distance": km, "units": "esriSRUnit_Kilometer",
                                    "spatialRel": "esriSpatialRelIntersects",
                                    "outFields": "OBJECTID,NAME,STREET,CITY,STATE,LAT,LON,SCHOOLYEAR", "returnGeometry": "false",
                                    "resultOffset": offset, "resultRecordCount": 1000, "f": "json"})
        d = json.loads(_get_plain(NCES % layer + "?" + q))
        if "error" in d:
            raise SourceDown("NCES %s: %s" % (layer, d["error"].get("message")))
        new = [f["attributes"] for f in d.get("features", []) if f["attributes"].get("OBJECTID") not in seen]
        seen.update(a.get("OBJECTID") for a in new)
        out += new
        # stop when the layer says it is done, or if it ignores resultOffset and repeats a page
        if not d.get("exceededTransferLimit") or not new:
            return out
        offset += len(d.get("features", []))
    return out


def cms_state(dataset, state):
    out, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"conditions[0][property]": "state", "conditions[0][value]": state,
                                    "limit": 500, "offset": offset})
        d = json.loads(_get_plain(CMS % dataset + "?" + q))
        rows = d.get("results", [])
        out += rows
        if len(rows) < 500:
            return out
        offset += 500


def geocode_batch(rows):
    """{id: [lat, lon]} from the Census batch geocoder; rows are (id, street, city, state, zip)."""
    body = "\n".join(",".join('"%s"' % str(x).replace('"', "") for x in r) for r in rows).encode()
    boundary = "bayou%d" % int(time.time())
    parts = (("--%s\r\nContent-Disposition: form-data; name=\"benchmark\"\r\n\r\nPublic_AR_Current\r\n" % boundary).encode()
             + ("--%s\r\nContent-Disposition: form-data; name=\"addressFile\"; filename=\"a.csv\"\r\n"
                "Content-Type: text/csv\r\n\r\n" % boundary).encode() + body + ("\r\n--%s--\r\n" % boundary).encode())
    text = _get_plain(GEOCODER_BATCH, data=parts, headers={"Content-Type": "multipart/form-data; boundary=" + boundary},
                      timeout=300).decode("utf-8", "replace")
    out = {}
    for rec in csv.reader(text.splitlines()):
        if len(rec) >= 6 and rec[2] == "Match":
            x, y = rec[5].split(",")
            out[rec[0]] = [float(y), float(x)]
    return out


def hospital_geocodes(st, hosp, refresh=False):
    """Hospital listings carry no coordinates. Geocodes are kept, and only hospitals not yet tried are
    sent to the geocoder, so a hospital added to the CMS list is placed on the next run."""
    path = os.path.join(CACHE, "receptors", "hospital_geocodes_%s.json" % st)
    known = {}
    if os.path.exists(path) and not refresh:
        with open(path) as fh:
            known = json.load(fh)
    todo = [(h["facility_id"], h.get("address"), h.get("citytown"), h.get("state"), h.get("zip_code"))
            for h in hosp if h["facility_id"] not in known]
    if todo:
        got = geocode_batch(todo)
        for t in todo:
            known[t[0]] = got.get(t[0])  # None records "tried, no match"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w") as fh:
            json.dump(known, fh)
        os.replace(path + ".part", path)
    return known


def read_extra(path):
    """A receptor list the user obtained elsewhere (a licensing list, a parish list): CSV with columns name,
    lat, lon and optionally kind, address, source. Rows without numeric coordinates are returned apart."""
    good, bad = [], []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            try:
                la, lo = float(row["lat"]), float(row["lon"])
            except (KeyError, ValueError):
                bad.append({"kind": row.get("kind") or "listed", "name": row.get("name"), "why": "no coordinates in --extra file",
                            "parish": row.get("parish", ""), "address": row.get("address")})
                continue
            good.append({"kind": row.get("kind") or "listed", "name": row.get("name"), "address": row.get("address", ""),
                         "lat": la, "lon": lo, "source": row.get("source") or os.path.basename(path)})
    return good, bad


def receptors_near(lat, lon, km, states, refresh=False, extra=None):
    rows, vintages, failed = [], {}, []
    if extra:
        good, bad = read_extra(extra)
        failed += bad
        for x in good:
            d = haversine_km(lat, lon, x["lat"], x["lon"])
            if d <= km:
                rows.append(dict(x, km=round(d, 2)))
    week = 7 * 24 * 3600
    for layer, kind in NCES_LAYERS:
        key = "nces_%s_%.4f_%.4f_%.2f.json" % (layer, lat, lon, km)
        for at in cached_fetch(key, lambda: nces_near(layer, lat, lon, km), week, refresh):
            d = haversine_km(lat, lon, at["LAT"], at["LON"])
            if d <= km:
                rows.append({"kind": kind, "name": at["NAME"], "address": "%s, %s" % (at.get("STREET"), at.get("CITY")),
                             "lat": at["LAT"], "lon": at["LON"], "km": round(d, 2), "source": "NCES %s" % at.get("SCHOOLYEAR")})
                vintages["NCES " + kind] = at.get("SCHOOLYEAR")
    for st in states:
        for at in cached_fetch("cms_nursing_%s.json" % st, lambda: cms_state(CMS_NURSING, st), week, refresh):
            try:
                la, lo = float(at["latitude"]), float(at["longitude"])
            except (KeyError, TypeError, ValueError):
                failed.append({"kind": "nursing home", "name": at.get("provider_name"), "why": "no coordinates in CMS",
                               "parish": (at.get("countyparish") or "").title()})
                continue
            d = haversine_km(lat, lon, la, lo)
            if d <= km:
                rows.append({"kind": "nursing home", "name": at.get("provider_name"),
                             "address": "%s, %s" % ((at.get("provider_address") or "").title(), (at.get("citytown") or "").title()),
                             "beds": at.get("number_of_certified_beds"), "lat": la, "lon": lo, "km": round(d, 2),
                             "source": "CMS Care Compare %s" % at.get("processing_date")})
                vintages["CMS nursing homes"] = at.get("processing_date")
        hosp = cached_fetch("cms_hospital_%s.json" % st, lambda: cms_state(CMS_HOSPITAL, st), week, refresh)
        geo = hospital_geocodes(st, hosp, refresh)
        for h in hosp:
            pt = geo.get(h["facility_id"])
            if not pt:
                failed.append({"kind": "hospital", "name": h.get("facility_name"), "why": "address did not geocode",
                               "parish": (h.get("countyparish") or "").title(), "address": h.get("address")})
                continue
            d = haversine_km(lat, lon, pt[0], pt[1])
            if d <= km:
                rows.append({"kind": "hospital", "name": h.get("facility_name"),
                             "address": "%s, %s" % ((h.get("address") or "").title(), (h.get("citytown") or "").title()),
                             "lat": pt[0], "lon": pt[1], "km": round(d, 2), "source": "CMS Hospital General Information (Census geocode)"})
    rows.sort(key=lambda r: r["km"])
    for r in rows:
        r["mi"] = round(r["km"] * MI_PER_KM, 2)
    return {"point": [lat, lon], "radius_km": round(km, 2), "radius_mi": round(km * MI_PER_KM, 2), "results": rows,
            "counts": {k: sum(1 for r in rows if r["kind"] == k) for k in
                       ["public school", "private school", "college", "nursing home", "hospital"] +
                       sorted({r["kind"] for r in rows} - {"public school", "private school", "college", "nursing home", "hospital"})},
            "unplaced": failed, "vintages": vintages, "not_covered": NOT_COVERED, "retrieved": today(),
            "note": "Distances are point to point from the given point (often an RMP gate or office) to each "
                    "listing's point. For fenceline distances use parish-assessor-gis and geo-distance."}


def cmd_receptors(a):
    if a.facility:
        det = detail(a.facility, a.refresh)
        subs = det.get("submissions", [])
        sub = submission(subs[0]["id"], a.refresh) if subs else None
        if not sub:
            die("facility %s not found" % a.facility, 3)
        lat = sub.get("FacilityLatDecDegs")
        lon, _ = fix_lon(lat, sub.get("FacilityLongDecDegs"), sub.get("FacilityState"))
        states = [sub.get("FacilityState") or "LA"]
    elif a.lat is not None and a.lon is not None:
        lat, lon, states = a.lat, a.lon, [s.strip().upper() for s in a.state.split(",")]
    else:
        die("give <lat> <lon> or --facility <EPAFacilityID>")
    return receptors_near(lat, lon, a.radius_km, states, a.refresh, a.extra)


# ---------------------------------------------------------------- output

def fmt_n(x):
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return "{:,}".format(x) if isinstance(x, (int, float)) else str(x)


def show(cmd, r, limit=0):
    p = print
    if cmd == "health":
        for c in r["checks"]:
            p("%-4s %s  %s" % ("ok" if c.get("ok") else "FAIL", c["what"],
                               ", ".join("%s=%s" % (k, v) for k, v in c.items() if k not in ("what", "ok"))))
        p("retrieved %s" % r["retrieved"])
        return
    if cmd in ("search", "near"):
        p("%d facilities%s (data through %s)" % (len(r["results"]),
                                                 " within %s km of %s" % (r["radius_km"], r["point"]) if cmd == "near" else
                                                 " matching %r in %s" % (r["query"], ",".join(r["states"])), r["data_through"]))
        for f in r["results"]:
            p("  %s  %s%s" % (f["EPAFacilityID"], f["name"],
                              "  [%.2f km]" % f["distance_km"] if "distance_km" in f else ""))
            p("      %s, %s (%s); latest sub %s validated %s%s" % (
                f["address"], f["city"], f["county"], f["latest_submission"], f["validated"],
                "; DEREGISTERED %s" % f["deregistered"] if f["deregistered"] else ""))
            if f["names_prev"]:
                p("      previously: %s" % "; ".join(f["names_prev"]))
            if f["latest_accident"]:
                p("      latest submission lists %s accident(s), latest %s" % (f["accidents_latest_sub"], f["latest_accident"]))
            if f["lon_sign_fixed"]:
                p("      (longitude sign restored from the RMP's positive value)")
        if r.get("hint"):
            p(r["hint"])
        if r.get("note"):
            p("note: " + r["note"])
        p("Source: %s; %s; retrieved %s" % (r["source"], r["attribution"], r["retrieved"]))
        return
    if cmd == "facility":
        p("%s  (EPAFacilityID %s)" % (r["name"], r["EPAFacilityID"]))
        p("  %s; LEPC: %s" % (r["address"], r["lepc"]))
        p("  parent %s | operator %s | FTE %s" % (r["parent"], r["operator"], r["fte"]))
        p("  submission %s (%s, %s) received %s, validated %s; 5-year update due %s" % (
            r["submission"], r["submission_type"], r["submission_reason"], r["received"], r["validated"], r["anniversary_due"]))
        if r["deregistered"]:
            p("  DEREGISTERED %s: %s %s" % (r["deregistered"], r["dereg_reason"], r["dereg_other"] or ""))
        p("  OSHA PSM %s | EPCRA 302 %s | Title V %s (%s) | last safety inspection %s by %s" % (
            r["osha_psm"], r["epcra_302"], r["title_v"], r["title_v_permit"], r["last_safety_inspection"], r["inspected_by"]))
        p("  location %s, %s (%s; %s)%s | FRS %s, %s | other EPA ID %s" % (
            r["lat"], r["lon"], r["latlon_method"], r["latlon_describes"],
            " [lon sign restored]" if r["lon_sign_fixed"] else "", r["frs_lat"], r["frs_lon"], r["other_epa_id"]))
        p("\nRegulated substances (largest quantity held in any one process; RMP quantities are per process, "
          "so they are not summed):")
        for c in r["chemicals_summary"]:
            p("  %15s lb  %s  (%d process%s)" % (fmt_n(c["max_in_one_process_lb"]), c["chemical"], c["processes"],
                                                 "" if c["processes"] == 1 else "es"))
        p("\nProcesses:")
        for pr in r["processes"]:
            p("  [P%s] %s  NAICS %s" % (pr["program_level"], pr["process"], ", ".join(map(str, pr["naics"]))))
            for c in pr["chemicals"]:
                p("        %13s lb  %s%s" % (fmt_n(c["quantity_lb"]), c["chemical"],
                                            " (mixture: %s)" % ", ".join(c["mixture_components"]) if c.get("mixture_components") else ""))
            for pv in pr["prevention"]:
                p("        program %s: PHA %s (%s), its changes due %s; audit %s; hazards: %s" % (
                    pv["program"], pv["pha_date"], ", ".join(pv["pha_techniques"]) or "-", pv["pha_changes_complete_by"],
                    pv["compliance_audit"], ", ".join(pv["hazards"]) or "-"))
        er = r["emergency_response"]
        if er:
            p("\nEmergency response: coordinating agency %s (%s); facility responds itself: %s" % (
                er["coordinating_agency"], er["coordinating_agency_phone"], er["responds_itself"]))
            p("  community plan %s | facility plan %s | plan review %s | training %s" % (
                er["community_plan"], er["facility_plan"], er["plan_review"], er["training"]))
            p("  exercise plan %s | notification drill %s | tabletop %s | LEPC coordination %s" % (
                er["exercise_plan"], er["notification_drill"], er["tabletop"], er["lepc_coordination"]))
        p("\nSubmission history:")
        for s in r["submissions"]:
            p("  %s received %s validated %s%s  %s / %s%s" % (
                s["id"], s["received"], s["validated"], " dereg %s" % s["deregistered"] if s["deregistered"] else "",
                s["name"], s["operator"], "  [%s accident(s)]" % s["accidents_listed"] if s["accidents_listed"] else ""))
        show_accidents(r)
        p("\nExecutive summary: %s characters (`summary %s`)" % (r["exec_summary_chars"], r["EPAFacilityID"]))
        p(r["not_in_data"])
        p("Viewer: %s" % r["viewer"])
        p("Source: %s; %s; retrieved %s" % (r["source"], r["attribution"], r["retrieved"]))
        return
    if cmd == "accidents":
        p("%s  (EPAFacilityID %s)" % (r["name"], r["EPAFacilityID"]))
        show_accidents(r, full=True)
        if r.get("csv"):
            p("wrote %s" % r["csv"])
        p("Source: %s; %s; retrieved %s" % (r["source"], r["attribution"], r["retrieved"]))
        return
    if cmd == "summary":
        p("%s  submission %s\n" % (r["name"], r["submission"]))
        p(r["text"])
        p("\nnote: " + r["note"])
        p("Source: %s; %s; retrieved %s" % (r["source"], r["attribution"], r["retrieved"]))
        return
    if cmd == "crosswalk":
        p("%s  (EPAFacilityID %s); OtherEPAFacilityID %s; FRS point %s, %s" % (
            r["name"], r["EPAFacilityID"], r["other_epa_id"], r["frs_lat"], r["frs_lon"]))
        for g in r["registries"]:
            p("  registry %s  %s  (matched as %s)" % (g["registry_id"], g["primary_name"], ", ".join(g["matched_as"])))
            for acr, pid in g["programs"]:
                p("      %-10s %s" % (acr, pid))
        if r.get("hint"):
            p(r["hint"])
        p("note: " + r["note"])
        p("Source: %s (Envirofacts); retrieved %s" % (FRS, r["retrieved"]))
        return
    if cmd == "oca":
        for x in r["routes"]:
            p("- " + x)
        return
    if cmd == "estimate":
        if r["EPAFacilityID"]:
            p("%s  (EPAFacilityID %s), submission %s validated %s" % (r["name"], r["EPAFacilityID"], r["submission"], r["validated"]))
        else:
            p("%s  (quantities entered by the user; cite their source)" % r["name"])
        if r.get("deregistered"):
            p("WARNING: this facility deregistered from RMP on %s (%s). The estimate uses its last submission and may "
              "describe chemicals no longer held." % (r["deregistered"], r.get("dereg_reason")))
        p("SCREENING ESTIMATE, not the facility's worst-case scenario. " + r["frame"])
        cap = lambda m: ("25 (table limit; report as 25)" if m >= 25 else "%s" % m)
        tabs = lambda t: ", ".join(str(x["table"]) for x in t["tables"])
        gases = [t for t in r["toxic"] if not t.get("liquid")]
        liquids = [t for t in r["toxic"] if t.get("liquid")]
        if gases:
            p("\nToxic gases (the quantity released as gas over 10 minutes):")
            for t in gases:
                p("  %-36s %12s lb  process %-28s rate %s lb/min, endpoint %s mg/L -> rural %s mi, urban %s mi  [Ref. Table %s]" % (
                    t["chemical"][:36], fmt_n(t["quantity_lb"]), (t["process"] or "")[:28], fmt_n(t["release_rate_lb_min"]),
                    t["endpoint_mg_l"], cap(t["rural_mi"]), cap(t["urban_mi"]), tabs(t)))
        if liquids:
            p("\nToxic liquids (the quantity spilled into an undiked pool 1 cm deep; storage temperature is not "
              "in the RMP, so the ambient case is given first and the hot case second):")
            for t in liquids:
                h = t["elevated"]
                p("  %-36s %12s lb  process %-28s endpoint %s mg/L" % (
                    t["chemical"][:36], fmt_n(t["quantity_lb"]), (t["process"] or "")[:28], t["endpoint_mg_l"]))
                p("      at 25 C:          rate %s lb/min for %s min -> rural %s mi, urban %s mi  [Ref. Table %s]" % (
                    fmt_n(t["release_rate_lb_min"]), t["duration_min"], cap(t["rural_mi"]), cap(t["urban_mi"]), tabs(t)))
                p("      if kept hot:      rate %s lb/min for %s min -> rural %s mi, urban %s mi  [Ref. Table %s]" % (
                    fmt_n(h["release_rate_lb_min"]), h["duration_min"], cap(h["rural_mi"]), cap(h["urban_mi"]), tabs(h)))
        if r["flammable"]:
            p("\nFlammables (vapor cloud explosion, 1 psi overpressure, Equation C-2):")
            for f in r["flammable"]:
                m = f["miles"]
                ms = "%s-%s mi (component fractions not reported)" % (m[0], m[1]) if isinstance(m, list) else "%s mi" % m
                p("  %-50s %12s lb  process %-28s -> %s" % (f["chemical"][:50], fmt_n(f["quantity_lb"]), (f["process"] or "")[:28], ms))
        if r["not_estimated"]:
            p("\nNot estimated:")
            for x in r["not_estimated"]:
                p("  %-50s %12s lb  %s" % ((x["chemical"] or "")[:50], fmt_n(x["quantity_lb"]), x["why"]))
            p("  RMP*Comp (EPA/NOAA, free, same method): " + r["rmp_comp"])
        wt, wf = r["worst_toxic"], r["worst_flammable"]
        if wt:
            hot = ("  (at 25 C; rural %s mi / urban %s mi if kept hot)" % (cap(wt["elevated"]["rural_mi"]), cap(wt["elevated"]["urban_mi"]))
                   if wt.get("liquid") else "")
            p("\nLargest toxic screening distance: %s, rural %s mi / urban %s mi%s" % (wt["chemical"], cap(wt["rural_mi"]), cap(wt["urban_mi"]), hot))
        if wf:
            p("Largest flammable screening distance: %s, %s mi" % (wf["chemical"], wf["miles"]))
        p("Point: %s (%s)" % (r["point"], r["point_describes"]))
        if r.get("receptors"):
            p("\nReceptors within the %s:" % r["receptors"]["radius_basis"])
            show("receptors", r["receptors"], limit)
        elif r.get("receptors_note"):
            p(r["receptors_note"])
        p("Method: %s; endpoints %s." % (r["method_source"]["guidance"], r["method_source"]["endpoints"]))
        if r.get("viewer"):
            p("Quantities: %s. %s; retrieved %s" % (r["viewer"], ATTRIB, r["retrieved"]))
        else:
            p("Quantities: %s; computed %s" % (r["quantity_basis"], r["retrieved"]))
        return
    if cmd == "receptors":
        p("%d receptor(s) within %s km (%s mi) of %s: %s" % (len(r["results"]), r["radius_km"], r["radius_mi"], r["point"],
                                                             ", ".join("%s %d" % (k, v) for k, v in r["counts"].items())))
        rows = r["results"][:limit] if limit else r["results"]
        for x in rows:
            p("  %6.2f mi  %-15s %s, %s  [%s]" % (x["mi"], x["kind"], x["name"], x["address"], x["source"]))
        if len(rows) < len(r["results"]):
            p("  ... %d more; raise --limit or use --json for all" % (len(r["results"]) - len(rows)))
        if r["unplaced"]:
            by = {}
            for u in r["unplaced"]:
                by.setdefault(u.get("parish") or "?", []).append(u["name"])
            p("  not placed (%d statewide; no point, so distance unknown; check any in this parish by hand; names in --json):" % len(r["unplaced"]))
            p("      " + "; ".join("%s %d" % (k, len(v)) for k, v in sorted(by.items())))
        p("  " + r["not_covered"])
        p("  " + r["note"])
        p("  Vintage: %s; retrieved %s" % (", ".join("%s %s" % kv for kv in r["vintages"].items()), r["retrieved"]))


def show_accidents(r, full=False):
    p = print
    accs = r["accidents"]
    p("\nAccident history, all submissions: %d event(s)" % len(accs))
    for x in accs:
        chem = "; ".join("%s %s lb" % (c["chemical"], fmt_n(c["quantity_lb"])) for c in x["chemicals"]) or "(no chemical listed in the RMP)"
        p("  %s %s  %s  [from submission %s]" % (x["date"], x["time"] or "", chem, x["from_submission"]))
        p("      deaths %s | injuries %s | offsite: evacuated %s, sheltered %s, hospitalized %s | damage on-site $%s off-site $%s" % (
            sum(x["deaths"].values()), sum(x["injuries"].values()), x["offsite"]["evacuated"],
            x["offsite"]["sheltered_in_place"], x["offsite"]["hospitalization"],
            fmt_n(x["onsite_property_damage_usd"]), fmt_n(x["offsite"]["property_damage_usd"])))
        p("      initiating event: %s; contributing: %s; changes: %s" % (
            x["initiating_event"], ", ".join(x["contributing_factors"]) or "-", ", ".join(x["changes_made"]) or "-"))
        if full:
            p("      release: %s from %s; duration %s min; env. damage: %s; responders: %s; weather %s" % (
                ", ".join(x["release_events"]) or "-", ", ".join(x["release_sources"]) or "-", x["duration_min"],
                ", ".join(x["environmental_damage"]) or "-", x["offsite_responders"], x["weather"]))
    flag = [s for s in r["accidents_per_submission"] if s["NoAccidents_flag"] == "No" and s["listed"] == 0]
    if flag:
        p("  note: submission(s) %s set NoAccidents=No but list no accidents; the flag is unreliable, the rows are what count"
          % ", ".join(str(s["submission"]) for s in flag))
    p("  " + r["accident_note"])


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--refresh", action="store_true", help="bypass the cache")
    # Repeat the globals on each subcommand so they work on either side of it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--refresh", action="store_true", default=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    _add = sub.add_parser
    sub.add_parser = lambda *a, **k: _add(*a, parents=[common], **k)

    sub.add_parser("health", help="sources up, data vintage")
    s = sub.add_parser("search", help="facilities by current or previous name")
    s.add_argument("name")
    s.add_argument("--state", default="LA", help="two-letter code(s), comma-separated")
    s.add_argument("--city")
    s.add_argument("--include-dereg", action="store_true")
    s = sub.add_parser("near", help="facilities within a radius of a point")
    s.add_argument("lat", type=float)
    s.add_argument("lon", type=float)
    s.add_argument("--radius-km", type=float, required=True)
    s.add_argument("--state", default="LA", help="state file(s) to scan, comma-separated")
    s.add_argument("--include-dereg", action="store_true")
    s = sub.add_parser("facility", help="full RMP profile of one facility")
    s.add_argument("id", help="EPAFacilityID (12 digits)")
    s.add_argument("--submission", type=int, help="a past submission instead of the latest")
    s = sub.add_parser("accidents", help="all accidents across submissions")
    s.add_argument("id")
    s.add_argument("--csv")
    s = sub.add_parser("summary", help="executive summary text")
    s.add_argument("id", help="EPAFacilityID or submission ID")
    s = sub.add_parser("crosswalk", help="FRS registry and program IDs")
    s.add_argument("id")
    sub.add_parser("oca", help="how to reach worst-case scenario data")
    s = sub.add_parser("estimate", help="screening worst-case distances by EPA's OCA guidance method")
    s.add_argument("id", nargs="?", help="EPAFacilityID (or use --chemical/--quantity-lb)")
    s.add_argument("--submission", type=int)
    s.add_argument("--chemical", action="append", help="RMP substance name or ChemicalID (repeatable)")
    s.add_argument("--quantity-lb", action="append", type=float, help="quantity for the matching --chemical")
    s.add_argument("--label", help="name for an entered facility or vessel")
    s.add_argument("--lat", type=float)
    s.add_argument("--lon", type=float)
    s.add_argument("--state", default="LA", help="state for CMS receptor listings (manual mode)")
    s.add_argument("--receptors", action="store_true", help="also list receptors within the largest distance")
    s.add_argument("--radius-mi", type=float, help="receptor radius instead of the largest screening distance")
    s.add_argument("--extra", help="CSV of other receptors to merge (name, lat, lon[, kind, address, source])")
    s.add_argument("--limit", type=int, default=40, help="receptor rows to print (all in --json)")
    s = sub.add_parser("receptors", help="schools, colleges, nursing homes, hospitals near a point")
    s.add_argument("lat", type=float, nargs="?")
    s.add_argument("lon", type=float, nargs="?")
    s.add_argument("--facility", help="EPAFacilityID: use its RMP point")
    s.add_argument("--radius-km", type=float, required=True)
    s.add_argument("--state", default="LA", help="state(s) for CMS listings, comma-separated")
    s.add_argument("--extra", help="CSV of other receptors to merge (name, lat, lon[, kind, address, source])")
    s.add_argument("--limit", type=int, default=0, help="rows to print (0 = all; all in --json)")

    args = ap.parse_args()
    fn = {"health": cmd_health, "search": cmd_search, "near": cmd_near, "facility": cmd_facility,
          "accidents": cmd_accidents, "summary": cmd_summary, "crosswalk": cmd_crosswalk, "oca": cmd_oca,
          "estimate": cmd_estimate, "receptors": cmd_receptors}[args.cmd]
    try:
        res = fn(args)
    except SourceDown as e:
        die("source unavailable: %s" % e, 5)
    if args.json:
        json.dump(res, sys.stdout, indent=1, default=str)
        print()
    else:
        show(args.cmd, res, getattr(args, "limit", 0))


if __name__ == "__main__":
    main()
