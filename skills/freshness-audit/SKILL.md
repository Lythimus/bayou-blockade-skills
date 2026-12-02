---
name: freshness-audit
description: Maintainer check listing which bayou skills and references are due for re-verification, and guiding the re-check.
disable-model-invocation: true
allowed-tools: Bash, Read, Edit, WebFetch, WebSearch
metadata:
  freshness-cadence: "evergreen"
---

# Freshness audit

Every `skills/*/SKILL.md` and `references/*.md` carries freshness metadata in its frontmatter (the
schema is in the README, under Conventions → Freshness). This skill reads it, estimates when each
file goes stale, and guides the re-check. It is for maintaining the plugin, not for campaign work,
so it only runs when invoked as `/bayou:freshness-audit`.

A skill goes stale in two ways, and the metadata records both:

- **Access drifts.** Endpoints move, portals change their HTML, keys and rate limits change.
  `freshness-cadence` (quarterly, semiannual, annual, or evergreen) says how often to re-check.
- **Editions turn over.** The data is reissued on its own schedule: the ACS every December, the
  CPRA Coastal Master Plan every six years, census tract boundaries every ten years, statutes after
  each legislative session. `freshness-sources` names the edition the skill uses and when the next
  one is expected, so the skill is flagged once a newer edition should exist.

## Run

```bash
F=skills/freshness-audit/freshness.py   # from the plugin root
python3 -I $F                  # every file, most overdue first
python3 -I $F --due-within 60  # only overdue or due within 60 days
python3 -I $F --lint           # schema errors; exit 1 if any (the test suite runs this too)
python3 -I $F --json           # includes each file's parsed sources
```

Columns:

- **due** is the earliest of three dates: the basis date plus the cadence, `freshness-review-by`,
  and each source's next expected edition.
- **due because** names which of those three set the date.
- **basis** says where the starting date came from:
  - `verified`: a recorded re-check.
  - `committed`: the last commit that changed more than the freshness metadata.
  - `edited`: uncommitted content changes, so the file's modification time is used.
- **oldest inline claim** points to the oldest "verified/as of YYYY-MM-DD" sentence in the body.

`committed` and `edited` are edit dates, not checks. Never report them as verification.

## Re-check a file

Work through the overdue rows first, then the due-soon ones. For each file:

1. Read its `freshness-watch` and `freshness-sources` entries and its oldest inline claims.
2. Check them against the live source:
   - Run the skill's own script on a known case. Most SKILL.md files include a worked example.
   - Or fetch the documented endpoint.
   - For a source edition, look at the publisher's page to see whether the expected edition is out.
3. Fix what has changed:
   - Correct the body.
   - Update each inline date you re-checked.
   - When a new edition is in use, set that source's `edition` and `next` fields.
   - When a new edition is out but the skill hasn't moved to it yet, leave `edition` alone, set
     `next` to a date for the follow-up, and tell the user.
4. Only after an actual check, set `freshness-verified: "YYYY-MM-DD"`.
   - If the check was blocked, record the blocker in the summary and leave the date alone.
     Examples: a CAPTCHA, a login, or a `CERTIFICATE_VERIFY_FAILED` error on a network that
     inspects TLS traffic.
   - A partial check gets a dated inline note on the parts checked. `freshness-verified` stays
     unchanged.
5. Run `--lint` and the skill's own tests.

End with a short summary for each file: what was checked, what changed, and what is still open.

## Estimates

Next-edition dates are estimates from each publisher's usual schedule. Agencies slip, skip and
cancel releases; EPA's GHGRP and EJScreen are recent examples. When one passes with no new edition,
find out why, then move `next` or set it to `-` and say so in `freshness-watch`.

For a standing reminder, the `schedule` skill can run `python3 -I skills/freshness-audit/freshness.py --due-within 30`
monthly. That isn't set up by default.
