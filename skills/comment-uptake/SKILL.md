---
name: comment-uptake
description: "Use to find out whether public comments changed a Louisiana permit: compares LDEQ's draft and final permit, ties each change to the response to comments and the comment behind it, and checks that promised changes were delivered. Also covers coastal use permits (CUPs), read by hand from OCM's decision documents in SONRIS."
argument-hint: --draft <ocr.txt> --final <ocr.txt> --response <ocr.txt> [--csv <out.csv>]
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill
metadata:
  freshness-cadence: "annual"
  freshness-watch: "layout of LDEQ permits (SPECIFIC REQUIREMENTS pages, numbered conditions, Group Members lines) and of its Public Comments Response Summary ('LDEQ Response to Comment No.' headings); how OCM files and words coastal use permit decisions in SONRIS"
---

# bayou:comment-uptake: did a comment change the permit?

LDEQ sometimes adds conditions because of public comments, and says so in its response to comments. This
skill finds those changes, proves each one with page numbers, and checks whether the final permit delivers
what the response promised.

It starts from LDEQ's own statements, not from shared wording: a comment asking for "parametric monitoring"
can produce a condition that says only "pH monitored by pH instrument once every four hours".

**Coastal use permit (a `P` number)?** Stop here and follow `references/coastal-use-permits.md` in this
skill's folder. The steps below and `uptake.py` are for LDEQ permits.

**A match is never proof of cause.** `uptake.py` proposes. You check every row on the page images, and only
LDEQ's own statement supports the words "because of the comment".

## Step 1: Get the documents

| Document | Where |
|---|---|
| Draft (proposed) permit that went to public notice | EDMS, often inside the public notice package with the application |
| Final permit | EDMS; the response and basis for decision may be bound into the same file |
| Response to comments, or LDEQ's letters answering commenters | EDMS, "Public Comments Response Summary" |
| Comments, and the applicant's own comments on the draft | EDMS; needed for Step 4 |

Find them with `bayou:ldeq-edms-search` and fetch them with `bayou:ldeq-edms-download`; tell the user the
download size first. Then:

- **Confirm the draft is the version that went to public notice.** A working draft sent to the applicant can
  differ from it. A package can also hold two copies of the conditions: keep one.
- **OCR with `bayou:document-ocr`.** The script needs its `=== PAGE n ===` lines. OCR draft and final with
  the same engine, or OCR differences show up as changes.
- If the draft is part of a longer file, cut the text down to the permit's pages.
- Text rendered before 2026-12-27 can have scrambled rows or sideways pages. Run `render-txt.py` again on
  the saved `results.json`; no new OCR is needed.

If LDEQ gave no written response, stop and say so: the script can list what changed, but not why.

## Step 2: Run it

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/comment-uptake/uptake.py" table \
  --draft draft.txt --final final.txt --response response.txt --csv uptake.csv
```

`conditions <file>` and `promises <file>` print what the script read from one document.

Read the output in this order:

1. **Conditions read, and numbers not read.** A `WARNING` means too few conditions were read to trust the
   comparison: render or OCR the text again, or do that permit by eye. Otherwise look up each missing number on the page image. If a permit
   shows 0 conditions, its format isn't the numbered one (LPDES permits, for example), and only promises and
   running text were compared.
2. **Changes that match a promise.** Candidates for Step 3.
3. **Promises with no matching condition.** The change may be in the running text (the script suggests a
   sentence), in a table, or missing. `CHECK DRAFT` means the draft already held most of the promise's
   terms: LDEQ writes "the permit has been modified to include" about changes made before the comment period.
   A comment shown as `17 or 18, footnote` means LDEQ announced the change in a footnote, which can sit
   under the next comment's heading; read the page to see which comment it belongs to.
4. **Rule changes, grouped.** Federal rule swaps (40 CFR 60 Subpart Kb to Kc) that would otherwise fill
   the table.
5. **Emission units in only one permit.** Units whose number appears in one file and nowhere in the other.
   OCR reads inventory tables badly, so a misread number shows up here too.
6. **Other changes.** Nobody promised these. Rows marked `reworded` are often OCR noise, so compare
   the images before reporting one.

The script doesn't compare emission-rate tables or general conditions. If a comment asked for a lower limit,
compare those pages yourself.

## Step 3: Check each row and fill two columns

Render the draft, final and response pages and read them. Read the whole response to that comment, not just
the matched sentence. Then set, in the CSV:

| `link` | When |
|---|---|
| `stated` | LDEQ says it made this change in response to this comment |
| `likely` | The change fits the response, but LDEQ doesn't tie the two together |
| `other cause` | The applicant asked for it, a rule changed, or the draft already had it |
| `unexplained` | A real change with nothing in the record saying why |

| `delivery` | When |
|---|---|
| `kept` | The final requires what the response promised |
| `weaker` | It leaves something out: a limit, a range, a frequency, a unit |
| `missing` | The final has no such requirement |

Compare the promise word by word for `delivery`. In one permit LDEQ promised to keep scrubber flow and pH
"within the appropriate ranges"; the final required readings every four hours but left the ranges to a later
administrative amendment. That is `weaker`, and worth a follow-up request.

## Step 4: Rule out other causes

Before calling a change `likely` or `unexplained`, read the applicant's comments on the draft, its emails with
the permit writer, and any EPA comments. Applicants ask for edits too.

## Step 5: Report

One row per confirmed change: what changed, draft page or "not in draft", final condition number and page,
LDEQ's sentence with its page, the comment number and EDMS document ID, link, delivery. Then list promises
not delivered, and changes with no explanation. Quote from the page image, never from OCR text.

- Say "LDEQ added this in response to Comment 9" only for `stated`. For `likely`, say "consistent with".
- Several commenters often share one comment number, so don't credit one person unless the response does.
- **Names:** LDEQ's footnotes name commenters. Leave private people out of anything published unless the
  person is the user or has agreed; organizations can be named.
- Give counts for this permit. Don't turn them into a rate for LDEQ.

Next: `bayou:public-comment --matrix` takes confirmed rows for "Changed after the comment period";
a `weaker` or `missing` promise can support an enforcement question, a records request or a comment on the
next permit action.

## How well it has been tested

Four LDEQ permits, labelled by hand from the documents before scoring (2026-12-27):

| Permit | Result |
|---|---|
| UBE C1, 1340-00390-00 (built on) | 11 of 11 conditions tied to the right comment |
| Cornerstone hydrogen cyanide, 3171-V1 (built on) | The one new sentence found, from a letter with no comment numbers |
| IMTT St. Rose, LA0075833 (built on) | Both promises flagged as possibly already in the draft |
| St. Charles Clean Fuels, 2520-00187-00 (held out) | First run: 1 of 2 stated changes linked; the other was listed without its link, and 2 sentences were wrongly read as promises. After fixes: 2 of 2 and none |

Three more permits (Air Products 0180-00231-00, Lake Charles Methanol II, ExxonMobil 2261-V8) were compared
after their changes had been checked by hand, and the script was then changed to fix what it got wrong. Air
Products: 8 of 9 proposed links go to the right comment. ExxonMobil: Comment 12 links to exactly the four
federal provisions LDEQ promised, but 32 of 263 final conditions weren't read and it still proposes wrong
links. Over 20 LDEQ responses, `promises` found 62 of 70 announced changes and flagged 4 of 431 other
comments. All of these are the documents it was fixed on, so expect worse on a new one.

Read the response's own change
language too: search it for "will add", "has been added", "has amended", "LDEQ agrees".

Tests: `python3 -m unittest discover -s tests` from the skill folder.
