---
metadata:
  freshness-cadence: "annual"
  freshness-watch: "LDEQ public-participation guidance (identifiers, decision-notice mailing address, hearing requests, submission channels); parish speaking rules; any agency rule that limits what it will consider"
---

# What residents should put in a comment: SAFE

Read this before writing anything that tells residents what to say: a campaign page's "What to
say" section and `comment.txt` (`bayou:campaign-site`), a flyer or event post that asks for comments
(`bayou:press-kit`), a Nextdoor post or email that asks people to write in. It is for people who
have never commented before. A filed comment written for the record is `bayou:public-comment`'s
job, not this one.

## The four parts

Keep it **SAFE**:

| | One idea | Sentence starter |
|---|---|---|
| **S: Say who you are** | Name, address, and how close you live to the site | "My name is ___. I live at ___, about ___ from ___." |
| **A: Ask** | What you want the decision-maker to do | "I ask you to ___." |
| **F: Facts** | What's wrong or missing in the record | "The [application / study / draft permit] ___." |
| **E: Experience** | How it touches your life, in your own words | "This matters to me because ___." |

How the parts are divided:
- **The campaign supplies F.** It is picked from a list on the page, and every item comes from the
  project's vetted fact base. Residents are not asked to research.
- **The resident supplies E.** It is the part nobody else can write, and the part an agency can't
  get from the applicant: the well, the street that floods, the smell, where the kids swim, what
  they fish. A resident's own dated observation ("the flare was going all night on June 3") belongs
  here, not under F.
- **S and A are fill-in blanks** the page and `comment.txt` already provide.

### Why this order

It's the order of `campaign-site`'s `comment.txt` template: who you are, then the ask, then the
record, then a sentence of your own.
- **The ask goes second** so a reader tallying letters sees the position at once. The email
  subject line carries it too.
- **The resident's own sentence goes last** because it's the easiest part to write, and a letter
  that ends on it still reads as complete.
- **At a microphone,** say the ask again at the end.

Don't reorder the letters per venue. The content under each letter changes; the letters don't.

## Why one comment matters

People don't write because they think one letter changes nothing. Give them one picture of why
it does, and keep the picture accurate.

**The file on the desk.** The decision-maker decides from the file in front of it. Right now that
file holds the applicant's paperwork. A comment puts what you know into it.
- **One comment counts.** It goes in the file and stays there. LDEQ forwards every comment to the
  permit writer, and mails each commenter its decision with how to read its response to the
  comments (LDEQ 101, Public Participation, 2021). If the decision goes to court, the court works
  mostly from that file. A concern that isn't in the file is hard to raise later.
- **Different comments add up; copies don't.** Fifty copies of one letter add one point to the
  file. Fifty neighbors with fifty different points add fifty. That's why each person picks a
  different F and writes their own E.
- **Say where the count itself matters, and don't promise more.** LDEQ grants a hearing on "the
  basis of the request" and whether there is "a significant degree of public interest" (same
  source). A parish council is elected and notices who showed up. Never say a crowd decides a
  permit.

**The inspection report (for E only).** The application is the blueprint. You live there. "You
know things the blueprints don't show: which way the smoke drifts, where the water stands after a
rain." Keep it figurative. Don't write "a building inspector is deciding," because for a parish
permit one literally is.

**Don't use a gate or gatekeeper picture.** "Step up to the gate" and "a crowd at the gate," from
a group named Bayou Blockade, read as an instruction to gather at a plant. Rule 4 of
[organizer-legal-risk](organizer-legal-risk.md) is that turnout copy names a meeting room, never a
gate or a road.

Don't tell people the agency "has to respond to you." LDEQ prepares one response to the
public comments for the whole permit, not a reply to each letter (same source). A parish body files and announces letters but doesn't answer
them. Say what the body actually does with a letter, from its own rules or staff.

## On the page

SAFE maps onto sections a campaign page already has:
- **S, A:** `action.ask` and the blanks in `comment.txt`.
- **F:** "What to say: pick one point," three to five plain-language points on the page, each from the fact base. Any further points go in a collapsed "More points" block so the visible list stays a menu a person can choose from.
- **E:** the bracketed slot in `comment.txt` and a prompt with examples ("where you live, how your
  street drains, what you fish").
- **Keep it SAFE:** the "don't say" list. Each item names a tempting overstatement and gives the
  accurate version.

Pair the letters with the starters everywhere. Acronyms don't survive translation: a translated
flyer under [translation.md](translation.md) carries the four sentence starters, not the letters.

## What changes by venue

### LDEQ permit (air, water, waste)
Per LDEQ's Public Participation presentation (LDEQ 101, 2021, still posted) and the public notices
that follow its form:
- **S:** a *complete mailing address*. LDEQ mails the final decision to people who commented, and
  its notices say "persons wishing to receive notice of the final permit action must include a
  complete mailing address." Give the facility's AI number and the permit or PER number from the
  notice.
- **A:** deny, or specific changes (an enforceable limit, fenceline monitoring). If no hearing is
  set and the resident wants one, the request goes in the comment, with the reason and who they
  speak for (themselves, a group). A public hearing is transcribed into the record; a public
  meeting is not.
- **F:** besides record facts, the questions Louisiana's public-trust duty makes LDEQ answer, in
  plain words: Did they avoid harm as far as they could? Do the benefits outweigh what we bear?
  Is there a safer place or a safer way? (These come from *Save Ourselves v. Louisiana
  Environmental Control Commission*, 452 So. 2d 1152 (La. 1984), and are called the "IT questions";
  `public-comment`'s `references/louisiana-hooks.md` has the authority. Never put the case name on
  a lay page.)
- **E:** health, odor, flares, noise at night, garden, fishing, a well.

### Parish land use (rezoning, plat, variance)
- **F:** one point per person. When several neighbors speak, each takes a different point so they
  don't repeat each other. Points tie to the criteria the body must find (staff report, zoning
  ordinance), not to the project in general.
- **A:** the body's actual options. A planning commission *recommends*, and the council decides.
  Offer a fallback ask (strike part of it, defer it for a study).
- Speaking time and sign-in come from the body's own rules (`scp-civics:scp-government` in
  St. Charles).

### Public financing (TEFRA, Bond Commission)
- **S:** add "taxpayer in ___ Parish" when it's true.
- **F:** comes from `la-bond-dockets` and `itep-lookup`: the jobs promised, the exemptions stacked,
  what the issuer can condition.

### Agencies that limit what they'll consider
Some agencies, mostly outside Louisiana, refuse comments on topics outside their statute (property
values, traffic, noise). For those, the "Keep it SAFE" list becomes a two-column *instead of / say*
table that puts each concern in terms the agency must answer. Where only issues a person raised
in their own comment can be argued later, F changes from "pick one point" to "list every concern,
briefly, in your own name." Check the agency's current public-participation guidance before
writing either.
