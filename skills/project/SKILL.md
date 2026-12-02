---
name: project
description: Set up and keep a campaign's project folder in order. Gives every open question one home (OPEN.md, an append-only register of unknowns, questions for the agency, records to request, user actions and leads) and seeds it per decision track (rezoning, LDEQ air or water, coastal use permit, Corps, Class VI, bond financing, LPSC, federal NEPA, ITEP, corporate, pipeline) with what that kind of fight normally needs to find out and the skill that answers each item. The seeded register is the project's roadmap. Also scaffolds PROJECT.md, a project CLAUDE.md, a claim ledger, a chronology and a source manifest without overwriting anything. `next` ranks what to do by track clock and by how many items each one unblocks. `audit` is a read-only check of any project folder, old or new, for overdue milestones, a bloated or stale PROJECT.md, open questions stranded outside the register, backup copies, duplicate files and index files no root file links to. Use when starting a new campaign, when asked what to work on next, or to periodically check a project for drift.
argument-hint: init | next | audit | add | status  [project folder]
allowed-tools: Bash, Read, Write, Edit, Grep, Glob, AskUserQuestion
metadata:
  freshness-cadence: "evergreen"
---

# bayou:project: one home for every fact and every unknown

Campaign folders fail in a predictable way. A fact gets restated in five files and goes stale in
four of them. Open questions end up in nine places. PROJECT.md grows into a 60 KB log, and a
script can reset resolved work. Retrieval is not the problem: rg over the sibling `.txt` files
finds things. The fix is giving each fact and each unknown a single home, and keeping the summary
short.

**The contract is [`references/project-layout.md`](../../references/project-layout.md)** (at
`${CLAUDE_PLUGIN_ROOT}/references/project-layout.md`). Read it before any mode. This skill
scaffolds that layout, checks folders against it, and ranks the open items. Other skills write into
the same layout.

Script: `skills/project/scripts/project.py` (stdlib only). Seed bank:
`skills/project/references/seed-questions.csv`.

```bash
PJ="python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/project/scripts/project.py"
$PJ types                                   # track types with seed questions
$PJ init <root> --id ID --name NAME --track ID:TYPE[:DECISION[:DECISION_MAKER[:CLOCK]]] ...
$PJ seed <root> --track ID --type TYPE      # add a track's seed items later
$PJ add <root> --track T --kind K --question "..." --bears-on "..." --closes-with "..." [--depends-on O-003] [--source "..."]
$PJ set-status <root> O-012 resolved --evidence "what settled it" --answer "FACTS.md F-031"
$PJ next <root> [--json] [--limit 5]
$PJ audit <root> [--json] [--as-of YYYY-MM-DD]
$PJ summary <root>                          # the one line the SessionStart hook prints
```

The script refuses to write inside the plugin repository.

## Mode `init`: start a project

1. **Interview briefly.** Ask only what the documents in hand don't already say:
   - what decision or decisions are being fought, and who makes each;
   - the applicant, and the place (an address, a parcel, coordinates);
   - known identifiers: LDEQ AI, permit or activity numbers, CUP number, docket, ordinance or case
     number;
   - the next known date on each track, and whether it is confirmed.

   One project can have several tracks. A plant might have an air permit, a coastal use permit, a
   bond and an ITEP, each with its own clock.
2. **Pick track types** from `$PJ types`:

   | Type | Decision |
   |---|---|
   | `land-use` | rezoning, plan amendment, plat, variance |
   | `ldeq-air` | air permit, Title V, PSD |
   | `ldeq-water` | LPDES discharge, 401 certification |
   | `cup` | coastal use permit |
   | `usace` | Corps 404/10 or 408 |
   | `class-vi` | CO2 storage well |
   | `financing` | State Bond Commission, TEFRA hearing |
   | `lpsc` | Public Service Commission docket |
   | `federal-nepa` | FAA, NEPA review or waiver |
   | `itep` | industrial tax exemption |
   | `corporate` | buyers, partners, investors |
   | `pipeline` | FERC, PHMSA |

   Track IDs are short and lowercase (`air`, `cup`, `tefra`). `general` is always seeded: applicant,
   site, deadlines, community, flood, cultural resources, public money, conflicts, standing.
3. **Run `init`.** It creates whatever is missing:
   - PROJECT.md: frontmatter compatible with a portfolio overview, a `tracks:` list, and a short
     body;
   - CLAUDE.md: a stub with citation rules, the claim-ledger pointer, and the skills the tracks
     draw on;
   - FACTS.md, CHRONOLOGY.md, SOURCES.csv;
   - OPEN.md, seeded per track.

   **It never overwrites a file.** In an existing folder it adds only what is missing. If
   PROJECT.md already exists, the output includes a `tracks:` block for you to add to its
   frontmatter by hand, with the user's OK. If the project already keeps a claim ledger (such as
   `campaign/fact-base.md`), pass `--claim-ledger campaign/fact-base.md` so no second one is
   created.
4. **Prune the seeds with the user.** Seeds are prompts, not findings. Use `set-status` to defer
   rows that don't fit, with a one-line reason. Add the questions the documents already raise.
   Fill in each row's `bears-on` with the actual decision criteria once they are known: the code
   section, the permit condition.
5. **Fold in what's already known.** If the folder has existing notes, run `audit` and list its
   STRANDED-UNKNOWNS hits (open-question headings in other files). Offer to add each one to
   OPEN.md with `add --source "<file> §<heading>"`. Leave the original text in place unless the
   user says to replace it with a pointer.

## Mode `next`: what to do now

Run `$PJ next <root>`, then apply judgment to its ranking:

- The script scores each live item on its track's clock (nearer means higher), how many other
  items it unblocks through `depends-on`, whether its own dependencies are closed, records lead
  time, and whether `bears-on` is filled in.
- Check each track's clock before trusting the ranking. If a date is a deadline that starts when a
  decision issues, confirm it with `bayou:decision-clock`. If it is a comment period or hearing,
  confirm it with `bayou:la-comment-calendar` or the notice itself. A stale clock in PROJECT.md
  misranks everything on that track.
- Present 3 to 5 items. For each, give the skill or action that closes it (`closes-with`) and why
  it matters now. List `user` items separately: Claude never sends, calls, signs or pays.
- Writes nothing. When an item is then worked, record the outcome with `set-status` and put the
  finding in the claim ledger.

## Mode `audit`: check a folder (safe on any project)

`$PJ audit <root>` reads and reports. It never edits, moves or deletes anything, so it is safe to
run on old projects that predate this layout. Report the errors and warnings first, then summarize
the notes by code. Offer fixes and make none without the user's say-so.

| Code | What it means | Usual fix |
|---|---|---|
| `MILESTONE-OVERDUE` | An open milestone's date has passed | Close it (`state: completed`) or move the date |
| `REVIEW-DUE`, `NEVER-REVIEWED` | `next_review` passed, or never set | Review, then set `last_reviewed` |
| `PROJECT-LONG`, `MILESTONE-LONG` | The summary is turning into a log | Move narrative into topic files; leave links |
| `DATE-NOT-MILESTONE` | The PROJECT.md body names a future date that has no milestone | Add a milestone or a track clock |
| `PROJECT-LINK`, `MILESTONE-SOURCE` | A link doesn't resolve | Fix the path |
| `OPEN-*` | A register row is malformed (status, kind, answer, log, dangling depends-on) | Fix the row; keep the log |
| `STRANDED-UNKNOWNS` | An open-question heading outside OPEN.md | Offer to `add` it with `--source` |
| `HUB-UNLINKED` | An index or findings file no root file links to | Link it from PROJECT.md's trackers |
| `BACKUP-COPY`, `DUPLICATE` | `.bak`, `-backup` or `copy` files, or byte-identical files | Record the canonical one in SOURCES.csv; move extras to `_work/` |
| `LONG-FILE`, `ROOT-CLUTTER` | Files over 500 lines; many topic files at the root | Consider splitting by track |
| `OPEN-MISSING`, `NO-LEDGER` | The folder predates the layout | `init` adds what is missing |

What the audit cannot see: whether a fact stated in two files still agrees. It flags the
structure that lets drift happen: summaries that restate, unknowns outside the register, dates
outside milestones. Read flagged files before claiming that a fact is stale.

## Mode `add` / `status`: writing to the register

Other skills and ordinary work append to OPEN.md through the script, under the layout's rules:

- **Append only.** `add` takes the next free ID. Never renumber, reorder or regenerate the file.
  Never write a script that rebuilds it.
- **Evidence for every change.** `set-status` writes a dated log line, and `resolved` requires
  `--answer`.
- **Contradictions are new items, not overwrites.** If new evidence contradicts a resolved item or
  a ledger fact, add an `unknown` that quotes both values with their sources, and tell the user.
- **Kind decides where an item goes downstream.** Open `ask` items become questions to the agency
  in `bayou:public-comment` or `bayou:hearing-prep`. Open and blocked `unknown` items feed the
  comment's candor section. `records` items go to `bayou:la-public-records-request`, or a parish
  records skill where one exists. `user` items are only ever listed for the user.

## The SessionStart hook

The plugin ships `hooks/session-start.py`. When a session opens in a folder holding both
PROJECT.md and OPEN.md, it prints one line: open items, blocked items, items for the user, overdue
milestones and the next date. Everywhere else it is silent, including in this repository. It reads
two files and writes nothing.

## Not a knowledge graph, on purpose

Every row has a stable ID and typed links: track, depends-on, closes-with, answer. ENTITIES.md is
already an edge list. A graph can be derived from these files deterministically if a question ever
needs one, and the markdown stays the source of truth. For the current corpora (a few hundred
files each), an LLM-extracted graph would add uncitable inferred edges and do nothing about drift.
For navigating inside a single huge document, use its table of contents and `verification/`
sections instead.
