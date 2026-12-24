---
name: front-group-trace
description: "Use when an unknown 'citizens' or 'jobs' group, ad campaign or wave of identical letters backs a project: IRS filings, domain dates, copied passages and shared officers, graded by what the record supports."
argument-hint: "npe <org.json> | search <search.json> | rdap <domain.json> --anchor DATE | copies <texts...> | signals <signals.csv>"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill, WebSearch, WebFetch
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "ProPublica Nonprofit Explorer API v2 (organizations/{ein}.json keys: organization, filings_with_data with tax_prd, formtype, totrevenue, totfuncexpns, totassetsend, pct_compnsatncurrofcr, pdf_url; search.json with num_pages; checked live 2026-12-14); rdap.org redirect targets per TLD; IRS Schedule B donor reporting rules; Meta Ad Library issue-ad disclaimer rules; RDAP registrant redaction"
---

# bayou:front-group-trace: who is behind the "citizens" group

When a project gets organized opposition, support often appears that nobody local has heard of: a
"Citizens for Progress" with a website, a run of Facebook ads, a stack of letters that read alike,
an op-ed by someone who doesn't live in the parish. Sometimes it is real neighbors. Sometimes the
applicant, its trade group or its PR firm is paying for it. Showing the money is a strong message,
because it turns "the community supports this" into "the company paid for this."

It is also the claim most likely to backfire. **Calling a group of real people a front is
defamatory if it's wrong, and it insults the residents you need later.** So this skill never says
"front group". It says what each record shows, and it only says it in public when a record shows
who pays or who runs it.

| Verdict | What the record shows | What the campaign may say |
|---|---|---|
| **documented** | A record names who pays or runs the group: a grant on the applicant's or its foundation's Schedule I, a lobbying or campaign finance report, an ad's "Paid for by" disclaimer, a contract in a public record, an officer who is the applicant's employee or PR firm per a state or IRS filing | Exactly what the record shows, cited: "Ads for Citizens for X are paid for by Y LLC, per Meta's Ad Library." |
| **indicated** | Two or more independent signs, no record of who pays | The signs, each with its source, and a question: "Citizens for X was formed two weeks after the announcement and shares an office with the applicant's PR firm. Who funds it?" |
| **unclear** | One sign or none | Nothing in public. Put it on `OPEN.md` |

Bundled:
- `front.py`: `npe`, `search`, `rdap`, `copies`, `signals` (stdlib, reads saved files only)
- `templates/trace.md`: the output, `TRACE.md`
- `tests/test_front.py`: offline tests with synthetic fixtures (`python3 -B -m unittest discover -s tests`)

Access: the Nonprofit Explorer API (`https://projects.propublica.org/nonprofits/api/v2/`) and RDAP
return public JSON. Save each response to a file and pass the file to `front.py`; where the
session's network can't reach them, the user saves them from a browser. `https://rdap.org/domain/<name>`
only redirects to the registry's own RDAP server, which differs by ending: `.org` goes to
`rdap.publicinterestregistry.org` (seen 2026-12-14); IANA's list for every ending is
`https://data.iana.org/rdap/dns.json`. A network allowlist needs the registry's host, not just
rdap.org.
Use the API under ProPublica's data terms, and fetch return PDFs one at a time, since those links
are rate-limited. Meta's Ad Library is searched by hand.

## Step 1: List the voices

From hearing sign-in sheets and minutes (`bayou:hearing-prep`, `bayou:meeting-clips`), the public
comment record, letters to the editor, op-eds, yard signs, mailers and ads, list every group and
every repeated voice for the project. For each group record the name exactly as it appears, any
website, phone, address, email, spokesperson, and the first date it was seen in public.

Write the project's anchor dates down too: the announcement, the first public notice, the hearing.

## Step 2: Pull the records

| What | Where | Command |
|---|---|---|
| Tax status, IRS ruling date, revenue by year, links to each 990 | Nonprofit Explorer API, saved as JSON | `front.py search search.json`, then `front.py npe org.json` |
| Small groups (990-N) and revoked status | IRS Tax Exempt Organization Search, by hand | |
| Grants *to* the group | Schedule I of each likely funder's 990: the applicant's foundation, its trade group, the chamber | open the payer's return from `npe` and search for the group's name or EIN |
| Domain registration | RDAP, saved as JSON | `front.py rdap domain.json --anchor 2025-01-15` |
| The group's site before and after | `bayou:web-history` | |
| State registration, officers, agent | Secretary of State (by hand, through its reCAPTCHA) | |
| Shared people, addresses, phones, domains | observations from all of the above | `python3 "${CLAUDE_PLUGIN_ROOT}/skills/shell-llc-unmask/unmask.py" links obs.csv` |
| Lobbyists, contributions, PACs | `bayou:la-power-map` (`ethics_search.py lobbyists`, `contributions`) | |
| Who paid for an ad | Meta Ad Library (by hand): the "Paid for by" line and the page's spending | |
| Templated letters and op-eds | saved as text files | `front.py copies letters/*.txt` |

What a 990 can't tell you: donor names on Schedule B are not public for most filers, and most
groups other than 501(c)(3)s no longer report them to the IRS at all. A group can also be new
enough, small enough or informal enough to have no IRS record. Neither is a sign of anything.

## Step 3: Read the filings

`front.py npe` prints the group's subsection, IRS ruling date, NTEE code and "in care of" name, a
table of revenue, expenses, assets and officer pay by year with each return's link, and flags:
no returns on file, or revenue that jumped fivefold or more to $100,000 or more in a year. A jump
the year of the project is the place to look for a grant on someone's Schedule I.

Real run, 2026-12-14, on the live API: `npe` on the Louisiana Chemical Association (EIN
72-0518779) gave a 501(c)(6) with an IRS ruling of 1960-06-01, revenue of $2,631,322 in 2024 and
returns back to 2004 (2004 to 2010 not extracted, so read those returns); a search for "citizens"
in Louisiana returned 87 groups over 4 pages, one of them a 501(c)(4) with no returns on file.

A 501(c)(4) or (c)(6) can lobby and run issue ads without naming donors; a 501(c)(3) can do
little lobbying. The "in care of" name and the address are often the group's accountant, law firm
or PR firm: put them in the `unmask.py` observations.

## Step 4: Copied words

`front.py copies` finds every passage of eight or more identical words shared by two or more
documents and merges overlapping matches. Talking points handed out at a meeting produce the same
thing as a PR firm's template, and a quoted headline matches everywhere, so read each passage
before calling it a template, and say "shared a 24-word passage" rather than "fake".

Never treat a person who signed a templated letter as a fake or a paid voice. Real residents sign
letters someone else wrote. Name no private person who wrote or signed anything.

## Step 5: Weigh the signs

Write `signals.csv` with `group,signal,evidence,source`, one row per sign:

| Signal | Weight |
|---|---|
| `funded_by_applicant`, `run_by_applicant`, `ad_paid_by` | documented |
| `shared_officer_or_address`, `formed_near_announcement`, `copied_text`, `no_local_presence`, `pr_firm_contact` | indication |
| `no_irs_record` | context only |

`front.py signals signals.csv` gives each group a verdict and a table of what each sign does and
doesn't show. Shared commercial registered agents never count (`unmask.py` drops them).

## Step 6: Write it up

Fill `templates/trace.md` into the project root as `TRACE.md`. Add each documented fact to
`FACTS.md` with its source, the groups and their ties to `ENTITIES.md` (in `bayou:la-power-map`'s
format), and each open lead to `OPEN.md` with `bayou:project add`. For the message, hand the
documented facts to `bayou:message-frame`.

Before anything goes public, ask the group who funds it, in writing, and give it a few days. A
refusal to answer is itself reportable; an answer may end the story.

## Guardrails

- Never call a group a front, fake or astroturf. Say what the record shows (`references/organizer-legal-risk.md` rule 5).
- Never name, contact or expose a private person who signed, wrote, testified or donated. Officers
  are named only as filed with the state or the IRS.
- Never pose as someone else to ask a group, its printer or its PR firm anything.
- Never get around a CAPTCHA, a login or a site that refuses automated access. Those records are
  fetched by hand or stay leads.
- The campaign's own paid ads go in the same Ad Library (rule 9). Hold it to the same standard.
