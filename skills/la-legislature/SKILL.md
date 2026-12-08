---
name: la-legislature
description: Louisiana Legislature records from legis.la.gov without a browser or key — keyword search of the current session's bills by subject and title, any bill's status, history, journal pages and documents in any session, committee vote pages (every motion, mover, objector, tally and each member's vote), upcoming committee agendas and past hearing agendas with the testimony instructions printed on them, Senate and House rosters with office, phone, email, parishes and committees, and the state legislative and congressional districts at a point (Census geocoder, coordinates only). Committee and roll-call rosters come out in the officials.md format, so bayou:la-power-map can pick those legislators out of a company's campaign contributions. Use to find bills that would affect a project (carbon dioxide wells and pipelines, local option, coastal use, ITEP), see how a committee voted and who moved what, prepare a resident to testify or write to a committee, find a resident's legislators, or check a legislator's money from an applicant.
argument-hint: <bill HB5 | search terms | vote id | agenda id | seat S19 | lat lon>
allowed-tools: Bash, Read, WebSearch, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "legis.la.gov bill search and session codes; committee vote pages; House/Senate member pages"
  freshness-sources: "Louisiana regular session | annual | 2026 RS | 2027-04"
---

# Louisiana Legislature

Script: `${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py` (standard library, no key). Every command prints a table or text; add `--json` for structured output.

This skill retrieves the record. It does not predict how a member will vote or say why a member voted as they did. Votes, motions and contributions are reported as filed; any connection between them is for the user to draw, under `references/organizer-legal-risk.md` rule 5.

## Commands

### Find bills: `bills`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" bills "carbon dioxide" "CO2" --types HB,SB
```

Matches each term (case-insensitive, from the start of a word, so "pipeline" also finds "pipelines") against every instrument's subject keyword and short title in the **current session**. The site's own search buttons are disabled, so the script pages through the full instrument list for each type and filters locally.

- **Size guard (exit 3).** The first sweep of a day reads every list page: roughly 27 pages of 1.4 MB each for the six types (about 40 MB; 2026 RS held 2,614 instruments). Exit 3 prints the estimate. Tell the user the size, then rerun with `--yes` if they agree. Later searches that day read the cache in `~/.cache/bayou/la-legislature/` and cost nothing; `--refresh` forces a new sweep. House bills are about half of it (1,259 of 2,614 in 2026, about 13 pages or 18 MB); `--types SB` is most of the rest.
- The list carries the author, current status, and the last agenda the bill was considered on.
- Only subject and title are searched, not bill text. Try the statute's own words ("carbon dioxide", "Class VI", "local option", "coastal use", "ad valorem") and the R.S. title number in the subject ("Title 30").
- Earlier sessions: the list ignores the session, so keyword search covers the current session only. Read an older bill by number with `bill --session`, or find its number with a web search first.
- Local bodies often back or oppose a bill by resolution, and a local bill's recitals sometimes list the resolutions behind it. To draft one, naming the bill by number, or to record one in the tracker, use `bayou:model-resolution` (menu item R6).

### One bill: `bill`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" bill HB5 --session 26RS
```

Title, author, current status, every history action with its date and journal page (with the journal PDF link), and the document list: versions, amendments, digests, and committee and floor votes. Session codes are as the site writes them: `26RS` (2026 Regular), `25RS`, `241ES` (2024 First Extraordinary). A committee vote document links to a `CommitteeVote.aspx?moi=` page: give its id to `vote`.

### A committee vote: `vote`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" vote 1001071
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" vote 1001071 --roster-md > natr-roster.md
```

Each motion in order: who moved it, who objected, the tally, each member's vote (yea, nay, absent), and whether the motion carried. "Involuntarily deferred" means the bill was killed in committee over an objection. A report-favorably motion that fails, followed by a deferral motion that carries, is the usual shape. `--roster-md` writes the members who voted as an officials.md roster for the contributions check below.

### Hearings and testimony: `agendas`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" agendas --terms "carbon dioxide" --bills HB5 SB12
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" agendas --meeting 25972
```

Without `--meeting`: every upcoming House, Senate and joint committee meeting, with the agendas that name a term or a bill picked out. With `--meeting`: one agenda, past or upcoming (the id from an `Agenda.aspx?m=` link, which `bill` history and the `bills` list both carry), with its instruments and the testimony instructions printed on it.

**Testimony.** Quote the instructions printed on the agenda itself, not a summary from memory. They differ by chamber and change between sessions (House Rule 14.33, Senate Rule 13.79). On 2026 agendas the Senate asked for written statements emailed to the committee secretary at least four hours before the meeting, and audio or video at least 24 hours before. House agendas named the committee's address (for example `h-natr@legis.la.gov`). Turn this into a short checklist for the user with the deadline worked out from the meeting time.

Committee meetings during session are posted shortly before they are held (not measured). Use `bayou:campaign-watch` with the `legislature` source to be told when a watched bill moves or appears on an agenda.

### Members: `members` and `member`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" members --chamber S
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" member S19
```

`members` lists all 144 seats (39 Senate, 105 House) with name and district; `--roster-md` writes the whole roster. `member` reads one member's page: district office address, phones, legislative email, parishes, and committees. The seat id is the district number (`S19`, `H57`); the script checks it against "District N" on the page.

- **Every senator's page lists the Senate switchboard, (225) 342-2040.** It is not a direct line. Give the district office number first.
- The email is the member's `@legis.la.gov` address. Generic site addresses are skipped.

### Districts at a point: `districts`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" districts --lat 29.9416 --lon -90.3967
```

Sends **coordinates only** to the Census geocoder and returns the state Senate and House districts (the current plan: "2026 State Legislative Districts") and the congressional district, then each member's contact details. Get the coordinates from a pin the user drops, `bayou:facility-coordinates` for a plant, or `bayou:geo-distance` Step 1 for an address (tell the user that step sends the address to a geocoding service). The Legislature's own Find My Legislators page is not used: it sends the address to Google.

## Money: legislators against an applicant's contributions

1. Roster: `vote <moi> --roster-md > roster.md` for a committee that heard the bill, or `members --roster-md > roster.md` for everyone.
2. Contributions: `bayou:la-power-map` Step 2, `ethics_search.py contributions "<company or PAC>" --from <date> > contributions.csv`.
3. Join: `ethics_search.py officials --contributions contributions.csv --roster roster.md`.

Treat each match as a lead. A `last name only` match is often someone else: in testing, a House committee member named Landry matched gifts to the governor. Confirm `first and last` matches from the filer's report. Report recipient, contributor as written, date, amount and report number, beside the vote. Never write that a contribution caused a vote.

For a member's financial disclosure (businesses, income sources, creditors), use `bayou:la-power-map` Step 4 with `--office` set to the chamber ("Representative", "Senator") and `--last`.

## Dead ends

- **`BillSearch.aspx` keyword, text and range searches.** The buttons are rendered `disabled` by the server, and a POST naming the button is ignored, also after a TextChanged postback. The script pages `BillSearchListQ.aspx` instead.
- **Session on the list page.** `s=`, a `-2025` suffix, `sid=` and the session dropdown postback all still return the current session.
- **`BillSearchListQ.aspx?r=HB*` or a range like `r=HB100-HB120`.** Zero rows. Only `r=HB1%2A` returns the full list.
- **`Cmte_Meetings.aspx`.** 404. `ByCmte.aspx` has the meetings.
- **`FindMyLegislators.aspx`.** Works, but sends the address to Google; use `districts`.
- **LegiScan.** Its API needs a key. Nothing here uses it.

For St. Charles parish bodies, use the `scp-civics` skills; for parish-council agendas elsewhere, `bayou:parish-council-agendas`.

## Citation format

> **Louisiana House of Representatives, Committee on Natural Resources and Environment**, HB5 (2026 Regular Session), vote of 5/19/2026: motion to report with amendments failed 7–9; motion to defer involuntarily (Rep. Riser; objection Rep. DeWitt) carried 10–6, source: [CommitteeVote.aspx?moi=1001071](https://legis.la.gov/legis/CommitteeVote.aspx?moi=1001071) (retrieved 2026-11-21).
