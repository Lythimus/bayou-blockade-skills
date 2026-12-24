---
name: shell-llc-unmask
description: "Use when a rezoning, land purchase, ITEP application or utility contract names an unfamiliar LLC or code name: links it to an owner through state, clerk, assessor and agency records, graded, before anyone says who it is."
argument-hint: "links <observations.csv> | grade <observations.csv> --target LLC --owner NAME | timeline <events.csv> --announce DATE"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "annual"
  freshness-watch: "Commercial registered agent names and addresses in unmask.py MASS_AGENTS and MASS_ADDRESSES (add any agent seen serving many unrelated companies); Secretary of State commercial search (reCAPTCHA, manual); Delaware Division of Corporations entity search (name, file number, formation date and agent free; more for a fee); R.S. 44:22, 44:22.1, 44:22.2 (44:22.2 ends 2028-01-01); Laidley LLC worked example (Docket U-37425; Meta's FY2025 Exhibit 21.1 searched 2026-12-14, no Laidley)"
---

# bayou:shell-llc-unmask: who is really behind the project

A data center or plant often arrives as a new LLC with a bland name and a commercial registered
agent. The land is optioned, the parish signs a nondisclosure agreement, LED keeps the negotiation
confidential under a code name, and the company's name comes out when the deal is done. Finding
the owner early gives a campaign time. It is also a message: "they didn't want you to know it was
Meta."

That message is only as good as the record behind it. **A wrong attribution is the fastest way to
lose credibility, and naming the wrong company can be defamatory.** So this skill grades every
link, and the grade decides what may be said.

| Grade | What the record shows | What the campaign may say |
|---|---|---|
| **confirmed** | The owner's own filing or statement (an SEC Exhibit 21 subsidiary list, a press release naming the LLC, the owner signing as the LLC's officer), or an agency's own record naming the relationship (an LPSC order, an LDEQ permit, a parish ordinance) | It as fact, citing the record |
| **strong** | Two independent kinds of tie in agency or registry records: the same manager and the same office, the same officer and the same parent in GLEIF | The ties, not the conclusion: "X LLC shares its manager and its office with Meta's data center subsidiary, per the Secretary of State." Ask the owner or the public body to confirm |
| **reported** | A news report, or a third party's testimony or application in an agency docket, says so | Attributed: "The New York Times reported on July 27 that..." Never as the campaign's own finding |
| **suggestive** | One kind of tie, or only a mirror like OpenCorporates | Nothing in public. Keep digging; put it on `OPEN.md` |
| **none** | No tie, or only a shared commercial agent | Nothing |

Bundled:
- `unmask.py`: `links`, `grade`, `timeline` (stdlib, local files only)
- `templates/unmask.md`: the output, `UNMASK.md`
- `templates/nda-request.md`: draft records request for nondisclosure and confidentiality agreements
- `tests/test_unmask.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

## Step 1: Write down every name the project uses

From the trigger document (a rezoning application, a deed, an ITEP notice, a utility contract, an
LDEQ application), and from the project's ledger, list:
- every entity name: the LLC, any "Project X" code name, the applicant on each permit, the
  customer named in a utility filing, the buyer on the deed;
- every person: signers, managers, officers, the notary and the attorney who prepared each act;
- every address, phone number, email domain and website.

Write them as rows of `observations.csv` in the project's `entities/` folder:

```
entity,kind,value,layer,source,date
Laidley LLC,claim,Meta Platforms Inc,filing,"Kunkel testimony, LPSC Docket U-37425, p. 2",2025-04-11
```

- `kind` is what the value is: `registered_agent`, `organizer`, `officer`, `manager`, `member`,
  `address`, `mailing_address`, `attorney`, `notary`, `signer`, `email`, `phone`, `domain`,
  `parent`, or `claim` ("this entity is controlled by <value>").
- `layer` is who is saying it: `owner` (the owner's own filing or statement), `state` (an
  agency's own record: Secretary of State, LDEQ, LPSC order, assessor, Clerk of Court), `registry`
  (GLEIF, SEC), `filing` (someone else's application or testimony in an agency docket), `mirror`
  (OpenCorporates and similar), `press`, or `lead`.
- One fact per row, with the source a reader can open.

## Step 2: Pull the records

Work outward from the LLC. Each source says something different:

| Source | What it shows | How |
|---|---|---|
| Secretary of State business filing | Charter number, type, home state, formation date, registered agent, officers or managers as filed | Manual, through the reCAPTCHA: `bayou:la-power-map` Step 3. Never script it |
| Home-state registry | A Delaware LLC's formation date and agent (free); its members are not public | Delaware Division of Corporations entity search, manual |
| OpenCorporates, GLEIF, SEC Exhibit 21 | Mirror of the state record; legal parents; the owner's own subsidiary list | `bayou:la-power-map` (`entity_search.py gleif`, `ex21`). An Exhibit 21 that lists the LLC is `owner` layer |
| Clerk of Court index and acts | Options, sales, servitudes; who signed for the LLC and under what authority; the notary; "this act prepared by" | `bayou:eclerks-land-index`. A corporate resolution attached to an act often names the parent's officer |
| Assessor | Owner of record and the mailing address for tax bills, which may be the parent's real office | `bayou:parish-assessor-gis` |
| Confidential-negotiation notices | A code name and the date LED, a port or a parish made the negotiation confidential (R.S. 44:22, 44:22.1, 44:22.2) | `bayou:led-project-signals` |
| ITEP and other incentives | The applicant, its parent company and its consultant | `bayou:itep-lookup` |
| Utility filings | The customer as named in the service agreement, and sometimes its parent | `bayou:lpsc-dockets`, `bayou:ratepayer-impact` |
| LDEQ | The applicant, its responsible official and its consultant | `bayou:ldeq-ai-lookup`, `bayou:ldeq-edms-search` |
| Parish agendas | The applicant on a rezoning, and who spoke for it | `bayou:parish-council-agendas` |
| Websites and domains | Who registered the project site, when, and what it said before the name came out | `bayou:web-history`; a domain's registration date from the registry's RDAP record |
| Lobbying and money | The lobbyist registered for the LLC, and for whom else | `bayou:la-power-map` |

**Records a commercial registered agent fills in tell you nothing.** CT Corporation, Corporation
Service Company and their peers act for hundreds of thousands of companies, at the same few
addresses (1209 Orange Street in Wilmington, for one). `unmask.py` lists them so they never link two
entities. If an agent you meet acts for many unrelated companies, add it to `MASS_AGENTS`.

**Notaries and attorneys are leads, not owners.** A law firm that forms LLCs for one developer is a
real tie. A notary who notarizes half the parish's acts is not. Read the act.

## Step 3: Find the shared values

```bash
U=${CLAUDE_PLUGIN_ROOT}/skills/shell-llc-unmask/unmask.py
python3 -I $U links entities/observations.csv
```

It prints every value two or more entities share (people, addresses with suite numbers folded
away, phones, domains), with the layers and sources behind it, and groups the entities linked by at
least one non-generic value. Each group is a list of leads to read in context.

## Step 4: Grade the link

```bash
python3 -I $U grade entities/observations.csv --target "Laidley LLC" --owner "Meta Platforms"
```

It reports the grade, every reason, and the sentence the campaign may use at that grade.

**Worked example (2026-12-14).** Laidley LLC is the customer on Entergy Louisiana's electric
service agreement in Docket U-37425. Two public statements tie it to Meta:
- Catherine Kunkel's direct testimony for the Alliance for Affordable Energy and UCS, filed
  2025-04-11, calls it "a subsidiary of Meta Platforms, Inc." (p. 2). That is a third party's
  filing.
- A New York Times article of 2026-07-27, seen only in a summary, reports that Meta used Laidley,
  a Delaware LLC, for the "Project Sucre" tax-break bid.

Graded on those two, the link is **reported**: attribute it to the witness or the paper. To reach
**confirmed**, look for Meta's own record (an Exhibit 21 listing Laidley, through
`entity_search.py ex21 "Laidley"`), Entergy's application or the LPSC's order naming Meta as
Laidley's parent, or the Secretary of State filing showing Meta's officers as Laidley's managers.

**SEC check (2026-12-14).** `entity_search.py ex21 "Laidley" --from 2024` found 8 filings that use
the word, none of them an Exhibit 21 and none Meta's: a SunPower officer of that surname and a
Queensland place name. A full-text search limited to Meta (CIK 1326801) finds no "Laidley" at all,
including in the Exhibit 21.1 to its 10-K filed 2026-01-29. That doesn't weaken the link: a
subsidiary list need only name significant subsidiaries, and a new single-project LLC rarely is one.
It means the SEC can't move the grade past **reported**. Those 8 filings are a reminder to read
every hit before writing it down. To open a filing's documents by script, www.sec.gov wants a
User-Agent with the user's own name and email (it refuses undeclared tools); never make one up.
Open them in a browser instead when that isn't set.

The Secretary of State search sits behind a reCAPTCHA, so this skill leaves it manual even with
www.sos.la.gov allowed.

## Step 5: The timeline

Secrecy is a story when the dates show it. List what the LLC did before the public knew:

```bash
python3 -I $U timeline entities/events.csv --announce <YYYY-MM-DD>
```

`events.csv` has `date,entity,event,source`. Put in formation, the first option or sale, the
confidentiality notice, the ITEP advance notification, the LDEQ application, the utility filing and
the rezoning application. The script sorts them and counts the days before the announcement.

## Step 6: Ask for the agreements

Parishes, ports, school boards, LED and economic-development districts sign nondisclosure
agreements with site selectors. Those agreements are public records unless a statute makes them
confidential; R.S. 44:22 and its sister sections let a body keep a negotiation's records
confidential for a time, but each determination must be published (`bayou:led-project-signals`
explains the windows and when they end). Draft a request from `templates/nda-request.md` through
`bayou:la-public-records-request`, never sent by this skill, for:
- every nondisclosure or confidentiality agreement naming the project or its code name;
- the confidentiality determination and its notice;
- correspondence with the site selector or the LLC's attorneys.

A denial that cites a confidentiality statute is a finding: it confirms a negotiation existed.

## Step 7: Write it up

Copy `templates/unmask.md` to `<project root>/entities/UNMASK.md`. Add the entities and their
relationships to the project's `ENTITIES.md`, in the format `bayou:la-power-map` defines, with the
grade in its **Confirmed?** column (`state record`, `registry`, `press only`, `pending`). Put each
unresolved question on `OPEN.md` with `bayou:project add`.

For outreach, `bayou:message-frame` decides how to use it. The line "they hid the name behind an
LLC" needs a **confirmed** grade, or must be attributed at **reported**.

## Guardrails

- Never name a private person as the owner. Officers and managers of a company are listed only as
  filed with the state (`bayou:la-power-map`'s rule), and a private landowner who sold land is not
  part of the story.
- Never contact the LLC's agent, notary or attorney while posing as someone else, and never try to
  get records by pretexting.
- Never get around a CAPTCHA, a login or a site that refuses automated access. Those records are
  fetched by hand or stay leads.
- A grade is about the record, not about what's likely true. Report what the record shows, and
  let the grade rise when the record does.
