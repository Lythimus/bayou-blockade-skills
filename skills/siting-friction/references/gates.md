---
metadata:
  freshness-cadence: "annual"
  freshness-watch: "NWP 39 text (non-tidal only, 1/2-acre loss, PCN) in the 2026 NWPs and MVN regional conditions; 33 CFR 325.2(d)(3) decision target; R.S. 49:214.25 state/local concern list; R.S. 49:214.34(A) exemption test; LPSC Lightning rule and the suit against it; EO 14318 implementation (FAST-41 coverage, NEPA categorical exclusions); LDEQ PSD/Title V practice; EPA attainment designations for Louisiana parishes"
  freshness-sources: "Corps nationwide permits | 5y | 2026 NWPs (91 FR, 2026-01-08; effective 2026-03-15) | 2031-03; EPA 2024 annual PM2.5 designations | final | intended designations letter 2026-10 | 2027-02-06; LPSC Lightning rule | irregular | 2025-12 order | -"
  freshness-review-by: "2027-02-06"
---

# Gate catalogue for Louisiana siting friction

A gate is something the project must clear before it can build at a site: a permit, a
consultation, a zoning act, a hearing or a legal clock. Each row below says what triggers it,
whether it is ministerial (the agency must grant a complete, compliant application) or
discretionary (the agency weighs it, and the public gets a comment, hearing or appeal), and a
duration range.

**Durations are rule-of-thumb unless a source is named.** They run from a complete application
to a decision. Preparation (surveys, modelling, delineation fieldwork) is in a separate gate
where it gates others. Replace any range with a sourced one when the record has it: a
comparable permit's own dates from EDMS, ORM-Public or the parish minutes beat these.

## Federal

| Gate | Trigger | Kind | Months | Notes |
|---|---|---|---|---|
| Wetland delineation and jurisdictional determination | Any mapped wetland or water on or near the pad | ministerial (no public comment) | 1–3 | A JD already in ORM-Public shortens this. An AJD is valid five years. Read its basis form: item 1 lists each feature, items 6–7 say Section 10 or 404, item 8.f lists non-jurisdictional features. Tidal wetlands stay Section 10 after *Sackett*. |
| NWP 39 (commercial, including data centers) | Fill of non-tidal waters, loss up to 1/2 acre | discretionary, light (PCN) | 1–3 | 2026 NWPs name data centers as an example but kept the scope: **non-tidal waters only, not non-tidal wetlands adjacent to tidal waters, 1/2-acre loss, PCN always** (91 FR, 1/8/2026, effective 3/15/2026). Listing data centers speeds nothing on a wet site. |
| Corps individual permit (Section 404 and/or Section 10) | Fill beyond NWP limits, or any tidal or Section 10 water | discretionary; public notice, hearing request | 6–12 typical; 8–15 when nearly all fill is wetland | Practice runs well past the Corps' regulatory decision target (33 CFR 325.2(d)(3); not re-read 2026-12-22) once the 404(b)(1) alternatives analysis, mitigation and consultations below are added. Rule of thumb. |
| Section 106 (historic properties) | Comes with an individual permit or other federal decision | discretionary consultation | inside the IP | Plantation land in the river parishes: unmarked-burial and NRHP screens (`bayou:unmarked-burial-screen`, `bayou:la-species-cultural-review` Step 5). |
| ESA Section 7 / EFH | Comes with a federal decision | consultation | inside the IP, longer if formal | `bayou:la-species-cultural-review`, `bayou:la-fisheries`. |
| Section 408 permission | Work on, under or through a federal levee, floodwall or channel (river intake, outfall, levee crossing) | discretionary | 4–12 | `bayou:federal-nexus screen` flags levees within the contact distance. A footprint that merely touches the levee right-of-way is not a handle; make it conditional on the design. |
| FAST-41 coverage | Qualifying data-center projects under EO 14318 (7/23/2025; thresholds not re-read 2026-12-22) | process | shortens coordination, not the substantive review | Check the Permitting Dashboard for the project. Common to every site. |

## State (Louisiana)

| Gate | Trigger | Kind | Months | Notes |
|---|---|---|---|---|
| Coastal use permit, local concern | Coastal zone, not wholly on fastland or land 5 ft+ (R.S. 49:214.34(A)) | discretionary; public notice | 2–4 | Parish with an approved Local Coastal Program issues it. St. Charles: `scp-civics:scp-coastal-zone site --geojson`. |
| Coastal use permit, state concern (OCM) | Energy facility siting, pipelines, state-funded projects, state water bottoms, multi-parish dredge/fill (R.S. 49:214.25) | discretionary; public notice | 3–6 | **On-site generation makes a data center a state-concern use.** Joint application with the Corps. |
| LDEQ PSD + Title V | New major source in an attainment area (a gas plant for on-site power) | discretionary; public notice, hearing, 19th JDC appeal, EPA 45-day review and petition | 10–18 from a complete application | Cumulative NAAQS and increment modelling is harder next to existing large sources. Nonattainment NSR (offsets) instead if the parish is nonattainment: check the EPA Green Book. |
| LDEQ air permit for backup generators | Grid-fed data center with a large backup fleet | discretionary | 3–9 | Minor-source or synthetic-minor permits are faster; Part 70 if over thresholds. |
| LDEQ LPDES construction stormwater | Any site over 1 acre disturbed | ministerial | 0–1 | LAR100000 NOI; 48-hour authorization. Common to every site. |
| LPSC: utility generation or large-load contract | Utility builds generation or signs a large-load contract | discretionary; intervention | about 8 on the Lightning track | The Lightning rule (12/2025) targets a vote in about eight months with an LED endorsement; it was sued in 11/2026. Same utility path at every site in one service territory, so usually common-mode. |
| LPSC: self-supply or third-party power | Generation owned by someone other than the utility serving the load | unsettled | — | Ask whether a third-party owner selling to the tenant is a public utility. Common-mode unless the sites have different utilities. |

## Parish

| Gate | Trigger | Kind | Months | Notes |
|---|---|---|---|---|
| Rezoning (and Future Land Use Map amendment) | Use not allowed in the current district | discretionary; Commission hearing, Council hearing | 2–5 | `scp-civics:scp-decisions` gives the Council's record on comparable rezonings and each member's votes. |
| Variance or buffer reduction (ZBA) | A setback or buffer the site cannot meet | discretionary; hearing | 1–3 | St. Charles M-2 major operations: 2,000 ft from R, CR-1 and C-2 unless the ZBA reduces it. |
| Subdivision plat | Assembling or splitting lots | discretionary (preliminary), ministerial (final if compliant) | 2–4 | |
| Use-specific rules | Data-center ordinance and the like | ministerial if met | — | St. Charles (Ord. 26-6-3): M-1 and M-2; generation only in M-2; 300 ft setback; 55 dBA at adjacent residential and noise-sensitive property. |

## Community and litigation

Opposition is scored as each discretionary gate's `contest` level (none, low, med, high), which
stretches that gate's high end. Give the community track its own rows only for a live suit or
an open challenge window (Open Meetings, R.S. 42:24, 60 days; a zoning appeal; a 19th JDC
permit appeal), with the time until it closes or is decided.

Set `contest` from evidence, not from a hunch:

- **high:** organized opposition on record (suit, petition, hearing turnout), or the deciding body's own member on record against the same kind of action.
- **med:** residents adjoin the site, or the site sits in an already-burdened community, with no organized opposition found yet.
- **low:** no adjoining residents and no opposition found.
- **none:** ministerial gates.

## Common-mode

A gate that every candidate site needs on the same terms (same utility, same air basin, same
parish rules) goes on a `site` `*` row. It is reported once and kept out of the ranking. It can
still be the real critical path for every site, often the power. Say so when it is longer than
any site's own path.
