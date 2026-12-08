---
metadata:
  freshness-cadence: "evergreen"
---

# Project layout

This file defines a bayou project folder: where things go, what each shared file is for, and the
rules that keep the files from drifting apart. Any skill that writes into a user's project reads it
first. `bayou:project init` sets the folder up. `bayou:project audit` checks a folder against this
file and reports problems without changing anything.

The layout exists to fix three failures seen across real campaigns:

- **Copies go stale.** A fact restated in five files drifts in four of them.
- **Unknowns get scattered.** Open questions sit in nine places, and nobody can list them all.
- **Resolved work gets reset.** One run of a regenerating script set about thirty resolved items
  back to open.

Retrieval is not the problem: rg over sibling `.txt` files finds things. The answer is to give each
fact and each unknown a single home. A database or a knowledge graph would not fix the drift.

## The project root

The **project root** is the folder that holds `PROJECT.md`. Where a skill says "the case folder",
`<case>/`, or "the campaign's files", it means this folder.

- Resolve output paths against the project root, not against the current directory. If no
  `PROJECT.md` exists in the current directory or any parent below `$HOME`, ask the user where the
  project is, or offer `bayou:project init`.
- Never write project files inside the plugin repository. Logs, watches and ledgers hold names,
  places and case terms.
- The root holds the shared files listed below, and little else. Topic work goes in folders named
  for the track or the topic: `cup/`, `drainage/`, `idb/`, `verification/`. Keep raw
  productions in their own folders too, such as `records/prr-543/`.

## Shared files at the root

| File | One home for | Written by |
|---|---|---|
| `PROJECT.md` | A short summary: status, tracks, dated milestones, links | the user, `bayou:project init` |
| `CLAUDE.md` | Rules for this project: citation units, OCR caveats, goals, which file is the claim ledger | the user, `init` (stub) |
| `OPEN.md` | Every open item: unknowns, questions for the agency, records to request, user actions, leads | any skill, append-only (rules below) |
| `FACTS.md`, or the ledger named in `CLAUDE.md` | Sourced claims, each with its record layer | the user, or skills on the user's say-so |
| `CHRONOLOGY.md` | Dated events with record citations | any skill, append-only |
| `SOURCES.csv` | The source manifest: which file is canonical and which to cite | `ldeq-edms-download`, OCR skills, the user |
| `ENTITIES.md` | Relationships: owns, controls, funds, lobbies, buys | `la-power-map`, `eclerks-land-index`, `parish-assessor-gis`, `financier-map` |
| `FINANCIERS.md` | Lenders, agents, ECAs, federal awards | `financier-map` |
| `COMMITMENTS.md` | Corporate human-rights and ESG commitments | `commitment-map` |
| `ISSUE-MATRIX.md`, `HANDOFF.md` | Issue preservation and the packet for counsel | `public-comment --matrix`, `--handoff` |

These folders keep their own internal formats: `verification/` (from `permit-analysis`),
`campaign-watch/`, `incidents/`, `memes/`, `stories/` (from `story-atlas`).

## PROJECT.md

PROJECT.md is a summary that someone can read in a minute. It links to details and does not repeat
them. Keep the body under about 80 lines. When a fact changes, change it in its home file. Then
check that PROJECT.md only links to that fact and doesn't state it.

Frontmatter (YAML):

```yaml
---
id: launch-site                     # lowercase letters, digits, hyphens
name: Launch site
status: active                      # active | waiting | paused | completed | abandoned | unclassified
priority: normal                    # high | normal | low
last_reviewed: 2026-11-24           # or null; change it only after actually reviewing the project
next_review: 2026-12-08             # or null
milestones:                         # dated items; open ones show up as due or overdue
  - date: 2026-12-16
    description: Comment deadline on the coastal use permit (earliest; confirm the publication date).
    state: open                     # open | completed
    source: cup/CUP-NOTES.md        # a local path that must resolve
tracks:                             # one per decision being fought; optional for one-track projects
  - id: cup
    type: cup                       # a seed type from `bayou:project` (project.py types)
    decision: Coastal use permit for the launch site
    decision_maker: Office of Coastal Management
    clock: 2026-12-16               # the next date that ends or opens something on this track, or null
---
```

Close a milestone as soon as it passes or is settled (`state: completed`). A milestone left open
after its date reads as overdue on every review, and real overdue items get lost among them.

Body headings: `## Purpose`, `## Current situation`, `## Next actions`, `## Blockers`,
`## Detailed trackers`. Next actions point to OPEN.md IDs (`O-012`), not to prose copies of them.

## OPEN.md: the register of unknowns

Everything not yet known or not yet done lives here, once. That includes research gaps, questions
to put to the agency, records to request, actions only the user can take, and leads to check. The
register doubles as the project's roadmap: `init` seeds it with what every track of this kind
normally needs to find out, and each row names what would close it.

Each item is a level-3 heading, followed by `key: value` bullets:

```markdown
### O-012 Does a pipeline servitude in the title chain still carry a live line under the rezoned area?
- track: rezoning
- kind: unknown
- status: blocked
- bears-on: rezoning criterion on infrastructure; public-safety argument
- closes-with: bayou:phmsa-npms-search; records: operator alignment sheets
- depends-on: O-004
- opened: 2026-11-01
- answer:
- log:
  - 2026-11-03 open → blocked: the public federal layer does not cover this product (FACTS.md F-031)
```

| Key | Values |
|---|---|
| `track` | A track `id` from PROJECT.md, or `general` |
| `kind` | `unknown` (research can answer it), `ask` (only the applicant or agency can answer it; it goes in a comment or a question list), `records` (a records request would answer it), `user` (only the user can do it: send, call, sign, attend), `lead` (an inference or tip to check before relying on it) |
| `status` | `open`, `lead`, `deferred` (parked on purpose), `blocked`, `resolved`, `superseded` |
| `bears-on` | The decision criterion, permit condition or argument it matters to. A row that bears on nothing is a candidate to defer. |
| `closes-with` | What would close it: `bayou:<skill>`, `records: <custodian or what>`, `ask: <whom>`, `user: <action>` |
| `depends-on` | Other O-IDs that must close first, comma-separated, or blank |
| `opened` | YYYY-MM-DD |
| `answer` | Blank until resolved. Then a link to where the answer now lives (a FACTS ID, a file and section, a page cite). |
| `log` | Dated sub-bullets, one per status change: `YYYY-MM-DD <old> → <new>: <evidence>` |

Group the items under `## <track>` headings, or keep them flat. The parser reads only the `###`
items.

**Rules.** These exist because a regenerating script once reset about thirty resolved items.

1. **Append only.** Add new items at the end with the next free ID. Never renumber, reorder, delete
   or regenerate the file. Use `project.py add` to append; it picks the next ID.
2. **Status changes need evidence.** Every change of `status` gets a dated `log` line that says
   what changed and where the evidence is. Use `project.py set-status`. A `resolved` item needs an
   `answer` link.
3. **Superseded stays visible.** When a later finding overturns an answer, mark the old item
   `superseded`, log which item or fact replaced it, and leave the old text in place. Readers need
   to see what was believed and why it changed.
4. **No silent overrides.** If new evidence contradicts a resolved item or a ledger fact, stop. Log
   the conflict as a new item (`kind: unknown`, both values quoted with sources) and tell the user.
   Do not overwrite either value.
5. **Kind matters downstream.** `ask` items feed a comment's questions to the agency. Open and
   blocked `unknown` items feed its candor section ("Limits of the present record"). `records`
   items feed `la-public-records-request` or a parish PRR skill. `user` items are never done by
   Claude.

Skills keep their own internal queues where they already have one. `permit-analysis` keeps
`verification/RESEARCH-TODO.md`. Instead of copying those items, OPEN.md links them with one item
per blocked group, for example `closes-with: verification/RESEARCH-TODO.md Q34`.

## The claim ledger: one home per fact

Each project has one claim ledger and names it in its CLAUDE.md ("Claim ledger:
`campaign/fact-base.md`"). New projects use `FACTS.md`. Other files cite the ledger (`FACTS.md
F-031`, or the ledger's section) and do not restate the fact. Drafts and public pieces may quote
the fact, but the ledger is the version that gets corrected.

Ledger entries are short: the claim, its source with a page or line cite, the date it was checked,
and its **record layer**:

| Layer | Meaning |
|---|---|
| `record` | In the decision-maker's record: the application, the agency's files, the noticed documents |
| `extra-record` | Our own evidence, not before the agency until we submit it |
| `third-party` | Someone else's claim: an ally's email, press, a consultant's summary |
| `unverified` | Machine text not yet checked: auto-captions, raw OCR, a visual reading of a map |
| `inference` | Our reasoning from other entries. Name the entries it rests on. |

A comment must never present `extra-record` material as if it were in the agency's record, and
never present `third-party`, `unverified` or `inference` entries as findings.

When two sources disagree, record both values side by side, each with its source, and open an
OPEN.md item. Do not pick one silently. Add a `public:` note where public use is restricted, for
example "internal only" or "say 'next door', not 'this site'".

## SOURCES.csv: the source manifest

One row per source document:

```
file,canonical,cite_as,text,variants,retrieved,url,layer,sensitive,note
```

- `canonical`: `yes` for the file to cite, or the path of the canonical file if this row is a
  duplicate.
- `cite_as`: how to cite it (EDMS doc number, Bates range, "PDF page").
- `text`: the text file to search (`.txt`, `.azure.txt`) and how good it is.
- `variants`: other OCR or text versions, and why they exist.
- `sensitive`: `yes` for burial or cultural-site locations, personal information, or embargoed
  material.

This answers "which version do I cite" in one place, so OCR variants and duplicates stop competing.

## CHRONOLOGY.md

```markdown
| Date | Event | Record | Track |
|---|---|---|---|
| 2026-11-09 | Coastal use permit application received | SONRIS dID 12345678 p.1 | cup |
```

Append rows; keep them in date order. The handoff packet's timeline, a comment's procedural
history and the "what did the agency know when" question all draw on this one table.

## Working files and versions

- **Bulk and working files** (OCR scratch, logs, model checkpoints, multi-GB downloads) go under
  `_work/` or another folder that CLAUDE.md names as working space. That keeps them out of the
  folders people read.
- **Draft versions:** `<slug>-v1.md`, `<slug>-v2.md`, each opening with a status line (`Status:
  draft | sent YYYY-MM-DD | filed YYYY-MM-DD`). Do not make `.bak`, `-backup` or `.pre-*` copies.
  Write a new version instead.
- **Imported documents** (Google Docs, emails) keep a header naming where they came from and when.

## Provenance rules that already work

- Cite the PDF; search the `.txt`. Page markers in text files are `=== PAGE n ===`.
- Cite pages for documents with page numbers. Use `file.txt:line` only where no page structure
  exists, and say so.
- Before quoting a number, a lot designation, a name or a map value, check it against the page
  image. Settle contested OCR values with `bayou:ocr-verify` before writing that a value is blank,
  illegible or in conflict.
- Date checks inline: "(checked 2026-11-24)". Date the user's own statements too: "(user,
  2026-11-01)".
- When an answer was produced by a skill, record which skill, so a later reader can rerun it.
