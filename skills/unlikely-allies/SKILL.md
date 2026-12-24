---
name: unlikely-allies
description: "Use when building a coalition or looking for messengers beyond environmental groups: local nonprofits, congregations, sporting clubs, farm, civic, business and veterans groups near a site, each with a suggested ask."
argument-hint: "find <eo_la.csv> --zips 70057,70079 [--extra extra.csv] [--types church,outdoors] [--csv allies.csv] | types"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "IRS EO BMF extract columns (EIN, NAME, ICO, STREET, CITY, STATE, ZIP, GROUP, SUBSECTION, ... REVENUE_AMT, NTEE_CD, SORT_NAME per eo-info.pdf, read 2026-12-14) and its file URL (irs.gov/pub/irs-soi/eo_la.csv, posted 2026-12-08); NTEE prefixes in allies.py TYPES"
---

# bayou:unlikely-allies: who else lives here

Decision-makers discount the groups they expect to oppose a project. They notice the rod and gun
club, the Farm Bureau chapter, the homeowners' association, the pastor and the American Legion
post. Those groups have their own reasons to care (water, land, power bills, taxes, the cemetery,
the school bus route) and their own standing with the people who vote.

This skill finds them and suggests how to ask. It never speaks for them: a group is an ally when
it says so itself.

Bundled:
- `allies.py`: `find`, `types` (stdlib, reads saved files only)
- `templates/allies.md`: the output, `ALLIES.md`
- `tests/test_allies.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

## Step 1: The area and the file

Pick the ZIP codes that hold the homes, roads, water and land the project touches: the ZIPs of
`bayou:canvass-lists`' walk area, and any ZIP downstream or along the route. A ZIP is coarse;
that's fine for this.

Save the IRS extract for Louisiana, `https://www.irs.gov/pub/irs-soi/eo_la.csv` (cumulative; check
the posting date on the IRS page; codes explained in `https://www.irs.gov/pub/foia/ig/tege/eo-info.pdf`).
For one organization's filings, use `bayou:front-group-trace`'s `npe` instead. Nonprofit Explorer's
search can't stand in for this file: it has no ZIP field, and a ZIP typed as the query matches
street numbers in other states (tried 2026-12-14).

**Live run (2026-12-14).** The file posted 2026-12-08 has 24,282 Louisiana organizations. For five
St. Charles ZIPs (70047, 70057, 70070, 70079, 70087), `find` sorts 92: 31 congregations and faith
groups, 26 parents, schools and youth, and the rest across the other types. The first run put youth
softball and baseball teams (NTEE N60 to N69) and the humane society (D20) under hunting and
fishing. Youth sports now go under parents and youth, and animal protection is left out.

The IRS file leaves out:
- most congregations, because churches don't have to apply for recognition (filing requirement
  code 06 marks those that did);
- every business, and informal clubs, krewes, prayer groups and fishing buddies.

Add what the campaign knows to `extra.csv`: `name,type,city,zip,source`. Good sources are
members' own lists, the church directory in the parish paper, the parish's occupational license
list, Facebook groups' public pages, and for St. Charles `scp-civics:scp-communities` where
installed.

## Step 2: Sort them

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/unlikely-allies/allies.py" find eo_la.csv --zips 70057,70079 \
  --extra extra.csv --csv allies.csv
python3 "${CLAUDE_PLUGIN_ROOT}/skills/unlikely-allies/allies.py" types
```

A name word decides the type first (NTEE codes are often missing or coarse), then the NTEE code,
then the IRS subsection. "Parish" in a Louisiana name is a place, not a congregation, and is not
used. Amateur sports (NTEE N6x) count as parents and youth, since most are youth leagues; check
each one, as an umpires' association isn't. Groups that fit no type are left out; read the IRS file yourself for anything specific.

| Type | Why they might care | Ask | Frame |
|---|---|---|---|
| Congregations | care for neighbors, who carries the burden | a listening session, a statement, members at the hearing | Churchgoer |
| Hunting, fishing, conservation | water, habitat, access | a letter; members who use the area as speakers | Hunter, Fisherman |
| Farm groups | water, drainage, land, power costs | concerns on the record | Agricultural Worker |
| Homeowners, civic associations | property, traffic, noise, drainage | a board resolution; turnout | Home Owner |
| Chambers, business and service clubs | power bills, a tax exemption others don't get | questions; a local owner as speaker | Fiscal Conservative, Small Business Owner |
| Veterans | local control, honest dealing | a statement; a respected messenger | Patriot, Community Leader |
| Volunteer fire | hazards, water supply, emergency plans | questions on the record | Parent, Senior Citizen |
| Parents, schools, youth | distance to schools, bus routes | parents at the hearing | Parent |
| Heritage, garden, historical | what would be lost, who is buried there | a statement (`bayou:unmarked-burial-screen`) | Patriot, Community Leader |

## Step 3: Ask well

For each group, find someone in the campaign who belongs to it or knows a member, and ask through
them or the group's public channel (its page, its meeting's open comment time, its office). Bring
one page: the project, the one thing that touches their reason to care, with its source from
`FACTS.md`, and the one ask with its date. Get the words from `bayou:message-frame` for their
audience, and for business and fiscal audiences, the per-body figures from
`bayou:fiscal-tradeoff`. Track status in `allies.csv` and put each ask with a date on `OPEN.md`
with `bayou:project add`.

## Step 4: Write it up

Fill `templates/allies.md` as `ALLIES.md`. List a group as an ally, by name, in anything public
only after it has said so itself in writing or on the record, and quote what it said.

## Guardrails

- No street addresses in any output: the address on an IRS record is often a volunteer's home.
- Never contact a group's officers at home, and never pose as a member or a neutral party.
- A group's tax status limits its election work: a 501(c)(3), congregations included, may not
  campaign for or against candidates. Ask about the project and the decision, never a candidate.
- Never claim a group's support it hasn't given, and never imply a member speaks for the group.
