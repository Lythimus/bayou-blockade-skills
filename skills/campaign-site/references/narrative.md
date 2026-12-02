# One story, three layers

A page that carries every vetted claim at one volume reads as a wall. A neighbor arriving
from a social post on a phone can't tell what the one story is. Build the page around a
single story, show the part needed to act, and collapse the rest.

## The spine

Write one sentence that a neighbor could repeat at the hearing: what the decision would
do, why it matters here, and what is missing. If it won't fit in one sentence, the page
isn't ready; go back to the fact base and choose.

The spine is the first thing under "The short version." Prefer facts that survive a revised
filing (a plan's own assumptions, a consultant's own mapping, who pays, who has been named).
A number from a document that may be superseded carries its date wherever it appears, and
stays out of the spine.

## Three layers

1. **Visible.** What a person needs in order to act and to remember: the date, place and ask
   (the build supplies these), the spine, at most three reasons each tied to the ask and
   sourced, one picture, three to five points to make, the top three don't-say rules, the
   action link. Target 800 words or fewer of body text, excluding the build-supplied hero.
2. **Evidence.** Closed `<details class="evidence">` blocks holding every other sourced
   claim, figure and map, the timeline, the full don't-say list and the remaining points to
   make. Each `<summary>` is a complete claim ("The developer's own consultant mapped 65
   acres of wetland inside the M-2"), never a label ("Technical details"). A skimmer gets
   the whole argument from the headings and summaries alone.
3. **Off-page.** The research folder. Never published.

Anything needed to act stays visible. Never collapse the date, place, ask, or the one point
a person would make.

## Triage

Before editing, list every claim and figure with a destination: visible, evidence, or cut.
Show the user the table. A fact being cleared for public use is permission to publish it,
not an obligation; cut what doesn't bear on the ask.

## Tests

- **Phone first screen.** At 375 px, the date, place and ask show before any background.
- **Skim.** Read only the h2s and `<summary>` lines. Is the argument intact?
- **Repeat.** Can a neighbor say the spine without looking?
- **Budget.** `build.py` warns above 900 visible words and on short or generic summaries.

## Why this pattern

- Inverted pyramid (GOV.UK content design): conclusion and action first, detail after. Collapse
  only what most readers don't need; never what someone needs to act.
- Progressive disclosure: explanatory journalism tucks definitions and methods into expandable
  notes. Native `<details>` needs no JavaScript, is keyboard and screen-reader accessible, and
  is found by browser find in Chromium.
- A findings box up front, methodology later.
