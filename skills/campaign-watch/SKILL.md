---
name: campaign-watch
description: "Use to set up or rerun a standing watch on a Louisiana company, project, parish or LDEQ AI number, reporting only what is new: EDMS filings, new AIs, ITEP, Bond Commission, parish agendas, coastal permits, Corps permits, Title V, new and followed LPSC dockets, MISO, confidential-project notices."
argument-hint: "<terms, parishes or AI numbers to watch, or the watch folder to rerun>"
allowed-tools: Bash, Read, Write, Grep, Glob, Skill, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "every adapter's source (EDMS, FastLane, SBC, Legistar/CivicClerk, OCM, EPA Title V timeline, MISO, LPSC Valence docket portal, ORM-Public permits API, LPFA, ports, LED, louisianapublicnotice.com search API, legis.la.gov); rerun any baselined watch as the smoke test"
---

# Campaign watch

Most fights are lost because residents hear about a project at the draft-permit notice. Earlier traces exist: a company registers a new Agency Interest with LDEQ, files an ITEP application, has a bond docketed at the State Bond Commission, or LED takes a Certified Site off the market. Each trace is reachable through another skill in this plugin, but nobody checks them all every week. This skill does, and reports only what changed.

```bash
W="${CLAUDE_PLUGIN_ROOT}/skills/campaign-watch/scripts/watch.py"
```

Standard library only; Python 3.9 or later. Every source except `edms` and `ldeq-ai` calls a sibling skill's script (`itep-lookup/fastlane.py`, `la-bond-dockets/sbc_dockets.py` and `issuer_agendas.py`, `parish-council-agendas/agendas.py`, `la-legislature/legis.py`, `la-coastal-use-permits/ocm_notices.py`, `ferc-elibrary/miso_queue.py`, `lpsc-dockets/lpsc_docket.py`, `usace-408-permits/orm_permits.py`, `led-project-signals/led.py` and `negotiation_notices.py`) and reads its `--json` output, so each source's parser and privacy allowlist stay in one place. The SBC and issuer sources need `pdftotext` (poppler); the St. James and Assumption agendas need `tesseract`.

## 1. Set up or find the watch

A watch is a folder in the user's project holding `watch.json` and `reports/`. Look for an existing `watch.json` first. The script refuses a folder inside the plugin, because what someone watches reveals what they are working on.

```bash
python3 "$W" add --dir <folder> --name "<label>" \
  --term "<company or project>" --parish "<Parish>" --ai <AI number> [--bill HB5 --bill 27RS:SB12] [--docket 32689] \
  [--source edms --source itep ...] [--since YYYY-MM-DD]
python3 "$W" sources            # what each source needs and covers
python3 "$W" show --dir <folder>
```

- **Terms** are company, project and site names, matched as plain text, not case-sensitive. Use the legal entity names the filings use ("Plaquemines Expansion", "Venture Global"), plus a short form. Add the project's code name if one is known ("Project Henry" was the Port of South Louisiana's bond caption for the Hyundai-Posco steel mill). Agencies keep using code names on agendas and in CEAs long after the company is public, and a company-name term won't match them.
- **Parishes** are written the way LDEQ and LED write them: `Plaquemines`, `St. Charles`, `East Baton Rouge`. The LDEQ parish filter is case-sensitive, so `PLAQUEMINES` returns nothing, and the script treats a zero count for a parish as an error rather than as "nothing new".
- **AIs** are LDEQ Agency Interest numbers (`bayou:ldeq-ai-lookup`).
- **Bills** are Louisiana Legislature instruments, read by the `legislature` source: `HB5` for the session `legis.py` defaults to, or `27RS:HB5` to name the session. Find them with `bayou:la-legislature` (`legis.py bills <terms>`).
- **Dockets** are LPSC dockets, given by the portal's numeric docketId (`32689` is U-37853), not the U-number: the portal's search is broken, so a U-number can't be looked up there. The `lpsc-new` source prints each new docket's docketId; for an older one see `bayou:lpsc-dockets`, "Finding a docketId".
- `--source` limits the watch to named sources; without it every source whose inputs are present runs. `--since` defaults to 90 days back.

Run `add` again to extend a watch. A new term, parish or AI rebaselines only the sources that read it (each adapter's `INPUTS`), so their next run reports nothing new while the other sources report as usual; `add` prints which ones. Run the watch just before extending it.

## 2. Run it

```bash
python3 "$W" run --dir <folder> [--source NAME ...] [--until YYYY-MM-DD]
```

A run takes one to three minutes; the SBC source downloads agenda PDFs on its first pass (cached afterwards). Weekly is enough for every source here; the SBC posts its Preliminary agenda about a week before each monthly meeting. This skill does not schedule itself. If the user wants a schedule, they set one up (`/loop`, `CronCreate`, or their own cron), and each run only reports what is new.

The report is saved in `<folder>/reports/` and printed. Sections, per source: **new**, **changed** (with the field that changed, before and after), **no longer listed** (only for sources that return their whole universe on each run), and **not checked** (with the error). Then **deadlines found**, soonest first, and the window each source covered.

### Replaying a past window

```bash
python3 "$W" add --dir <scratch folder> --term ... --since 2026-06-01
python3 "$W" run --dir <scratch folder> --until 2026-10-15 --replay
```

`--replay` ignores the first-run baseline rule, so everything in the window is listed as new with its source date. Use it to test a watch against a past campaign: did the project show up before its notice date? The `edms`, `itep`, `sbc`, `parish-agendas`, `lpsc`, `lpsc-new`, `negotiations`, `lpfa-notices` and `issuer-agendas` sources honour `--until` (agendas are read as they stand today). LDEQ Agency Interests, OCM notices, EPA's Title V timeline, Corps permits, the MISO queue, Certified Sites, LED pages and LaTrac contracts are current state only and cannot be replayed; the report says so. For AIs, the AI number orders registrations (higher is newer), but no registration date is published.

## 3. Sources

| Source | What it reads | Key | Whole universe each run? | Date used |
|---|---|---|---|---|
| `edms` | EDMS documents for each watched AI entered in the window | document id | no (windowed) | **entry date** (when LDEQ indexed it); document date shown too; on a Final Permit document, the earliest LDEQ appeal deadline (and a later "likely" one on an affidavit of mailing) |
| `titlev` | EPA's Louisiana Title V timeline rows for watched AIs or naming a term (via `decision-clock`) | authorization number | no (EPA drops old rows) | EPA review end; petition file-by date as a deadline |
| `ldeq-ai` | Every AI in each watched parish, and AIs whose name matches a term statewide | AI number | yes | none published; AI number order |
| `itep` | FastLane ITEP project applications (2025 rules) and QJ/EZ advance notifications received in the window, by parish and by term | project ID | no (windowed) | received date |
| `sbc` | State Bond Commission agenda items matching a term, meetings in the window | docket number | no (windowed) | meeting date |
| `parish-agendas` | Council, P&Z, ZBA, coastal-zone and IDB agenda items in each watched parish that hit a `keywords.json` category or name a term | parish, meeting id, matter file (or title hash) | no (windowed, plus 45 days ahead) | meeting date; public hearing date as a deadline |
| `ocm-notices` | OCM coastal use permit and consistency notices on the DCE notices page, in watched parishes or naming a term | CUP or consistency number, notice date | no (current page only) | notice date; comment deadline |
| `ocm-status` | OCM semi-monthly status reports: CUPs issued, not required or withdrawn, and local-concern applications, in watched parishes or naming a term (via `la-coastal-use-permits/ocm_status.py`) | CUP number | no (windowed by report date) | report date; withdrawn date shown |
| `miso` | MISO queue and ERAS requests in each watched parish, plus unlocated requests under a transmission owner serving it | project number (J…, E…) | yes | queue date |
| `lpsc` | Each followed LPSC docket: status, parties and synopsis; every filing in the window (via `lpsc-dockets/lpsc_docket.py`) | docketId; filing id | no (windowed) | filed date |
| `lpsc-new` | LPSC dockets opened in the window: electric, gas, water and rulemaking cases, statewide (via `lpsc-dockets/lpsc_docket.py new`) | docketId | no (windowed) | date opened |
| `corps-permits` | Corps New Orleans District standard permits and letters of permission in watched parishes or naming a term: pending, notice date, decision (via `usace-408-permits/orm_permits.py`) | DA number | no (pending list whole; issued windowed) | decision, notice or received date |
| `negotiations` | Official-journal notices of R.S. 44:22 (LED), 44:22.1 (port) and 44:22.2 (parish or municipality) confidentiality determinations, all Louisiana; minutes and agendas citing those sections (via `led-project-signals/negotiation_notices.py`) | statute, body, determination date, code name; notice id for a mention | no (windowed) | first publication on the site |
| `lpfa-notices` | LPFA TEFRA public notices naming a term, or a watched parish in the project location | notice URL | no (windowed) | posted date; hearing date as a deadline |
| `issuer-agendas` | LPFA, Port of South Louisiana, Port of New Orleans, Port of Greater Baton Rouge and Ascension IDB agendas and minutes naming a term | PDF URL | no (windowed, plus 60 days ahead) | meeting date |
| `legislature` | Each watched bill's status and latest action; upcoming House, Senate and joint committee agendas naming a watched bill or term | session and bill; agenda id | no (current status and upcoming meetings only) | latest action date; hearing date as a deadline |
| `led-sites` | LED Certified Sites in watched parishes (all Louisiana if none) | site id | yes | listing modified date |
| `led-docs` | PDF and spreadsheet links on the LEDC board, BCI board, FastSites, Certified Sites and reports pages | file URL | yes | upload month in the URL |
| `led-news` | LED news releases whose slug names a term or watched parish | URL | no (windowed) | sitemap lastmod |
| `led-contracts` | LED cooperative agreements and other contracts on LaTrac | contractor, begin date, amount | yes | begin date |

What each one is good for, and its traps:

- **`edms`.** Use `entryDate`, not `documentDate`. On 2026-11-13 LDEQ indexed a Shell Norco flaring report dated 2025-07-27; a document-date window would never have shown it. The EDMS date filters are silently ignored unless both bounds are set, so the adapter always sends both and treats a filtered total equal to the unfiltered total as a failure. Applications, public notices, final permits, enforcement and legal documents are flagged. Staff names on records are not stored.
- **`ldeq-ai`.** A new AI is often the first public trace of a facility: AI 251450 "Plaquemines Expansion LLC - Plaquemines Expansion" sits among the newest AIs in Plaquemines Parish. The list includes private people. The adapter drops AIs typed as licensed personnel and those named "Residence ..." before anything is stored, and counts what it dropped; it can't recognise every individual ("<person's name> - Bulkhead & Camp Construction" stays in). Never carry a private individual's name from an AI title into outreach. The first run lists the ten highest AI numbers per parish as context.
- **`itep`.** Under the 2025 ITEP rules the early filing is the **project application**, not the advance notification: FastLane holds 112 ITE project applications received in 2026 and no ITE advance notifications. QJ and EZ still use advance notifications, but none were received in 2026 through November 17 (150 QJ and 109 EZ in 2025); the skill reports that count rather than assuming coverage. Restoration Tax Abatement is left out by default because its filers are mostly private homeowners named on the record. Each ITEP application carries a **Local ITEP Committee due date** (FastLane's `localITEPCommitteeContactDueDate`); it is reported as a deadline, because the committee's meeting on the application is public business (LAC 13:I.549(C)(2)) and a committee that does not act is deemed to accept. Confidential records are counted and listed with parish and investment only.
- **`sbc`.** Matches terms against agenda item text. A caption or par change between the Preliminary, Posted and Final agendas is reported as a change. If the download guard stops the search (more than 25 uncached PDFs), the source is reported as not checked; shorten `--since` or prime the cache with `sbc_dockets.py --yes search`.
- **`parish-agendas`.** Runs `agendas.py alerts` once per watched parish, so one parish's download guard or outage is a gap for that parish only. Only parishes `verified` in `parish-council-agendas/parishes.json` are read; the others are reported with the registry's note. With parishes watched, every category in `keywords.json` is reported (St. Charles: about 20 items in three months, many routine lot rezonings); narrow with `"options": {"parish-agendas": {"categories": ["rezoning", "industrial"]}}` in `watch.json`. Terms are matched as plain text. A matter's appearance at each meeting is its own item (introduction, then hearing, then any re-hearing), and an action, outcome or hearing-date change on the same agenda is a change. Meetings on the calendar with no agenda yet are listed under "Read", not as gaps. A meeting that isn't on the parish calendar yet can't be seen at all: on 2026-11-17 St. Charles's Legistar had no 12/3 P&Z meeting. A replay reads today's version of each past agenda and can't show when it was first posted. The St. Bernard council agenda carries its packet; a first run over 90 days trips the 25 MB guard (`agendas.py alerts st-bernard --since ... --yes` once fills the cache).
- **`edms` appeal deadlines, `titlev`.** A Final Permit document gets one "earliest" deadline per AI and document date: 30 days from the decision date under R.S. 30:2050.21. The clock really runs from the day LDEQ mails the notice (.23(D)), so the window may end later; an affidavit of mailing gets its own "likely" deadline. Run `decision-clock ldeq --ai N` for the whole picture, and once a decision is pending run the watch daily, because EDMS entry lags the document date by about a week. `titlev` rows show up before EPA's review ends; a changed review-end date, petition date or comment is reported as a change and usually means EPA objected or LDEQ resubmitted, which restarts the 45 days. Its deadline is the earlier of EPA's listed petition date and review end + 60. It runs on AIs and terms, never parishes (EPA's table has no parish), and cannot be replayed.
- **`ocm-notices`.** The page holds only recent notices and drops each one some days after its comment period ends, so it is read every week or a notice can be missed; it is not marked "no longer listed". A parish-only match on bulkheads, piers, docks and camps is counted, not listed, because those applicants are mostly homeowners; a term match lists it. Decided CUPs and local-concern applications are the `ocm-status` source.
- **`ocm-status`.** The reports name a state-concern CUP only once it is decided (issued, not required, withdrawn). Applications under review appear only as counts, so a project under review shows up in `ocm-notices`, not here. An item's key is its CUP number, so a CUP that is later issued after being listed as withdrawn, or the reverse, is reported as a change. Local-concern rows give no project text and are mostly homeowners. A parish-only match on a "SURNAME, GIVEN" applicant is counted, not listed; a term match lists it. 2026 reports are scans that the script OCRs on first read (seconds per page; cached after). A half-month with no report, an index link that returns an error page, or a line that held a CUP number but didn't parse is a gap.
- **`miso`.** Newer requests are published with no state, county or POI; they are listed when their transmission owner serves a watched parish, flagged "location not published". Those are often the earliest sign of a large load (the ERAS E0029 summary names a hyperscale data center). A withdrawn request is not a cancelled project. If the ERAS workbook can't be read, that is a gap and nothing is marked "no longer listed" that run.
- **`lpsc`.** Follows only dockets added with `--docket`; `lpsc-new` finds new ones. Each filing is one item, flagged "comment opportunity" (an ALJ's Notice of Opportunity to Comment), "official bulletin notice" (the docket's listing in the LPSC bulletin, which interventions follow), "order or ruling", "testimony" or "brief". Sealed files are counted, never named beyond the portal's own file name. A new intervenor or a status change on the docket is a change. Filing dates are the portal's; the procedural schedule and any comment deadline are inside the PDFs, so open them (`lpsc_docket.py download --match` and `grep`) before putting a date in the calendar. On U-37853 (Waterford 6 and Westlake), a replay of February–April 2026 lists the application (2/11, four sealed files), the bulletin listing (2/27), the interventions, the status conference notice and two notices of opportunity to comment (3/18, 4/17).
- **`lpsc-new`.** Runs in every watch, because a utility case rarely names a parish; terms and parishes only mark matches. The portal's searches fail, so the script steps through docketIds and caches what it reads: the first run on a machine takes about two minutes, later ones about half a minute. Motor-carrier (T-) and telecom dockets, most of what is opened, are counted and not listed unless a term names one. The portal lists a docket shortly before its bulletin notice (1 to 16 days between the opening and published dates on 296 dockets checked 2026-12-28), and interventions run from that notice, so act on a new docket the week it appears. A docket number with no readable page is a gap: some are skipped, some are filled months later (S-38032 was opened 2026-10-30 among June's numbers), and a filled one is picked up by its opening date.
- **`corps-permits`.** The API has no parish field, so the parish is read from the end of the project name ("... - Ascension"); a name that gives none is caught only by a term. **It has no notice text and no comment deadline.** When an item is flagged "public notice", open the district's notice in a browser tab the same day (`bayou:usace-408-permits`, "New Orleans District public notices") and put the expiration date in the calendar. A pending permit that later shows a notice date, or is issued, is reported as a change; one that leaves the pending list without appearing among the issued is reported once as "no longer pending". Applicant contact names are matched against terms and never stored, and a private homeowner's bulkhead or dock is counted, not listed. New Orleans District only, and only individual permits and letters of permission: nationwide and general permit work never appears. How soon after publication a notice date reaches the API has not been measured.
- **`negotiations`.** Runs in every watch: an LED notice names no company and no parish, so all of them are listed (15 LED determinations from March 2025 to November 2026, ten of them since September 2026) and terms and parishes only mark matches. A determination is the earliest public trace of a project: the body, the date and usually a code name ("Project Comet"). Add a code name as a term so its later agenda items, bonds and filings match. Copies of one notice across papers and days are one item. When a notice first appears on the site more than the statute's 10 days (5 for 44:22.2) after the determination, the item says so; that is when it reached this database, not proof of a late official-journal notice. Mentions are minutes, agendas and resolutions citing those sections; they keep only about 300 characters around the citation, because minutes name private commenters. Coverage: only papers on louisianapublicnotice.com; the archive starts 2023-12-07 and the first LED notice in it is dated 2025-03-27; image-only notices have no text and can't be matched; a day or two at the 30-day line between the current and archive searches may be in neither, reported as a gap. A watch run weekly read that day from the current search on an earlier run, so for it the gap line is a reminder, not a hole.
- **`lpfa-notices`, `issuer-agendas`.** A TEFRA notice names the borrower, par, location and hearing date; the hearing is reported as a deadline. Agenda hits are passages naming a term, with "notice of sale" flagged (R.S. 9:2347(G) contest period). The Port of Greater Baton Rouge posts scans, counted in one gap line per issuer. Check `la-bond-dockets` for what the hit means.
- **`legislature`.** Runs `legis.py bill` once per watched bill and `legis.py agendas` once. A changed status, latest action or document count is reported as a change; a new committee vote or amendment shows up as a new document. Agenda terms are matched against item captions only, not bill text. Committee meetings during session are posted shortly before they are held, so run the watch daily while the Legislature sits (the regular session opens in March in even years and April in odd years). Between sessions the agenda list holds only interim meetings. It cannot be replayed. The keyword sweep of all bills (`legis.py bills`, about 40 MB) is not run by the watch; run it by hand at the start of a session and add what it finds with `--bill`.
- **`led-*`.** See `bayou:led-project-signals` for what each LED source means and what it cannot show.
- **St. Charles Parish.** The parish's own sources are watched by `scp-civics:scp-watch` in the companion plugin: the Herald Guide legal notices (rezoning, plat, variance and coastal-use notices) and the Legistar calendar for every parish body, which lists meetings and cancellations before agendas post. This watch has neither. For a St. Charles project, run both: `scp-watch` for the parish, this skill for the state, federal and financing sources. Both report St. Charles agenda items; treat `scp-watch` as the record for those. A parish or port confidentiality notice (R.S. 44:22.2, 44:22.1) printed in the Herald Guide can reach both; this skill's `negotiations` source is the record for it, because it groups the copies and reads the statute.

## 4. Check what it found

- **A new AI or ITEP application:** run `bayou:itep-lookup` (`fastlane.py project <ID>`), `bayou:ldeq-edms-search` on the AI, and `bayou:epa-frs-crosswalk`. Add the AI to the watch so its documents are followed.
- **A new EDMS application or public notice:** open it (`bayou:ldeq-edms-download`) and check `bayou:la-comment-calendar` for an open comment period.
- **An SBC item:** `bayou:la-bond-dockets` for the stage, the issuer's TEFRA notice and, after the meeting, the outcome.
- **A Certified Site going unavailable:** pull its due-diligence file list with `led-project-signals site <id>` before it is taken down; those files are the applicant's later exhibits.
- **A parish agenda item:** `bayou:parish-council-agendas track <parish> "<case or applicant>"` for its path from commission to council, then `bayou:hearing-prep` for the meeting.
- **A bill change or hearing:** `bayou:la-legislature` (`legis.py bill`, then `vote` on any new committee vote, and `agendas --meeting <id>` for the testimony instructions), then `bayou:hearing-prep`.
- **An OCM notice:** resolve the CUP number to its site through SONRIS (`bayou:la-coastal-use-permits`, step 2) and note the comment deadline.
- **A MISO or ERAS request:** `bayou:lpsc-dockets` for the utility's certification docket and `bayou:ferc-elibrary` for the interconnection agreement. Once you have the docket's docketId, add it with `--docket`.
- **A new LPSC docket:** follow it with the `--docket` line printed on the item, and read the application (`lpsc_docket.py docs <docketId> --public`). The bulletin notice starts a short intervention period (a December 2026 docket states 15 days).
- **A Corps public notice:** read the notice for its expiration date and drawings, then `bayou:la-coastal-use-permits` for the state permit on the same site and `bayou:premature-construction` if work may have begun.
- **An LPSC filing:** a comment opportunity or ruling usually sets a date; download it (`bayou:lpsc-dockets`, `download --match`) and read the date before telling anyone. Testimony and briefs map the issues.
- **A confidentiality determination:** note the code name and add it as a term. Confidentiality ends at 12 months unless renewed, at 24 months at most, and as soon as the deal goes to a public body at a public meeting. After that the file is a public record: draft a request to the body (LED, the port, the parish) with `bayou:la-public-records-request`. Records of the body's own expenses on the negotiation are public throughout, with the company's identity redacted. See `bayou:led-project-signals`, "Confidential negotiations".
- **An LPFA notice or issuer agenda hit:** `bayou:la-bond-dockets` for the SBC stage and the outcome.
- **A deadline:** put it in the campaign calendar and check it against the source document before telling anyone. A FastLane date field is a data-entry value, not a notice. Once checked, it goes into `PROJECT.md` as a milestone or a track `clock` ([project layout](../../references/project-layout.md)).

Where the watch folder sits in a project with an `OPEN.md`, offer to add each hit that needs follow-up there (`bayou:project add`, with the hit's key in `--source`), so it is not left only in a dated report.

## 5. Report

Lead with what needs action soon: a deadline within three weeks, a new application or public notice, a site going off the market. For each item give the source, its date, its key (AI, document id, project ID, docket) and the link. Then list the sources checked and their windows, and the sources not checked with the reason.

Word a negative as "no new item for <terms> in <source>, <window>", never "nothing is happening". Each source sees only what its agency has published: what a confidential negotiation is about (the `negotiations` source shows only that one exists, its code name and its date), applications not yet indexed in EDMS, and bonds an issuer has not sent to the SBC are all invisible here.

Skills research and draft only. This one doesn't contact anyone or file anything.

## Adding a source

A source is a Python module in `scripts/adapters/` (or a namespace with the same attributes, as the four LED sources in `adapters/led.py` are), registered in `adapters/__init__.py`. The core (`watch.py`) owns the state, the diff and the report; an adapter only fetches.

```python
NAME = "edms"                 # source name used on the command line and in watch.json
NEEDS = ("ais",)              # config keys; the source runs when any of them is non-empty
COMPLETE = False              # True if one fetch returns everything the source holds for this config
REPLAYABLE = True             # True if the source honours `until` (a past window can be re-read)
INPUTS = ("ais",)             # config keys whose change alters what fetch returns (drives rebaselining)
SUMMARY = "one line for `watch.py sources`"

def fetch(cfg, since, until):
    """cfg: the watch.json dict. since, until: datetime.date.
    Return {"items": [...], "checked": ["what was read"], "gaps": ["what wasn't"],
            "context": ["optional lines shown on a first run"]}.
    Raise an exception (any type) when the source can't be read at all: the core keeps the
    last snapshot and reports the source as not checked."""
```

Each item is a dict:

| Field | Required | Meaning |
|---|---|---|
| `key` | yes | Stable id within the source (document id, AI, project ID, docket, URL). Never a row number. |
| `date` | yes | The source's own date for the item, `YYYY-MM-DD`, or `""` if it publishes none. |
| `title` | yes | One line a person can read. |
| `url` | yes | A public page that shows the item, not a sign-in page. |
| `track` | yes | Dict of the fields whose change is worth reporting (status, caption, par, file list hash). The core compares it with the last run. |
| `fields` | no | Extra fields shown in the report and not compared. |
| `match` | no | Which term, parish or AI matched. |
| `flag` | no | Short reason the item deserves attention ("application", "public notice", "site unavailable"). |
| `deadline` | no | `{"date": "YYYY-MM-DD", "what": "..."}`. Collected into the deadlines section. |

Rules the core enforces, and an adapter must not work around (tests in `tests/test_watch.py`, run with `python3 -B -m unittest discover -s skills/campaign-watch/tests`):

1. **State lives in the watch folder**, never in the plugin. `watch.json` is written atomically and last, so a run that dies early reports its items again next time.
2. **First run of a source is a baseline.** Nothing is marked new; the report says how many items were baselined. `--replay` overrides this.
3. **A failed source keeps its snapshot** and is reported as not checked. Never return an empty item list for a source that could not be read.
4. **Deadlines persist in the snapshot.** A deadline stays in the report until it passes, even after a windowed source stops returning its item. A windowed source whose items keep changing after their date (the `itep` source) re-reads what it already tracks by key.
5. **"No longer listed" only for `COMPLETE` sources**, and only when the fetch reported no gaps. A windowed source's old items simply fall out of the window.
6. **Store only allowlisted fields.** Records from FastLane, EDMS and the AI list hold personal contact data, signatures or staff names. Copy the fields you need into `track` and `fields`; never store a raw record.
7. **Calling another skill's script** is preferred to reimplementing its parser: run it with `--json` through `adapters.common.run_json`, which maps exit code 3 (a size guard) to `GuardStop` and any other failure to an exception. A script with another guard code passes `guard_codes` and `guard_text` (`agendas.py` exits 2 for both its guard and argparse errors), and `with_stderr=True` returns the script's stderr for scripts that print gaps there. An adapter that reads several parishes or issuers catches each one's failure as a gap and raises only when none could be read.

Sources not built, and why: **eClerks land records** (the portal refuses automated searches; the user runs them, see `bayou:eclerks-land-index`) and **the text and deadlines of Corps notices** (`www.mvn.usace.army.mil` returns 403 to scripts; `usace-408-permits` reads them in a browser tab, so they can't run unattended). St. Charles Parish's Herald Guide legal notices are watched by `scp-civics:scp-watch`.

$ARGUMENTS
