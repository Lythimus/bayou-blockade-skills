---
name: decision-maker-whip
description: "Use when a parish council, planning commission, ITEP or industrial board, LPSC or legislative committee vote is scheduled: each member's past votes, statements, election margin and district residents, a campaign-only read and who to work on first."
argument-hint: "import-legis <vote.json> --motion NAME --with-us Yea|Nay | margin <results.csv> | grid --members m.csv [--votes v.csv] [--statements s.csv] [--reach r.csv] [--needed N]"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "annual"
  freshness-watch: "la-legislature `vote --json` shape (motions, votes, member, vote); Secretary of State election results and registration statistics pages (manual); LPSC commissioner districts after redistricting; each parish council's district map"
---

# bayou:decision-maker-whip: count the votes before the vote

A campaign has a few weeks, a few dozen volunteers and a few hundred people willing to call or
show up. A whip count says where to put them: which members are already with you, which are gone,
and which two or three decide it. It also keeps the campaign honest about its odds.

**The count is the campaign's read, not a fact.** `la-legislature` and `scp-decisions` retrieve the
record and never predict a vote; this skill is where the campaign makes its own judgement from
that record, and it stays inside the campaign. Never publish a member's "lean", never tell a
member they are "persuadable", and never present a guess about a vote as a report of one
(`references/organizer-legal-risk.md` rule 5). What can go out in public is the record itself: how
the member voted, what they said, when, with the source.

Bundled:
- `whip.py`: `import-legis`, `margin`, `grid` (stdlib, reads saved files only)
- `templates/whip.md`: the output, `WHIP.md` (private to the campaign)
- `tests/test_whip.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

## Step 1: Who votes, and how many are needed

Name the body, the meeting and the item. List every voting member in `members.csv`:
`member,district,party,next_election,last_margin,source`. Count the votes needed: a majority of
the members unless the charter, statute or rules say otherwise (a two-thirds override, a
supermajority to amend, a quorum rule where absences decide it); pass `--needed` then, and cite the
rule. Members who will recuse (R.S. 42:1120; see `bayou:la-power-map`'s conflict screen) come off
the list.

| Body | Roster | Past votes |
|---|---|---|
| Legislative committee | `bayou:la-legislature` `members --json` or `vote MOI --roster-md` | `la-legislature vote MOI --json`, then `whip.py import-legis` |
| Parish council or commission | the parish's site; `bayou:parish-council-agendas` | minutes and matter histories (`parish-council-agendas`; for St. Charles, `scp-civics:scp-decisions` where installed) |
| LPSC | the commission's site | Business and Executive Session minutes and orders (`bayou:lpsc-dockets`) |
| Industrial or ITEP board | the board's agendas | minutes; `bayou:itep-lookup` for past approvals |

## Step 2: Related votes

Pick past votes that test the same question: the same project, the same kind of project, the same
incentive, the same local-control question. Record which way was the campaign's side for each.

For a legislative committee, import the vote page directly:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/la-legislature/legis.py" vote 1001071 --json > hb5.json
python3 "${CLAUDE_PLUGIN_ROOT}/skills/decision-maker-whip/whip.py" import-legis hb5.json \
  --motion "Defer Involuntary" --with-us Nay > votes.csv
```

For a council or LPSC vote, type rows into `votes.csv`: `member,date,item,vote,with_us,source`,
where `with_us` is `y`, `n`, or empty for absent and not voting. An absence is recorded, not counted
either way.

## Step 3: Public statements

`statements.csv`: `member,date,stance,quote,source`, stance `with`, `against` or `mixed`. Only
statements on the record: a meeting video or minutes, a news quote, the member's own post or
newsletter, a letter. Never a private conversation someone relayed, and never a guess from party
or donors. Contributions from the applicant (`bayou:la-power-map`) are context for the campaign;
they are not a stance and don't go in this file.

## Step 4: Electoral exposure

From the Secretary of State's results for the member's last race (by hand; the results site is
built for browsers), type `results.csv`: `race,candidate,votes,source`, and run
`whip.py margin results.csv` for the winner's share and margin. A race that went to a runoff needs
the runoff's numbers. Put the margin and the next election date into `members.csv`.

`reach.csv` (optional): `member,affected_voters,total_voters,source`. `affected_voters` is the
campaign's own count of affected households or supporters in the member's district, as a number
only (from `bayou:canvass-lists`' count summary, or the campaign's sign-up list); `total_voters` is
the district's registration from the Secretary of State's statistics. Never put a voter's name,
address or party in any file this skill reads or writes.

## Step 5: The grid

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/decision-maker-whip/whip.py" grid --members members.csv \
  --votes votes.csv --statements statements.csv --reach reach.csv --as-of 2026-12-14
```

How the read is made, shown in every row's "Why":

| Read | Rule |
|---|---|
| with us | a public statement with us, and no related vote against |
| against | a public statement against, and no related vote with us |
| leans with us / leans against | related votes and statements on balance (a statement counts as two votes) |
| persuadable | a record that balances out, or only mixed statements |
| no record | nothing related on the record, or only absences |

Electoral exposure lists a last margin under 10 points, an election within 18 months of `--as-of`,
and affected voters, flagged when they outnumber the last margin. The grid ends with the votes
still needed and the members to work on first: persuadable and no-record members, the most exposed
first.

Real run, 2026-12-14: the House Natural Resources and Environment vote of May 19, 2026 that
involuntarily deferred HB5 (local say over Class VI wells and CO2 pipelines), imported with
`--with-us Nay` on the deferral, matched all 16 voting members to the House roster and gave 6
leaning with a local-control campaign and 10 leaning against, 3 short of 9. One vote is a thin
record; that's what the "Why" column is for.

## Step 6: Plan and write it up

Fill `templates/whip.md` as `WHIP.md` in the project's private folder, not in anything shared. For
each target member, plan who asks (a constituent from their district, ideally one they know), what
they ask for (a vote, a deferral, a question on the record), and the frame that fits them
(`bayou:message-frame`). Turnout for the meeting goes to `bayou:hearing-turnout`. Put each meeting
or call to make on `OPEN.md` with `bayou:project add`. Re-run the grid after each meeting, and after
the vote, record how each member actually voted.

## Guardrails

- The lean column never leaves the campaign. Public materials cite votes and statements only.
- Work on a member only through their constituents, their record and the merits. Never offer
  anything of value for a vote: R.S. 14:118 makes "giving or offering to give, directly or
  indirectly, anything of apparent present or prospective value" to a public officer "with the
  intent to influence his conduct" public bribery (read 2026-12-14). No threats, and no contact at
  a member's home.
- Never put a voter's name, address or party into these files; counts only.
- Name no private person; members are public officials acting in office.
