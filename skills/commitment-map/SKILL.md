---
name: commitment-map
description: Research path from a project to the companies that buy from, partner with, own or invest in it, to the human-rights and ESG commitments those companies have published, to where the project's record contradicts them, to the body that will hear about it. Covers offtakers and customers (MoU, SPA, offtake), JV and equity partners, group parents, fund sponsors and their LPs; their sustainability reports, human-rights policies and memberships (UN Guiding Principles, OECD Guidelines, UN Global Compact); whether a deal is still live; and the routes (the company's own ESG, IR and grievance channels, US and home-state OECD NCPs, UN Special Procedures, the Global Compact integrity process, the Business & Human Rights Resource Centre, investors and LPs). Writes COMMITMENTS.md and ENTITIES.md rows; the letters are drafted under the corporate-commitments posture of bayou:public-comment. A guide to the path and the bodies, not a filing manual. Use when a foreign or ESG-reporting company announces a deal with a project, or to check whether such a deal is still live. Lenders and export-credit agencies stay in bayou:financier-map.
argument-hint: <project or company> [--case <dir>]
allowed-tools: Bash, Read, Write, Edit, WebFetch, WebSearch, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "companies' current human-rights/ESG policy editions; deal status; OECD NCP, UN Special Procedures and UN Global Compact complaint procedures"
---

# Commitment map

Many companies tied to a plant never apply for its permit. They sign an MoU to buy its product, take
an equity stake, or manage the fund that owns it. Many of them publish a sustainability report and a
human-rights policy citing the UN Guiding Principles (UNGPs), the OECD Guidelines or the UN Global
Compact. Where the record at the fenceline contradicts those pages, the company has, in its own words,
said it will act.

The path has four steps:

**corporate connection → obligation → inconsistency → submission**

This file guides each step. `references/channels.md` describes each body: what it is, what it weighs,
how a concern reaches it, what follows, and the catch. Letters are drafted under
`skills/public-comment/postures/corporate-commitments.md`. Neither file is a filing manual; each
body's own page governs, and those pages change.

**Boundary.** Banks, bond buyers and export-credit agencies belong to `bayou:financier-map` and the
`private-finance` posture (which also covers JBIC and the Equator Principles). Link to their rows;
don't research them again.

## Step 1: Corporate connection

Find every company with a business relationship to the project other than lending. Sources:
- the sponsor's and the counterparty's press releases, and trade press;
- the counterparty's IR page and annual report;
- SEC filings (`bayou:doj-sec-search`); parents and affiliates (`bayou:la-power-map`);
- the home country's disclosure system. For example, Korea's DART (`englishdart.fss.or.kr` has
  English search by company, but English filings are voluntary and "with no legal effect", so the
  Korean filing governs), and Japan's EDINET and TDnet;
- news in the company's home language, which often reports the deal first and in more detail.

**Record the relationship type.** It sets what the company can be asked to do:

| Relation (ENTITIES.md) | From → To | Typical instrument | UNGP 13 starting point |
|---|---|---|---|
| `mou-with` | counterparty → sponsor | non-binding MoU or LOI | directly linked |
| `offtaker-of` | buyer → project | SPA, offtake, tolling | directly linked |
| `jv-partner-of` | partner → project | JV or partnership agreement | possibly contributes |
| `equity-investor-in` | investor → project | equity stake | possibly contributes |
| `lp-in` | LP → fund | fund commitment (e.g. a pension fund in an infrastructure fund) | directly linked, through the fund |

Source and date every row the way `la-power-map` does. A deal is true as of its announcement, so put
that date in Source.

### Is the deal still live?

MoUs are non-binding and often lapse without notice. Check:
- the counterparty's newest sustainability and annual reports (a deal that disappears from them is a
  signal, not proof);
- home-country filings;
- press since the announcement, in both languages;
- the project's own status (`bayou:ldeq-permit-status`, `bayou:campaign-watch`).

Write one of:
- `live (<source>, <date>)`
- `stated-inactive (<who said it, to whom, date>)`
- `unknown (checked <date>)`

A company's statement that a deal didn't go forward is an admission. Keep it verbatim, with who
relayed it. If the project later revives, quote it back.

## Step 2: Obligation

For each company, find what it has said it will do. Read the documents themselves, never a summary:
- sustainability or ESG report, newest edition (keep the edition you quote), for the company **and its
  group parent**. A group-wide human-rights statement sets the policy for every affiliate;
- human-rights policy or charter, and its supplier or partner code;
- memberships: Global Compact participant status (search `unglobalcompact.org/what-is-gc/participants`;
  statuses Active and Non-Communicating, with a separate delisted list), and industry charters;
- its own grievance, whistleblower or stakeholder-inquiry channel, and the named ESG and IR contacts.

Write one row per commitment to `COMMITMENTS.md` in the case folder (the project root; [project layout](../../references/project-layout.md)). Append rows; never rewrite or
delete one.

```markdown
# Commitments: <case name>

| Entity | Relation | Document | Edition | Page | Quote (verbatim) | Framework cited | Retrieved |
|---|---|---|---|---|---|---|---|
| <Parent Group Corp.> (parent of <Buyer Co.>) | group parent of `mou-with` party | Group Sustainability Report | 2025 | 34 | "<exact sentence>" | UNGP; OECD MNE | 2026-11-21 |
```

Below the table, list each entity's memberships with the date checked, its channels, and the deal
status from Step 1. For a quote in another language, give the original and mark your translation.

A company that cites the UNGPs has adopted their standard (in brief, from the OHCHR text):
- **Principle 13** separates causing or contributing to an impact (13(a): avoid it, and address it)
  from an impact "directly linked to their operations, products or services by their business
  relationships" (13(b): "seek to prevent or mitigate", even without contributing).
- **Principle 19** says the right action depends on whether the company causes, contributes or is
  "directly linked", and on "the extent of its leverage". For a direct link, the factors are
  leverage, how crucial the relationship is, how severe the abuse is, and whether "terminating the
  relationship" would itself cause harm.
- **Principle 18:** "meaningful consultation with potentially affected groups."
- **Principles 29 and 31:** an operational-level grievance mechanism, and the effectiveness criteria.

**For a buyer or MoU partner, the realistic ask is leverage, not remediation:** disclose your due
diligence on this relationship, use your leverage, or reconsider this component. For a JV partner or
equity owner, more can be asked. Step 1's relation column sets which applies.

## Step 3: Inconsistency

Set each COMMITMENTS.md row beside the record. Take facts only from sourced findings that already
exist: `permit-analysis`, `ejscreen-report`, `household-exposure`, `violation-ledger`,
`csb-nrc-hazmat`, `unmarked-burial-screen`, `tribal-context`, hearing transcripts.

One finding per row:

```markdown
| Commitment (COMMITMENTS.md row) | Record fact | Source | Gap, in neutral words |
|---|---|---|---|
| "<quote>", p. 34 | <fact> | <finding file or record cite> | <one sentence> |
```

The framing is the safeguard:
- **Write** "inconsistent with your stated commitment at p. 34", "we could not find a human rights
  due diligence disclosure for this relationship", or "the record shows ...".
- **Never write** "violated", "has failed" or "breach" in the writer's own voice. A non-binding deal
  rarely supports a finding that the company did anything.
- Describe the company's role accurately, e.g. "a party to an MoU to purchase", not "developer".
- Attribute testimony to the speaker, as public record; never restate it as fact.

## Step 4: Submission

Choose routes from `references/channels.md` and draft under the `corporate-commitments` posture. A
common order:
1. **The company first.** Send to the ESG team, IR and the US subsidiary's legal office together, with
   a reply date. A dated non-response is useful to every body after it.
2. **An OECD NCP** when the company is a multinational: the US NCP for conduct in the US, copying
   the home-state NCP. Among these routes it is the most likely to get the company to answer on the
   record, because a government office asks the company directly.
3. **UN Special Procedures** and, if the company is a participant, the **Global Compact integrity
   process**. Both are slow and issue no ruling.
4. **The Business & Human Rights Resource Centre**, for a public company response.
5. **Investors and LPs** where a fund or listed company is involved.

Not every case needs every route. Pick the ones whose catch the user can live with
(`references/channels.md`). Everything is a draft for the user; nothing is sent from here.

## Risks

Read `${CLAUDE_PLUGIN_ROOT}/references/organizer-legal-risk.md` first: defamation (*Kennedy*),
interference (*Spurney*) and art. 971. Risks specific to these routes:
- **Who you speak for.** The Special Procedures form asks whether alleged victims consent to their
  names going to governments, businesses and a public report. Names appear "by default". Get written
  consent from each named person or group, and file for a community only with its leaders' written
  agreement (`${CLAUDE_PLUGIN_ROOT}/references/community-information.md`).
- **Everything reaches the company.** NCPs share the submission and exhibits with it, and the Global
  Compact asks the company to reply "directly to the party raising the matter". Assume the company's
  lawyers read every page.
- **Home addresses.** Strip testifiers' street addresses, even though they are in the public record.
  Name, and town or organization, is enough.
- **Retaliation** against named local leaders. Ask before naming anyone other than the submitter.
- **Confidentiality.** NCP mediation requires a confidentiality agreement (see `financier-map`). Ask
  whether the campaign needs to talk about the case publicly before entering mediation.
- **Report pages and logos.** Quote short excerpts with page cites. Don't build a document that
  looks like the company's own.
- **Language.** For non-English recipients, see `${CLAUDE_PLUGIN_ROOT}/references/translation.md`. A
  submission in English, with the key quotes in the original language, is enough for most bodies.
- **Closing.** A company statement that it isn't proceeding usually closes the case. Keep it. Watch
  the **project**, not the company: `campaign-watch` reads EDMS, AIs, agendas and notices, where the
  sponsor's applicant name and AI number show up and a buyer's name usually doesn't. When the project
  moves, rerun Step 1's status check.

## Honesty limits

- A membership or a cited framework is a voluntary commitment, never a legal duty. Write "commits
  to" or "states that its policy is based on", never "is bound by".
- A deal announcement shows a relationship on its date only. Never call a deal current without
  Step 1's status check.
- None of these bodies can stop a permit. Their output is a statement, a dialogue, a published
  communication, or the company's own answer.

## Example (2025): a Korean buyer and a proposed Louisiana ammonia plant

The skill was built from one campaign. It ran the path like this:
- **Connection:** a Korean chemical company signed a non-binding MoU with the project's fund-manager
  sponsor to evaluate buying blue ammonia from the plant.
- **Obligation:** the buyer's group parent's sustainability report states that its human-rights
  statement is based on the UNGPs and the OECD Guidelines.
- **Inconsistency:** a stakeholder report set that page beside hearing testimony from the fenceline
  community, a historic Freetown.
- **Submission:** a letter to the buyer's ESG, IR and US legal contacts got no reply. A specific
  instance to the US and Korean NCPs, a UN Special Procedures submission and a Global Compact email
  followed.
- **What happened:**
  - The NCPs agreed between themselves which would lead, and asked the submitter's preference.
  - The US NCP asked for every exhibit as a PDF attachment and contacted the buyer's US subsidiary.
  - The subsidiary said the MoU had not gone forward and that any deal would have been sales only.
  - The NCP closed the case about 11 weeks after filing.
  - No reply from the UN or the Global Compact was on record.
- **Lessons:**
  - The company ignored direct letters but answered a government office within weeks.
  - Its answer put its disengagement on record.
  - That statement both closes the case and is the reason to reopen it if the plant revives.
