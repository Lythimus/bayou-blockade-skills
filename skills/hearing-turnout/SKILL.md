---
name: hearing-turnout
description: "Use the day a permit public notice appears: drafts the hearing request, comment-extension request and notice-list request under the governing rule, checks parish languages for interpreters, and plans hearing turnout."
argument-hint: <public notice path or URL> [--parish <name> | --lat <lat> --lon <lon>] [--letters hearing,extension,notice-list] [--out <dir>]
allowed-tools: Bash, Read, Write, Glob, Grep, AskUserQuestion, Skill, WebFetch
metadata:
  freshness-cadence: "annual"
  freshness-watch: "LDEQ public-notice page; the hearing and extension rules cited per permit type; the full article behind the invitation-call figures (message-frame E-29), read only as an abstract"
  freshness-sources: "ACS 5-year | annual | 2020-2024 | 2026-12; La. R.S. (acts of each regular session) | session | 2026 RS | 2027-08-01"
---

# bayou:hearing-turnout — day-one letters and turnout

When a public notice appears, three things are cheap on day one and expensive later: asking for a
hearing, asking for more time, and getting on the lists that give earlier warning next time. This
skill drafts those letters, checks which languages the notice should be in, and plans who to bring to
the hearing.

**It drafts. It never sends, never fills in an agency form, and never posts anything.** The user sends
each letter under their own name.

Bundled:
- `templates/hearing-request.md`, `templates/extension-request.md`, `templates/notice-list-request.md`
- `turnout.py languages`: language spoken at home, parish and tracts (ACS C16001)
- `tests/test_turnout.py`: offline tests (`python3 -m unittest discover -s tests`)

Before drafting turnout material, read `${CLAUDE_PLUGIN_ROOT}/references/organizer-legal-risk.md`.
Its operating rules apply to everything this skill hands people: turnout copy names a meeting room,
never a gate or a road, and nothing invites anyone onto a site.

## Step 1: Read the notice and place the application in the basis table

From the notice, get: agency and program, applicant and facility, permit, application, AI or Corps file
number, the comment deadline, whether a hearing is already scheduled, and the notice's own statement of
how to request a hearing (Part 70 notices must carry one, LAC 33:III.531.A.3.b.vii).

Confirm the deadline. For LDEQ draft permits, check `bayou:la-comment-calendar`. A Corps notice states
its own comment period. Count days with `date`, never from memory. If the deadline has passed, stop and
say so. A late request is still worth sending only where the notice or rule allows it, and none in the
table below does.

Then pick **one** row. Each letter cites only its own row. Where the row is "no rule found", the letter
asks and never says "required", "entitled" or "shall".

| Row | Applies to | Hearing | Extension | Source (verified 2026-11-20) |
|---|---|---|---|---|
| L1 | LDEQ: new permit or major modification under R.S. 30:2018(A): major air source, hazardous waste TSD, solid waste disposal, major water discharge. Not (E)'s exemptions: minor sources, minor modifications, renewals without major changes | **On request:** "may, and if requested shall conduct a public hearing on the environmental assessment statement in the parish" (2018(C)). No showing in the statute; add reasons anyway, because LDEQ practice under (C) wasn't found | Under L2–L4's rule for the permit type, else ask | `louisiana-hooks.md`, R.S. 30:2018 |
| L2 | LDEQ LPDES (water discharge) | Request in writing during the comment period stating "the nature of the issues" (LAC 33:IX.3115.A); held on "a significant degree of public interest" (3117.A.1). Argue the showing with numbers | "Shall be granted" to the extent the need is shown (IX.3119, 3121.A.4). A hearing extends the period to its close (3117.B) | `louisiana-hooks.md`, LAC bullet |
| L3 | LDEQ solid waste | Request within 30 days of the draft decision's web publication, with name, affiliation and comments (LAC 33:VII.513). Denied in writing if no "genuine and pertinent issues" | No rule found: ask | same |
| L4 | LDEQ Part 70 or PSD air | Follow the request procedure the notice states (III.531.A.3.b.vii). PSD carries an opportunity for a hearing (III.509.Q.2.e) | No rule found: ask | same |
| C1 | Corps, Section 404/10 | Request in writing within the comment period, reasons "with particularity"; "shall be granted" unless insubstantial; denial in writing; "in case of doubt, a public hearing shall be held" (33 C.F.R. 327.4(b)–(c)) | "Up to an additional 30 days if warranted", on four factors (325.2(d)(2)) | `federal-hooks.md`, Corps section |
| — | LDEQ hazardous waste program rules (LAC 33:V), OCM coastal use permits (LAC 43:I), Office of Conservation, FERC | Not read for this skill. Follow the notice; ask, don't claim | Ask | none |
| — | Parish P&Z, council, board of adjustment | Hearings are set by charter or ordinance and noticed already. A deferral request is a comment: use `bayou:public-comment` (land-use posture) and, in St. Charles, `scp-civics:scp-case-check` | — | — |
| — | Bond, TEFRA, Bond Commission | Use `bayou:public-comment` (financing posture) | — | — |
| — | Getting a parish or town body on record about a state or federal permit | A resolution asking the agency for a hearing or delay: `bayou:model-resolution` | — | — |

If the program can't be told from the notice, ask the user. Don't guess a row: L1 and "no rule found"
produce opposite letters.

## Step 2: Check languages

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/hearing-turnout/turnout.py languages --lat <lat> --lon <lon>
python3 ${CLAUDE_PLUGIN_ROOT}/skills/hearing-turnout/turnout.py languages --parish "St. Charles" --json
```

It prints every language group's speakers and those who speak English less than "very well", with
margins of error, for the parish and the facility's tract, and flags groups over the plugin's
**planning heuristic** (100 or more in the parish with a reliable estimate, or 3% of a tract's
population 5+). The heuristic is the plugin's, chosen so a cheap translation isn't skipped. It isn't a
legal threshold, and the letter never presents it as one. `--min-count` and `--min-share` change it.
Exit 2 means the Census source failed; say so, and don't report "no languages".

Read the printed limits before using a number. The ones that change decisions in Louisiana:
- French, Haitian Creole and Cajun French are one line. Most Louisiana French speakers report speaking
  English "very well", so a low count there doesn't mean nobody wants French.
- "Other Asian and Pacific Island" hides Khmer, Lao and others. A Plaquemines tract can be flagged on
  that line alone.
- Tract figures carry wide margins. Quote the parish figure with its margin in a letter; use tracts
  only to decide where flyers go.

For each flagged language, the hearing request may ask for a translated notice and an interpreter.
That paragraph is a request: whether a federal or state rule obliges the agency to provide one is
unsettled after the 2025 federal changes and wasn't researched here. Ask the user whether they know a
fluent volunteer for the outreach pieces. Translation of flyers and posts is `bayou:press-kit
--translate` (see `${CLAUDE_PLUGIN_ROOT}/references/translation.md`). Agency letters stay in English.

## Step 3: Draft the letters

Ask which letters the user wants if `--letters` wasn't given. The default is all three on a first
notice for a facility.

- **Hearing request** (`templates/hearing-request.md`): keep only the row's basis paragraph. List two
  to four issues, each a material matter tied to a page of the notice or application, and say why
  written comment won't settle it. Under C1 and L2 the reasons do the legal work, so a request without
  them invites a denial. Ask to be notified of the hearing and of the decision.
- **Extension request** (`templates/extension-request.md`): keep the box at the top. It tells the user
  that **a request is not an extension; file on the noticed date.** Ask for a specific date. Under C1,
  that date is no more than 30 days past the original. State the need with specifics: documents
  missing from EDMS, a holiday inside the period, shift workers, limited-English households with the
  count.
- **Notice-list request** (`templates/notice-list-request.md`): the LDEQ email-list sign-up plus a
  letter under R.S. 30:2022(A) for application-stage notice. The email list sends draft-stage public
  notices. The letter brings notice within 30 days of LDEQ receiving an application, and only on
  written request by a parish resident or a 25-member parish group. LDEQ's failure to send it doesn't
  void a permit (2022(A)(2)), so it is early warning only.

Sender details stay as placeholders unless the user supplies them. Don't read
`~/.claude/bayou-profile.md` for a letter's return address. Confirm each agency address on the agency's
own page on the day of drafting, or leave a bracketed placeholder and say so.

Write each to `<out>/<slug>-<letter>-<YYYY-MM-DD>.md` (default: `notes/` under the project root if present, else the project root, the folder that holds
`PROJECT.md`, else the current directory; [project layout](../../references/project-layout.md)).

## Step 4: Turnout plan

Write `<slug>-turnout.md` with:

1. **Who speaks first.** At an LDEQ permit hearing, after the applicant's presentation of up to 30
   minutes, the presiding officer gives the first hour to residents within two miles of the facility,
   then to people who work within two miles (R.S. 30:2017(B)). Recruit those people by name, and have
   them sign up to speak as soon as the sign-up opens. To see who is within two miles, use
   `bayou:geo-distance` or `bayou:parish-assessor-gis`. For walk sheets and mailing lists of the homes
   within that distance, use `bayou:canvass-lists`; don't build one here.
2. **What to ask for.** The same ask as the hearing request and the campaign page, in one sentence.
   `bayou:hearing-prep --oral` turns a filed comment into a three-minute version.
3. **Logistics.** Date, time and room from the agency's own notice, never inferred. Transport, child
   care and interpretation needs. The recording rule: public meetings may be recorded (R.S. 42:23(A))
   under the body's decorum standards.
4. **Reach.** Which flagged tracts get flyers and in which languages; which churches, schools and
   groups to ask. Draft the pieces with `bayou:press-kit` (flyer, door hanger, church bulletin, radio,
   event post, press release, media advisory) and the post series with `bayou:nextdoor-campaign`. If
   the campaign has a page built with `bayou:campaign-site`, its `action` block is the one source for
   date, time, place and ask. Update it first, then draft from it. To choose channels and budget
   (doors, text, route mail, signs, the paper, paid social, a petition) and recruit earlier commenters, read
   `${CLAUDE_PLUGIN_ROOT}/references/outreach-channels.md`.
5. **Personal invitations.** After the notice and flyers go out, have volunteers phone or visit the people from item 1
   and anyone who already signed, commented or joined, and ask each one to come. The evidence is
   thin, so plan it as worth trying, not as a forecast. In the one experiment found on invitation calls to a civic meeting,
   8.3% of 108 people called came, against 4.7% of 169 not called: about 9 people against 8, too few to rule out chance.
   Door-knocking for a UK citizens' assembly added 0.83 points to sign-ups. Both are in
   `${CLAUDE_PLUGIN_ROOT}/skills/message-frame/frames.md` (E-29, E-30). Expect most people called not to come, so
   call many. Keep a count of who was called and who came: that is the campaign's own test
   (`bayou:message-frame` Step 6). Volunteers dial by hand, no robocalls or autodialed texts, and drop anyone who asks.

## Step 5: Hand back

Report the files, the row chosen and why, the comment deadline with its computed weekday, where and how
to send each letter (and whether each address was confirmed today), and the language flags with their
margins. Stop there. Sending is the user's.

## Limits

- Not legal advice. The basis table is a snapshot of the sources named in it. If a rule's text has
  changed, the text wins; correct the table and the hooks file.
- How LDEQ handles a bare request under 2018(C) wasn't found in any decision or guidance. Until it is,
  every L1 letter carries reasons too.
- The language check is a Census estimate of who speaks a language at home. It doesn't count who reads
  it, and it misses recent arrivals. Ask people locally.

$ARGUMENTS
