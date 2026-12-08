---
name: model-resolution
description: Draft (never send or file) a non-binding resolution for a Louisiana parish council, police jury, municipal council or school board on a project, permit or bill — whereas clauses tied to the campaign's sourced facts, resolved clauses from a menu of things a local body can actually do (state a position, ask the agency to deny, delay or hold a parish hearing, oppose expropriation, back a bill, form a task force or study), a letter asking a member to sponsor it and a transmittal cover — plus how to get it on the agenda under the Open Meetings Law (24-hour agenda rule, unanimous vote to add a late item, comment before every vote; school boards before each item). Keeps a tracker of bodies that have taken one up (`resolutions.py`: init, add, set, list, render, check), seeded with Louisiana carbon-storage resolutions, primary-sourced rows marked apart from press-only ones. Binding bans and moratoria are not drafted: Livingston Parish's was enjoined as preempted and Allen Parish rescinded its ordinance after a federal suit. Use when a campaign wants a parish or town body on record, or to see who has passed one.
argument-hint: "draft <parish> <body> [--topic ccs] | sponsor-ask | track <add|set|list|render|check> [--file <csv>]"
allowed-tools: Bash, Read, Write, Glob, Grep, AskUserQuestion, Skill, WebFetch
metadata:
  freshness-cadence: "annual"
  freshness-watch: "R.S. 42:14(D), 42:15 and 42:19(A)(1)(b) (agenda, late items, comment); R.S. 30:1104(C) parish hearing; local-option bills each session (none enacted through 2026 RS); new rulings on parish CCS ordinances; press-only seed rows awaiting minutes"
  freshness-sources: "La. R.S. Title 42 and Title 30 (acts of each regular session) | session | 2026 RS (42:15 as amended by Acts 2026 No. 867) | 2027-08-01"
  freshness-verified: "2026-12-07"
---

# bayou:model-resolution — a resolution a local body can pass, and who has passed one

A parish or town body going on record moves legislators and agencies in a way one more comment
does not. In the 2023–25 carbon-storage fights it was the main local vehicle. This skill drafts that
resolution, the letter asking a member to carry it, and a cover for sending the adopted copy, then
tracks every body that has taken one up.

**It drafts. It never sends, files, posts or fills in a form.** A resolution is introduced by a member
of the body, never by the campaign, and the user sends every letter under their own name.

Bundled:
- `templates/resolution.md`: the resolution, with body-type headers and the clause menu
- `templates/sponsor-ask.md`: the letter asking a member to introduce it
- `templates/transmittal.md`: the clerk's cover for sending the adopted copy to named officials
- `resolutions.py`: the tracker (stdlib only)
- `known.csv`: Louisiana resolutions and ordinances found so far, each with its source and source kind
- `tests/test_resolutions.py`: offline tests (`python3 -B -m unittest discover -s tests`)

## Step 0: Is a resolution the right tool?

A resolution states the body's position and asks others to act. It binds nobody. Draft one when the
body can't decide the matter itself and the campaign wants it on record before a state or federal
decision, a legislative session or a hearing. If the body decides the matter itself (a rezoning,
plat, variance, parish permit or bond consent), that's a comment on that decision: use
`bayou:public-comment` (land-use or financing posture).

### Why this skill drafts no ban, moratorium or setback

Louisiana parishes that tried binding measures against carbon storage lost them, and no local-option
law exists (verified 2026-12-07):

- **Livingston Parish.** Ordinance No. 22-49, adopted 10/13/2022, set a twelve-month moratorium on
  Class V wells and seismic surveys. *Air Products Blue Energy, LLC v. Livingston Parish Gov't*,
  No. 3:22-cv-00809 (M.D. La. Dec. 26, 2022) (Doc. 32), enjoined it. The court found the moratorium
  likely preempted. The state's underground injection program (R.S. 30:4.1, LAC 43 Parts XVII and
  XIX) occupies the field, and under La. Const. art. VI §9(B) local power never abridges the state's
  police power. The court followed *Vanguard Environmental v. Terrebonne Parish* (La. App. 1 Cir.
  2013) on disposal-well siting. Livingston has a home-rule charter. A police jury without one stands
  on weaker footing.
- **Allen Parish.** The jury adopted an ordinance on carbon-storage wells in May 2025. ExxonMobil sued
  in the Western District on 7/1/2025, No. 2:25-cv-00937, and the jury rescinded the ordinance in
  August 2025. This is from American Press reporting; the docket wasn't read.
- **Local option.** HB5 (all parishes) and HB6 (Rapides) were involuntarily deferred in House
  Natural Resources on 5/19/2026, and six 2025 bills died. Check the current session with
  `bayou:la-legislature`.

So the menu's resolved clauses state a position or ask. **None purports to regulate siting,
drilling, seismic work, injection or pipelines, or to direct enforcement.** That is the line the
Livingston court drew. A user who wants a binding measure needs counsel. Point them to the cases
above and draft nothing binding.

For the state of the Class VI program (permits issued, the 10/15/2025 executive-order pause), use
`bayou:la-class-vi`. Don't restate it here.

## Step 1: Pick the body and learn its route

Ask which body. Then get, from the body's own rules or its clerk:

| Question | Where the answer is |
|---|---|
| Who may introduce a resolution | The body's rules. Usually only a member, or the president. |
| Deadline to get an item on the agenda | The body's rules. St. Charles: `scp-civics:scp-government` (Rule 34). |
| Committee first, or straight to the floor | The body's rules. Police juries often route through a committee. |
| Meeting dates | The posted annual schedule (R.S. 42:19(A)(1)(a)). For seven parishes, `bayou:parish-council-agendas`. |
| Speaking rules (sign-up, time limits) | The body's rules or the agenda. |

The Open Meetings Law sets the floor for every body (text read 2026-12-07):

- **Agenda.** Notice with the agenda at least 24 hours before the meeting, excluding Saturdays,
  Sundays and legal holidays. The agenda "shall not be changed" inside that window, and each item
  is "described with reasonable specificity" (R.S. 42:19(A)(1)(b)(i), (ii)(aa)–(bb)).
- **A late item.** It needs "unanimous approval of the members present". The motion must identify
  the matter "with reasonable specificity, including the purpose for the addition", and public
  comment on that motion comes before the vote (42:19(A)(1)(b)(ii)(cc)). One member can block it, so
  plan for the posted agenda. Some minutes say late items are added "by 2/3rd vote". Rapides's
  12/8/2025 minutes use that wording even though its vote was 9–0. Check the roll call. If a late
  item went through without unanimity, raise it with the clerk and record it in the tracker note.
- **Comment before the vote.** Councils, police juries and town boards must allow comment "prior to
  action on an agenda item upon which a vote is to be taken" (42:14(D)). **School boards** must take
  comment before **each** agenda item, and a single period at the start of the meeting does not count
  (42:15(A), (C); Orleans Parish School Board is under (B)).

## Step 2: Draft the resolution

Read the project's `FACTS.md` (or the ledger `CLAUDE.md` names) per
`${CLAUDE_PLUGIN_ROOT}/references/project-layout.md`. Write the draft to `<project root>/resolution/`.

1. Copy `templates/resolution.md` and keep the header for the body type.
2. **Whereas clauses.** Keep three to six. Each states one fact the body's members can check, and
   each fact comes from the ledger with its source. No fact goes in that isn't in the ledger. Facts
   that land in this setting:
   - what the project is and where;
   - what permit is pending and before whom, with its comment deadline (from `bayou:la-comment-calendar`);
   - the nearest homes, schools and water wells (from `bayou:parish-assessor-gis` or `bayou:household-exposure`);
   - the operator's compliance record (from `bayou:violation-ledger` or `bayou:epa-echo-search`);
   - what residents asked the body for.

   Rapides balanced a duty to protect health against a duty to support jobs before reaching its
   asks. A body split on the project will pass that framing when it won't pass a one-sided one.
3. **Resolved clauses.** Take only what the sponsor can carry from the menu in the template. Fewer
   clauses pass more often. Each clause names who receives the ask.
4. **Transmittal clause.** Always include one: the clerk sends certified copies to named officials.
   An adopted resolution nobody receives does nothing.
5. Check the draft against the out-of-bounds list in the template before handing it over.

**Backtest.** Rapides's adopted resolution of 12/8/2025 rebuilds from the template:
- Its four whereas clauses are the template's balanced pair, then the study the jury had ordered,
  then residents' concerns.
- Its two resolved clauses are R5 and R6.
- Its companion task-force motion is R7.

`tests/test_resolutions.py` checks that those menu items keep the Rapides precedent. If a user's model resolution from another
parish has a clause the menu lacks, add it to the menu with that parish as its precedent.

## Step 3: Ask a member to carry it

Use `templates/sponsor-ask.md`. Ask the member whose district holds the site first, then any member
who has spoken on it. The letter attaches the draft, gives the agenda deadline from Step 1 and offers
to bring speakers. It doesn't ask for a commitment on how the member will vote on the project.

Turnout for the meeting itself: `bayou:hearing-turnout` (turnout plan) and `bayou:press-kit`.

## Step 4: Track it

The tracker is one CSV in the project, `<project root>/resolution/resolutions.csv`, unless
`--file` names another. The script finds the root by walking up to `PROJECT.md`, and it refuses to write inside
the plugin.

```bash
R=${CLAUDE_PLUGIN_ROOT}/skills/model-resolution/resolutions.py
python3 -I $R init --seed                    # create, copying known.csv's rows in
python3 -I $R add --body "Rapides Parish Police Jury" --parish Rapides --body-type police_jury \
  --date 2025-12-08 --title "Resolution on Carbon Capture Operations" --position "expropriation;local_option" \
  --status passed --vote "unanimous" --source-url <url> --source-kind minutes --topic ccs
python3 -I $R set <id> --status agenda --note "on 1/12 agenda, item 9"
python3 -I $R list --parish Rapides --status passed
python3 -I $R render > resolution/TRACKER.md # models, then binding measures as cautions, then the rest
python3 -I $R check                          # exit 1 on errors
```

Columns: `id, body, parish, body_type, instrument, date, number, title, topic, position, status, vote,
source_url, source_kind, note`.

- `status` moves asked → sponsor → agenda → committee → passed / failed / tabled / withdrawn. After
  passed it can become rescinded or enjoined.
- `instrument` is resolution, ordinance or moratorium. Binding instruments never appear as models.
- `source_kind` is minutes, legal_notice (minutes published in the journal), certified_copy, agenda,
  court_ruling, bill_text or press.
- `date` is YYYY-MM-DD, or YYYY-MM when only the month is known.

`check` exits 1 when:
- a status, body type, instrument or source kind isn't in the list;
- a date is malformed;
- an id is duplicated;
- a row that reached an outcome has no source.

It warns, without failing, when:
- an outcome rests only on press or a bill's recital;
- a passed row is a binding instrument;
- a passed resolution's source is only an agenda.

Read every warning before citing a row. "Grant Parish passed one" in a comment needs its minutes, not
a TV story.

The seed's rows say which are primary. To confirm a press row, fetch the body's minutes, which most
police juries publish in their official journal. Then
`set <id> --source-url <minutes url> --source-kind minutes`.

## Step 5: Find more

- `bayou:parish-council-agendas alerts <parish> --term "resolution.*(carbon|class vi|injection|pipeline)" --category custom`
  for the seven parishes it covers. Every body posts its agenda 24 hours ahead.
- Journal-published minutes: louisianapublicnotice.com search by body name.
- Bills: a local-option or preemption bill's recitals sometimes list resolutions. Grant Parish's
  12/11/2025 resolution was reported that way. Use `bayou:la-legislature`.

## Boundaries

- St. Charles Parish's agenda rules, sponsor rule and speaking rules are in `scp-civics:scp-government`.
- A comment on a decision the body itself makes: `bayou:public-comment`.
- Hearing and extension requests to the permitting agency: `bayou:hearing-turnout`.
- Bills: `bayou:la-legislature`.
