---
name: financier-map
description: Map the private and public money behind a Louisiana project — the lenders, agents and arrangers named in credit agreements filed on SEC EDGAR (consent amendments carry the fullest signing roster), federal grants, loans and contracts from USAspending, export-credit agencies screening the project (US EXIM Category A/B list, JBIC's category list, K-SURE's review list) with each one's disclosure window and complaint route, and the hand-run sources (MSRB EMMA official statements for conduit bonds, mortgage and UCC rows, the surety or letter-of-credit issuer on a permit's financial assurance). Writes a dated, sourced FINANCIERS.md and ENTITIES.md rows, and drafts (never sends) a risk memo addressed to lenders' credit, legal and ratings staff. Use when a project's financing is the pressure point, before a financial close, or to build the private-finance posture in bayou:public-comment.
argument-hint: <borrower or project name> [--case <dir>] | edgar <name> | parties <exhibit-url> | usaspending <name> | eca [--grep <term>]
allowed-tools: Bash, Read, Write, Edit, WebFetch, WebSearch, AskUserQuestion
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "EDGAR exhibit search; USAspending API; EXIM, JBIC and K-SURE project lists and grievance routes"
---

# Financier map

Several Gulf projects died at financing, not permitting. Public bonds are covered by
`bayou:la-bond-dockets` and the `financing` posture. This skill covers the rest of the money:
- bank syndicates;
- federal awards;
- export-credit agencies (ECAs);
- the instruments that stand behind a permit.

It answers three questions:

1. **Who is lending, arranging, guaranteeing or insuring?** Each answer is a dated row with a source.
2. **Which of them has a public decision step or a complaint route,** and when does it close?
3. **What does each of them not yet know?** This is the memo: public-record facts about permit,
   litigation, title and flood risk, translated into credit risk.

The letter that uses this map is `skills/public-comment/postures/private-finance.md`.
Buyers, MoU and JV partners, and fund LPs, which have no lending role, belong to `bayou:commitment-map`.

## Row schema (FINANCIERS.md)

One file per case folder (the project root; [project layout](../../references/project-layout.md)), beside `ENTITIES.md` (format in `bayou:la-power-map`). Append rows; never rewrite or
delete a row the user wrote. If a new record contradicts an old row, add the new row and tell the user.

```markdown
# Financiers: <case name>

| Institution | Role | Facility / instrument | Borrower | Amount | Document date | Source | Confirmed | EP signatory | Retrieved |
|---|---|---|---|---|---|---|---|---|---|
| ROYAL BANK OF CANADA | collateral-agent | A&R Credit Facility Agreement (2023-03-13), per Amendment No. 1 to CTA | Venture Global Plaquemines LNG, LLC | | 2023-09-29 | EDGAR 0001193125-24-282957 EX-10.88 | filing | unknown | 2026-11-21 |
```

- **Institution:** the legal name exactly as the document prints it, branch included ("NATIXIS, NEW YORK
  BRANCH"). Never a person. Signature pages name bank officers. Leave them out of every file and output.
- **Role** is one of:
  - `arranger` (lead arranger, bookrunner, coordinating lead arranger);
  - `administrative-agent` (also facility agent, credit facility agent);
  - `collateral-agent` (also collateral trustee);
  - `intercreditor-agent`;
  - `issuing-bank` (letters of credit under the facility);
  - `depositary`;
  - `lender`;
  - `trustee` (bond indenture trustee);
  - `underwriter`;
  - `surety` (surety bond on a permit or contract);
  - `loc-issuer` (standby letter of credit outside a facility, e.g. financial assurance);
  - `eca` (export-credit or development agency: lender, guarantor or insurer);
  - `federal-award` (grant, loan, loan guarantee or contract from USAspending);
  - `mortgagee` (from a mortgage index row).
- **Facility / instrument:** the agreement name and its own date as the document gives them.
- **Amount:** only when the source states it for this institution or facility. Never divide a facility
  among lenders.
- **Document date:** the date the roster was true. **Rosters are point-in-time.** Lenders sell down,
  refinance and exit. Never merge rosters from different dates into one "current lenders" list. When
  the memo needs a current list, use the newest dated roster and give its date.
- **Source:** the EDGAR accession number and exhibit, the USAspending award ID, the ECA reference
  number, or the URL.
- **Confirmed:** one of:
  - `filing`: the institution signed or is named as a party in a filed agreement;
  - `registry`: an agency's own list (USAspending, EXIM, JBIC, K-SURE);
  - `disclosure`: the borrower's description of its own financing in a 10-K, 10-Q or S-1, without
    the agreement;
  - `press`: a press release or news;
  - `user-pasted`: rows the user retrieved by hand (EMMA, eClerks, UCC).
- **EP signatory:** `yes`, `no` or `unknown`, with the date the list was checked
  (`yes (2026-11-21)`). The Equator Principles list renders in the browser, not in the page source, so
  the default is `unknown`. Write "signatory", never "bound": see the EP note under the ECA routes
  below.

Add the same relationships to `ENTITIES.md` with these relations, which `la-power-map` lists:
`lender-to`, `agent-for`, `arranger-for`, `trustee-for`, `underwriter-for`, `surety-for`,
`eca-support`, `federal-award-to`. From is the institution. To is the borrower. Source carries
over with the document date in it ("EDGAR 0001193125-24-282957 EX-10.88, dated 2023-09-29"). Map
Confirmed to la-power-map's terms: `filing`, `registry` and `disclosure` become `registry`; `press`
becomes `press only`; `user-pasted` becomes `pending`.

## Scripts

`finance.py` uses the standard library only. Output is CSV on stdout (or `--json`), and counts and
caveats go to stderr. EDGAR requests carry the SEC User-Agent.

```bash
S="${CLAUDE_PLUGIN_ROOT}/skills/financier-map"
python3 "$S/finance.py" edgar "Plaquemines LNG" --from 2020            # credit-agreement exhibits naming it
python3 "$S/finance.py" parties https://www.sec.gov/Archives/edgar/data/2007855/000119312524282957/d146310dex1088.htm \
    --borrower "Venture Global Plaquemines LNG, LLC" --append <case>/FINANCIERS.md
python3 "$S/finance.py" usaspending "Venture Global" --exact "VENTURE GLOBAL PLAQUEMINES LNG, LLC" --state LA
python3 "$S/finance.py" eca --grep Louisiana --grep "Venture Global"   # EXIM, JBIC, K-SURE lists
python3 "$S/finance.py" eca --all                                       # every row, for watching
```

- **`edgar <name>`** runs one EDGAR full-text query per role phrase: "Collateral Agent",
  "Administrative Agent", "Credit Agreement", "Common Terms Agreement", "Indenture" and "Lead
  Arranger". EFTS ignores parentheses, so `OR` can't be grouped, and the script merges hits by
  document. It keeps only exhibits (`EX-10.*` material contracts, `EX-4.*` indentures), plus 8-Ks
  that report Item 1.01 or 2.03. It lists every match with its filer, form, date, exhibit and URL.
- **`parties <url|file>`** reads one exhibit. It decodes the file as UTF-8 (a latin-1 decode garbles
  names like Landesbank Baden-Württemberg) and prints the document title and its "dated as of" date.
  It then lists every "<Institution>, as <Role>" pair from the preamble and signature pages, with the
  role normalized to the schema. Officer names are never captured. With `--append`, rows go into
  FINANCIERS.md, and duplicates of institution, role, source and date are skipped. The Source cell
  must be the filing: pass the EDGAR URL, or, for a downloaded copy, add `--source <EDGAR URL>`.
  `--append` from a local file without it is refused. Read the exhibit
  before citing a row: the parser works on text patterns and can clip a name.
- **`usaspending <name>`** queries grants (02–05), loans (07, 08), contracts (A–D) and direct payments
  (06, 10) separately. Each group needs its own fields and sort, and loans sort by `Loan Value`.
  `recipient_search_text` matches loosely: "Venture Global" returns SBA disaster loans to unrelated
  firms. So the script keeps a row only when its recipient name equals one of the `--exact` names
  after normalization, and prints how many it dropped. Pass every legal name and affiliate from
  ENTITIES.md. Pin the recipient's UEI once it is known (`--uei`). Never report the dropped rows.
  An exact name match is still not proof: on 2026-11-21, "CLECO CORPORATION" returned SBA PPP loans
  performed in Virginia, with no UEI, to a different company of that name. Check each kept row's
  state, agency and UEI against ENTITIES.md before it goes into FINANCIERS.md. A kept row's `date` is
  the award's start date, which can predate `--start` (the filter applies to action dates).
- **`eca`** reads three lists:
  - **EXIM's pending Category A and B tables:** project, location, AP reference, posting date and ESIA
    availability date;
  - **JBIC's category list:** both sections, "EIA already acquired" and "documents not available at the
    time of decision-making";
  - **K-SURE's review list:** page one.

  Filtering is by `--grep` terms; by default the script keeps rows that mention the United States or
  a state name. EXIM often writes only "Waller, Texas". For an EXIM Category A row with an ESIA date, it adds `not_before` = ESIA date + 30 days
  (see the clock below).

## Workflow

1. **Start from ENTITIES.md.** Run `bayou:la-power-map` first, so the borrower, its parent and its
   affiliates are known. The project company (often "<Project> LLC", Delaware) borrows, while the parent
   files with the SEC.
2. **Public parent or public borrower → EDGAR.** Run `edgar` on the project company and the parent.
   Then open, in order:
   - **consent amendments and amendments** ("Amendment No. 1 to the Common Terms Agreement"). Their
     signature pages are the fullest lender roster, because the schedules to the original agreement are
     often omitted from EDGAR under Reg. S-K Item 601(a)(5).
   - **the original credit or common terms agreement.** It gives the agents, arrangers, facility
     names and amounts.
   - **the 10-K and 10-Q debt footnote.** It gives the current outstanding amount and the
     covenants (`disclosure`).

   Run `parties` on each exhibit and append the rows.
3. **Private borrower → hand-run sources** (table below). When no lender is found, say so: "No
   credit agreement for <name> found in EDGAR full text (2001–present); the borrower files no SEC
   reports." Never infer a lender from a press photo or a ribbon-cutting.
4. **Federal money.** Run `usaspending` with every legal name. A DOE Loan Programs Office conditional
   commitment is announced before any award exists. Search the LPO's news with WebSearch, and record
   it as `press` until an award row appears.
5. **ECAs.** Run `eca`. A foreign parent or a foreign EPC contractor (Japanese, Korean, European) is
   the usual reason an ECA sits in a Louisiana deal. Search each ECA's list for the project, the parent
   and "United States". For an ECA not scripted here (NEXI, KEXIM, Euler Hermes, Bpifrance, SACE,
   EKF), search its own disclosure page with WebSearch and cite it.
6. **Instruments behind permits.** These are the surety and letter-of-credit issuers. Look for them in:
   - **LDEQ solid- and hazardous-waste financial assurance:** `bayou:ldeq-edms-search`, with
     keywords "financial assurance", "letter of credit" and "surety";
   - **Class VI financial responsibility:** `bayou:la-class-vi`;
   - **Corps or OCM mitigation bonds:** in the permit's special conditions.

   Record each issuer as `surety` or `loc-issuer`, with the instrument's number and date.
7. **Equator Principles flag.** Check each bank against the list at
   `https://equator-principles.com/signatories-epfis-reporting/` in a browser (it renders by script)
   and write `yes (<date>)` or `no (<date>)`.
8. **Write FINANCIERS.md and the ENTITIES.md rows.** Then, if asked, draft the memo from
   `templates/lender-memo.md`.

## Hand-run sources (never automated)

| Source | Why it is manual | What the user does | What to extract |
|---|---|---|---|
| **MSRB EMMA** (official statements, event notices for conduit bonds) | The MSRB Terms of Use (last updated 2026-01-02) bar "data mining, crawling, 'scraping', robot or similar automated" access and any programmatic collection of content without written permission. emma.msrb.org returns 403 to scripts. Browser automation is also automated access, so don't drive it with claude-in-chrome. | Searches EMMA by issuer and project, downloads the official statement PDF and any event notices, and saves them to the case folder | From the PDF: underwriter, trustee, bond counsel, credit enhancement or letter-of-credit bank, borrower and guarantor, risk factors (look for whether permits, litigation and flood risk are disclosed), continuing-disclosure undertaking. Rows are `user-pasted` until read from the PDF, then `filing`. |
| **Parish mortgage index** (eClerks LA) | eClerks refuses automated browsers (`bayou:eclerks-land-index`) | Runs the search for the borrower, document type mortgage, and pastes the rows | Mortgagee or collateral agent, date, instrument number. A collateral agent on a mortgage is usually the syndicate's agent, so match it to the EDGAR roster. |
| **Louisiana UCC filings** | Not probed in this build | Searches the Secretary of State UCC index, or asks the parish clerk | Secured party, filing number, date |
| **Secretary of State officers** | reCAPTCHA (`bayou:la-power-map`) | As in la-power-map | Not lender data; borrower identity only |

## ECA and grievance routes (verified 2026-11-21)

| Route | Applies when | Window | Who may file | Where |
|---|---|---|---|---|
| **OECD Common Approaches** (OECD/LEGAL/0393, rev. 2024) ¶38–39 | Any OECD ECA supports an export with a repayment term of two years or more, and the project is Category A | Project information and the ESIA are public "at least 30 calendar days before a final commitment". Comments made in that window are to be considered, "including possible denial of support" (¶39) | Anyone | The ECA's own contact (below) |
| **US EXIM** (Procedures rev. 2025-04-08 ¶9) | EXIM finances an export to a foreign project. A Louisiana project appears only under "Make More in America" domestic financing | ESIA public "in no case for fewer than 30 days prior to any Bank action". Count from the ESIA availability date, not the posting date: Papua LNG was posted 2023-06-09, but its ESIA came out 2026-10-08 | Anyone | Environmental and Social Project Information and Concerns page. EXIM keeps a public registry of complaints. The Board's agenda has no public-comment item. |
| **JBIC** objection (procedure rev. May 2022) | JBIC funds the project (Japanese parent or contractor) | Formal objection only from loan signing until disbursement ends. For a listing under "documents not available at the time of decision-making", the window is 1 year after JBIC discloses its review results. Before signing, use the inquiry form on the project's reference number. | **Two or more residents of the host country** with actual or likely damage, under real names. They may ask that their names not be given to the project proponent. An agent may file with written authority. | Examiner for Environmental Guidelines, JBIC Tokyo. The request must describe the damage, the causal link, the remedy sought and attempts at dialogue with the proponent and with JBIC's operational department. |
| **K-SURE** | Korean export insurance | No window stated. The ESIA is available on request. | — | environment@ksure.or.kr. The human-rights complaint page covers discrimination only. Don't present it as an environmental route. |
| **KEXIM** | Korean export loans with a repayment term of 2 years or more and a share above SDR 10 million (USD 15 million) | None stated beyond the OECD floor. The list of projects under consideration (`koreaexim.go.kr/he/ir/HPHEIR027M01`) shows category, location, posting date and whether an ESIA is held. On 2026-11-21 it listed 6 projects, none in the US. | Anyone who gives a name and address can get the environmental information | OHTH@koreaexim.go.kr (Engineering & Environment Advisory Department). No complaint route was found on the E&S pages. The site loads in Chrome, but curl fails TLS verification, so read it in a browser; it isn't scripted in `eca`. |
| **US NCP** (OECD Guidelines "specific instance") | The conduct is in the US. The enterprise must be multinational. With a foreign parent, the US and home-state NCPs agree on a lead and a supporting NCP and ask the submitter's preference (observed in a 2025 case; see `bayou:commitment-map`). | None stated | "A community affected by a company's activities, … an NGO, or an individual" with "a specified interest". Must name the Guidelines chapters breached | USNCP@state.gov. The NCP weighs parallel proceedings and court rulings in admissibility. Its mediation requires a **confidentiality agreement**, which limits campaign use of what is said. |
| **Equator Principles** (EP4, 2020) | An EPFI finances a Category A or B project | — | — | In a Designated Country, which includes the US, Principle 3 requires only "compliance with relevant host country laws, regulations and permits"; IFC standards are optional guidance. The EPFI must require a project grievance mechanism (Principle 6). Project names are reported after financial close (Principle 10). An EP argument works only through the host-law hook: an unresolved permit defect is an EP compliance gap. |

## Honesty limits

- **No row without a source.** "Lender to the project" means the institution signed or is named as a
  party in a dated agreement. Agency and press mentions are labelled.
- **Absence is not proof.** Say "not found in <source> <range>". Private credit, a parent's balance
  sheet and a foreign bank club deal can each leave no US public trace.
- **Rosters are dated.** See the schema.
- **Parser output is a lead.** Read the exhibit's preamble and signature pages before a name goes into
  a memo.
- **A consent amendment lists signers, not every lender.** Lenders that didn't need to consent may be
  missing (see the backtest below).
- **Amounts:** report only stated amounts. A facility's total commitment is not a lender's exposure.
- **ECA lists change daily.** Give the retrieval date. An ECA can also decide without listing a
  project, if it treats the project as Category B or C or the export is short-term.

## Gaps and where they go

If the project keeps an `OPEN.md`, add each gap this run leaves open there, with its route as
`closes-with` (`bayou:project add`). Don't keep a second list in FINANCIERS.md.

| Need | Route |
|---|---|
| Public bonds (TEFRA, SBC, ports, IDBs) | `bayou:la-bond-dockets` |
| ITEP, Quality Jobs, Enterprise Zone, RTA | `bayou:itep-lookup` |
| Parent, subsidiaries, LEI | `bayou:la-power-map` (`entity_search.py`) |
| A parent's enforcement history and disclosed liabilities (memo content) | `bayou:doj-sec-search` |
| Permit, litigation and flood facts for the memo | `bayou:permit-analysis`, `bayou:decision-clock`, `bayou:la-court-opinions`, `bayou:pacer-case-search`, `bayou:fema-flood` |
| Title facts (options, servitudes, unopened successions) | `bayou:eclerks-land-index` (by hand) |
| Watching ECA lists for a new US or Louisiana listing | not built: a campaign-watch source is the next step |

## The memo

`templates/lender-memo.md` is addressed to credit, legal and ratings staff. It is a **draft that the
user sends, never this skill**. It follows the same rule as the financing posture: every environmental
fact is translated into financed-asset, schedule, legal or reputational risk, or it is cut. It makes
no demands. It asks the questions a diligence team would ask anyway, with the record citation for each
one.

**Legal check (V59, read 2026-11-21).** The two leading Louisiana cases, *Kennedy* (defamation) and
*Spurney* (tortious interference), are summarized under Case law in
`references/organizer-legal-risk.md`. Neither involves a letter to a lender, so the memo's QA still
requires four things:
1. Every factual statement cites a public record.
2. Every characterization is labelled as the writer's opinion or question.
3. Nothing accuses the borrower of a crime in the writer's own words. An agency's or court's finding is
   quoted and cited instead.
4. The user has counsel read it before it is sent to any institution.

See the same file for C.C.P. art. 971.

## Dead ends

- **EFTS grouped `OR`.** `"X" ("A" OR "B")` returns 0 hits. The script runs one query per phrase.
- **EMMA by script or browser automation:** barred by the Terms of Use (above).
- **koreaexim.go.kr by script:** curl can't verify its TLS chain from this machine (Chrome can). Don't bypass with `-k`; read the list in a browser.
- **Equator Principles signatory list:** rendered by script. `wp-json/wp/v2/types` doesn't return JSON.
- **USAspending loans sorted by "Award Amount":** rejected (use "Loan Value").

## Worked example: Venture Global Plaquemines LNG (Plaquemines Parish)

`edgar "Plaquemines LNG" --from 2020` → 89 documents in Venture Global, Inc.'s S-1 (2024-12-20), 10-Qs and
10-K. `parties` on S-1 EX-10.88, Amendment No. 1 to the Common Terms Agreement (dated 2023-09-29):
- Natixis, New York Branch, credit facility agent;
- Royal Bank of Canada, intercreditor agent and collateral agent;
- the roster of 34 signing lenders as of 2023-09-29 (37 institution-role pairs in all), from Aozora Bank
  to Wells Fargo, including Landesbank Baden-Württemberg, DZ Bank, KfW IPEX-Bank, Bank Gospodarstwa
  Krajowego, two Federated Hermes "Project and Trade Finance" funds and SPT Infrastructure Finance Sub-4,
  LLC.

**Backtest against the sponsor's release (2026-11-21).** Venture Global's Phase 2 financial-close
release (2023-03-14, $7.8 billion) names 23 lenders "who provided funding at closing", with ING,
Santander, Mizuho, Scotiabank and SMBC as lead banks. Of the 23:
- 19 are in the amendment's roster. The Bank of Nova Scotia was first missed because the parser rejected
  any name starting with "the". That is fixed and tested.
- 4 never appear in the amendment: BBVA, CaixaBank, ICBC Standard and SMBC. A consent amendment is signed
  by the lenders that consent, which may be only the required majority. **Absence from a consent
  amendment doesn't show that a lender left.** Report "did not sign Amendment No. 1 (2023-09-29)", and
  list the press-release lenders as `press` rows dated 2023-03-14.

The roster also has 15 signers that the release doesn't name, mostly smaller banks and funds that joined
after close. The release names neither an administrative agent nor a collateral agent; only the
amendment does.

Compare it with the financial-close announcements in the backtest notes, and say the roster is two
years old when it is used.

$ARGUMENTS
