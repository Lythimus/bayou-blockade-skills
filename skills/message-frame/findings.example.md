# Private message findings (TEMPLATE)

Copy this file to `~/.claude/bayou-message-findings.md` and fill it in there. **The real file lives
outside this repo.** Keep word swaps from these findings in `~/.claude/bayou-message-swaps.csv`,
with the same columns as the skill's `swaps.csv` and tier `private`. `frame_check.py check` reads
that CSV automatically.

These are results you were shown but that aren't public, such as a coalition's message test or a
pollster's crosstabs. They steer word choice only:

- Never name the survey, its sponsor, its pollster or its numbers in anything that leaves your
  computer: posts, flyers, comments, press, the campaign site.
- Don't paste this file into a shared project folder.
- When the survey is published, move its findings into the skill's `frames.md` as `published`, with
  the citation, and delete them here.

---

## Survey

Name (for your own reference): <placeholder>
Who shared it with you, and any conditions on its use: <placeholder>
Fielded (dates), sample size, mode, geography: <placeholder>
Published yet? <no / yes: link>

## Findings

One per line: what was tested, what won, by how much, and among whom.

- <placeholder: "Naming <person> beat naming <company>: <figure>, strongest among <group>">
- <placeholder: "<phrase A> outperformed <phrase B>">

## Audiences where it held, or didn't

<placeholder>

## Example swaps row for ~/.claude/bayou-message-swaps.csv

```csv
id,avoid,prefer,audience,use_when,tier,evidence,checked,note
P001,<word to avoid>,<word that tested better>,<audience or all>,<when the ledger supports it>,private,<survey name>,<date shown>,Unpublished; never cite.
```
