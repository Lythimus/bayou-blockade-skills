# Bayou Blockade Profile (TEMPLATE)

Copy this file to `~/.claude/bayou-profile.md` and fill in real values. **The real file
lives outside this repo, at `~/.claude/bayou-profile.md`.** `bayou:nextdoor-campaign`
reads it from that absolute path. Do not move it into the plugin repo — keeping it
outside the working tree means a stray `git add -A` cannot commit it. This template is
the only profile file that belongs under version control.

This holds the personal-narrative material that makes a Nextdoor post read as a real
neighbor's voice rather than a generic advocacy blast: family health conditions,
geographic exposure, ancestral/cultural connection, and the argumentative angles you're
personally comfortable putting in front of your community. Treat it with the same care
as an API credential — it is more sensitive, not less, since it's about people, not a
service account.

`public-comment` and `hearing-prep` read it too, and `la-species-cultural-review` reads only the
data-service contact line, and only if a data service refuses anonymous requests.

Every section is optional. The skill uses only what's here; leave a section blank
(or delete it) if it doesn't apply, rather than inventing something to fill it in.

---

## Core Identity

Where you live (town/parish — not a street address): <e.g. "Norco, St. Charles Parish">
How long you/your family have lived here: <e.g. "three generations">
Your relationship to the community (resident, parent, business owner, etc.): <placeholder>

Name and contact for filings: <full name · email> — and whether you file as an individual or
for an organization. If a campaign name is informal and not a legal entity, say so here, so
filings are not signed as though it were one.

Mailing address for filings: <street address — only because permit comments need one for notice
of the final decision; skills leave it out of Nextdoor and other public posts>

Home coordinates: <optional — for computing distances only. They locate the house as precisely as
the street address does, so skills never print them>

Phone: <optional — never put in a public comment. Leave blank to be asked when a non-comment
item, such as a records request, needs one>

Personal email: <optional — a second address for matters that must outlast the campaign, such as
counsel, court and account recovery, if the filing email is a campaign address>

Data-service contact: <email · project label, e.g. "you@example.org · Bayou Blockade"> — what
a skill may send to a public data service that asks callers to identify themselves (FWS IPaC
asks for a `From` email and an `X-Project` label). Leave it blank to fall back to the filing
email. A skill always shows you the exact values and asks before sending them.

### Contact details — what goes where

Say which detail goes in which kind of item, and the skills follow it. A useful default: the
street address only where a filing cannot work without it (an LDEQ permit comment, where the
mailed decision notice starts the appeal clock; a notice or hearing request; a Title V
petition), and town, parish and state everywhere else; every public comment carries at least
town and state. Never put a phone in a public comment or a request filed in the same docket. Use a
campaign email for anything published, and a personal email for matters that must outlast the
campaign. Filed comments and requests are published, and LDEQ posts complaint files with the
filer's phone and address unredacted.

<placeholder — your rules, or "use the default above">.

---

## Health Vulnerabilities

Personal or family health conditions you're comfortable citing publicly (e.g. asthma,
cancer history, a family member's condition): <placeholder — real posts have named a
specific family member's cancer history; only include what you'd say to a neighbor's
face>

---

## Geographic & Environmental Exposure

Specific facilities, waterways, or hazards near your home that you can speak to
firsthand (what you can see, smell, or hear from your property): <placeholder>

Drinking water: the public water system that serves your home and where it draws its water
<placeholder — PWSID, river intake or wells, treatment plant; `bayou:ldh-drinking-water` can
look these up from the system name>. Note any permitted outfall upstream of that intake and
its distance (`bayou:ldh-drinking-water downstream` on the outfall coordinates), any
published sampling for the chemicals at issue (e.g. EPA UCMR results), and any home water
test you have had done, with what it did and did not test for.

---

## Ancestral & Cultural Connection

Family or community history tying you to this specific place (multi-generational
residence, historic sites, cultural practices like fishing/hunting grounds):
<placeholder>

---

## Faith & Congregation

Presence, affiliation, and household affiliation are kept as separate fields on purpose — they
carry different weight in a filed comment, and only one of them is a claim about *your own*
beliefs. Leave any of these blank rather than invent a value; do not upgrade "attend" into
"member," and never guess which congregation if more than one shares a name.

Congregation name and town/parish: <placeholder>
Your own affiliation — member, attend but not a member, none: <placeholder — attending is not
membership; state which one this actually is>
Household members' affiliation (e.g. spouse is a member) and how long: <placeholder>
How often you are physically present, and roughly how long each time: <placeholder>
Family members interred in its cemetery or a nearby cemetery: <placeholder>
Approximate distance from the congregation, and that cemetery, to the facilities this campaign
names: <placeholder>
What you're comfortable being called publicly — "a member," "someone who attends," "my wife's
parish," or nothing at all: <placeholder>

---

## Opposition Targets

Companies, agencies, or officials this campaign is likely to name, and any personal
history with them worth noting (a town hall you attended, a statement you heard
firsthand): <placeholder>

---

## Argumentative Angles

Angles you're personally willing to make publicly (health, property value, safety,
environmental justice, wildlife/heritage, fiscal) — and any you'd rather this skill
avoid even if the research supports them: <placeholder>

---

## Notes

- Keep the real file private and outside version control.
- This skill pulls only the narrative angles meant for a public Nextdoor post — it will
  not echo this file's full content verbatim into a generated campaign file.
- If you're not comfortable with a detail appearing in a public post even in
  paraphrased form, don't put it in this file.
