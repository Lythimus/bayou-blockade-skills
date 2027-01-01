---
name: message-frame
description: "Use before an outreach push, when a draft reads flat, or when asked what words work with an audience in a fenceline fight: message box, frames by audience, word swaps and rebuttals to the applicant's lines."
argument-hint: "box | frames [--audience <list>] | check <draft> [--swaps <csv>] | abtest --a <yes/n> --b <yes/n> | lint"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill
metadata:
  freshness-cadence: "annual"
  freshness-watch: "Items still marked lead in frames.md (E-02 detail, E-03 Annenberg/Change, E-05 later counts, E-11, E-13 figure, E-15, E-16, E-18 LPSC vote, E-19 WE ACT, E-23, E-25 Republican figure, E-26, E-27, E-29 full article): open each and promote or drop; new data center polls (Heatmap Pro, Pew, UVA monitor, CAP/Blue Rose, Rainey Center, FDU, Consumer Reports); whether the Save Our State Alliance survey has been published (then it moves from the private file to frames.md)"
  freshness-review-by: "2027-03-01"
---

# bayou:message-frame: the words that move each audience

Research gives a campaign its facts. This skill decides how each audience hears them. "The
facility's emissions disproportionately impact fenceline communities" and "Killona's kids breathe
the most of it" can both be true. Only one of them makes a neighbor care.

**Framing changes the words, never the facts.** Every claim a frame carries comes from the
project's claim ledger (`FACTS.md`, or the ledger named in the project's `CLAUDE.md`; see
`${CLAUDE_PLUGIN_ROOT}/references/project-layout.md`). If the ledger can't back "Zuckerberg's",
the frame doesn't say it.

Bundled:
- `frames.md`: frame menu by audience, villain rules, rebuttal map, and the published evidence with
  each item's status (read at source, or lead)
- `swaps.csv`: the shipped word-swap table, every row tied to evidence
- `findings.example.md`: placeholder template for the private findings file (Step 1)
- `templates/message-box.md`: the output skeleton
- `frame_check.py`: `check`, `abtest`, `lint` (stdlib only)
- `tests/test_frame_check.py`: offline tests (`python3 -B -m unittest discover -s tests`)

## Step 1: Gather the evidence, in tiers

Every swap and frame says where its support comes from. There are four tiers, and they don't mix:

| Tier | What it is | Where it lives | May be cited in public? |
|---|---|---|---|
| `published` | Polling or research read at its source in a session, with pollster, sample and dates | `frames.md`, `swaps.csv` | Yes, with the citation |
| `lead` | Published, but seen only in a summary or press report, or its site refused automated reading | `frames.md`, `swaps.csv` | No. Use it to choose words, then read the source before quoting a number |
| `private` | Unpublished survey results the user was shown, such as a coalition's message test | `~/.claude/bayou-message-findings.md` and `~/.claude/bayou-message-swaps.csv`, outside the repo | **Never.** It steers word choice only. Don't name the survey, its sponsor or its numbers in anything that leaves the user's computer |
| `field` | The campaign's own test results (Step 6) | `<project>/messaging/TESTS.md` | Yes, as "in our test", with the counts |

The private files follow the pattern of `~/.claude/bayou-profile.md`. Copy `findings.example.md`
to `~/.claude/bayou-message-findings.md` and fill it in there. The real files never go in the
plugin folder, and `.gitignore` backstops both names. If the user pastes private findings into the
conversation, offer to write them to those paths, and keep them out of the project folder if that
folder is shared.

When a private finding is published, move it into `frames.md` as `published` with its citation
and delete it from the private file.

## Step 2: Write the message box

Copy `templates/message-box.md` to `<project root>/messaging/FRAMES.md`. Fill in the four
quadrants from the ledger:

- **Us on us:** who we are and what we want, in one sentence a neighbor would say.
- **Us on them:** what the applicant, the utility or the deciding body is doing, and to whom.
- **Them on us:** what they'll say about the campaign ("outside agitators", "anti-jobs").
- **Them on them:** their best case (jobs, tax base, progress, "already approved").

The bottom two quadrants are the ones campaigns skip. Fill them from the applicant's own words:
its press releases (`bayou:web-history` keeps old versions), hearing statements
(`bayou:meeting-clips`, `bayou:hearing-prep --debrief`) and LED announcements
(`bayou:led-project-signals`).

## Step 3: A frame per audience

Seven rules hold for any environmental-justice fight. The evidence is in `frames.md`, E-19 to E-30:

1. **Lead with health and children** (E-20, E-23). "Our kids breathe this" beats "the planet" or
   "the environment". Never borrow the other side's national-security or energy-dominance frame.
2. **Plain words, specific places** (E-19). Most people don't know "environmental justice",
   "cumulative impacts" or "fenceline". They support the idea when told plainly with an example:
   "Killona families live 1,400 feet from the flare."
3. **Show how it gets to people** (E-21): the plume crosses this school at this wind, the
   discharge reaches this bayou.
4. **Every alarm ends with one dated action** (E-24). Fear without a way to act makes people tune
   out. One action, done once: comment by Friday, come Tuesday at 6.
5. **Name who is responsible, and ask for accountability** (E-25, villain rules below).
6. **Choose how to raise race by audience and goal** (E-22; the evidence is mixed). Naming a racial
   disparity directly teaches people it exists. Leading with it can lower support among people who
   resist the idea. For mixed persuadable audiences, open with shared stakes and class, then name
   the disparity with its numbers. With a community telling its own history, its history leads.
7. **Neighbors over institutions** (E-15, E-16, E-26). Local, unofficial messengers, and norms
   that are personal and positive ("200 of your neighbors"), never "nobody came last time".

**Face to face, trade stories before arguments** (E-28). In the one field experiment that took the stories out, arguments
alone did nothing measurable. For a door or phone script: ask what they think, ask about a time it touched them or their
family, tell one true story of your own, don't correct or judge, ask what they make of it, and only then give the fact and
the dated ask. The effect is small, was measured on other issues, and was measured in surveys, not turnout. Test it (Step
6) before building a canvass on it. The canvasser's story is their own and true; never hand out a script of someone
else's.

Then start from `${CLAUDE_PLUGIN_ROOT}/skills/nextdoor-campaign/archetypes.md` and the frame menu in
`frames.md`. For each audience the campaign actually needs, fill in one row:

| Audience | Value | Who is responsible | Concrete harm | Ask | Messenger |
|---|---|---|---|---|---|

- **Value.** Fairness, property rights, family health, local control, honesty, stewardship. One
  per audience.
- **Who is responsible.** Name a person or a body that made a choice. Follow the villain rules in
  `frames.md`: public figures and decision-makers only, on facts from the ledger, never a private
  resident or a line employee.
- **Concrete harm.** A dollar amount, a distance, a number of hours without power, a named bayou.
  Pull it from `bayou:ratepayer-impact`, `bayou:grid-reliability`,
  `bayou:itep-lookup`, `bayou:household-exposure` or `bayou:la-fisheries`.
- **Ask.** One action with a date: comment by, attend on, call before.
- **Messenger.** Who this audience trusts: a pastor, a hunting club officer, a retired lineman, a
  small business owner. That person speaks for themselves. The campaign never writes in their name
  without their sign-off.

## Step 4: Swap the words

Run the checker on every draft before it goes to `nextdoor-campaign`, `ej-meme`, `press-kit` or
`campaign-site`:

```bash
F=${CLAUDE_PLUGIN_ROOT}/skills/message-frame/frame_check.py
python3 -I $F check messaging/draft-post-3.md                     # shipped swaps + private swaps if present
python3 -I $F check messaging/draft-post-3.md --audience homeowner
python3 -I $F check draft.md --swaps campaign-swaps.csv           # add a project-specific table
```

The checker reads `swaps.csv`, then `~/.claude/bayou-message-swaps.csv` if it exists, then each
`--swaps` file. For each match it prints the line, the suggested wording, the audience and the
evidence tier. A `private` match comes with a reminder not to cite its source. A swap is a
suggestion. Apply it only where the ledger supports the stronger wording.

## Step 5: Prepare the rebuttals

For each line in the "them on them" quadrant, `frames.md` maps it to the skill that answers it with
a record. "Jobs" is answered with `itep-lookup` (jobs promised against jobs reported). "Tax base" is
answered with `itep-lookup` (the exemption's value). "Reliable power" is answered with
`grid-reliability`. Write each rebuttal as one sentence with one number and its source. A rebuttal
without a record goes on the project's `OPEN.md` (`bayou:project add`), not into a post.

## Step 6: Test cheaply, and read the result honestly

Two versions, one change, sent to comparable people at the same time:

- **Email:** two subject lines on a split of the list (`bayou:kit-dissemination`, draft only).
  Count opens or clicks.
- **Doors:** two opening lines, alternated door by door on the same streets. Count signatures or
  pledge cards.
- **Feeds:** two memes or two post openings a few days apart. This is the weakest test, because
  days and feeds differ.

Then read it out:

```bash
python3 -I $F abtest --a 34/500 --b 51/500 --label-a "rate hike" --label-b "Zuckerberg's bill"
```

It prints both rates, the difference with a 95% interval, and a verdict:
- **real difference:** the interval excludes zero;
- **can't tell:** the interval includes zero;
- **too small to read:** fewer than 100 people or fewer than 10 responses in a version.

Record every test in `<project>/messaging/TESTS.md` with the date, the two versions, the counts
and the verdict, including tests that showed nothing. A swap that wins a test can go in a
project `--swaps` file as tier `field`.

## Step 7: Hand off

- Social posts, memes, flyers and the website use `FRAMES.md` as their vocabulary.
- **Formal comments to an agency don't.** LDEQ, the Corps and the LPSC weigh the record, not a
  villain. `bayou:public-comment` keeps its own register. A comment may name the applicant's parent
  company where that matters legally, never as a framing device.
- Spoken testimony at a hearing sits in between: `bayou:hearing-prep` may borrow a frame's harm and
  ask, but every claim must still match the ledger.

## Guardrails

- No claim leaves the ledger, however well it tests.
- No fake grassroots: never draft posts, letters or reviews to appear to come from people who
  didn't write or approve them.
- No targeting meant to discourage anyone from commenting, voting or attending.
- Naming a public figure is fine where the record ties them to the decision (a company's CEO and
  controlling shareholder, a utility's executives, an elected official's vote). Never name or
  picture a private person, a line worker or a resident who spoke on the other side.
- Translations carry the same frame and the same numbers (`${CLAUDE_PLUGIN_ROOT}/references/translation.md`).
- Anything that asks people to go somewhere follows `${CLAUDE_PLUGIN_ROOT}/references/organizer-legal-risk.md`.
