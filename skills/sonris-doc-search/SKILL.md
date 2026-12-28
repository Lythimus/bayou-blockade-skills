---
name: sonris-doc-search
description: Search SONRIS documents by operator code, well serial number, parish, and/or document type, then bulk-download the matching PDFs — covers well permits and orders as well as coastal, mineral-lease, and inspection records for any DNR-regulated operator
argument-hint: <operator code or name> [well serial] [parish] [doctype] [download]
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "SONRIS document search forms and session handling"
---

# SONRIS Document Search & Download

Finds and retrieves the actual document files SONRIS holds for an operator — permits,
applications, orders, inspections, coastal use authorizations, and more — not just well
data. This is the retrieval half of the pipeline; `bayou:sonris-operator-lookup` resolves
the company name to a code first, and `bayou:document-ocr` → `bayou:permit-analysis` pick
up whatever gets downloaded here.

> **Throttling is not optional.** SONRIS's Terms of Use prohibit automated access and
> describe a 7-day IP ban for detected bot-like behavior. Every request in this skill goes
> through `sonris_get.js`, which enforces a minimum delay (default 2.5s + jitter) and a
> per-run cap (default 200) automatically, plus a cap shared by every run and session (20
> requests per 10 minutes, 60 per hour, 150 per day; exit 6). Requests made through Claude in
> Chrome count toward the same caps: log them first with `sonris_count.js <n>`. **Do not lower `--throttle` or
> raise `--max` "to go faster."** A handful of well-targeted searches and a handful of document
> downloads is the normal shape of a research session here; if a task is starting to look
> like it needs hundreds of documents, stop and point the user at SONRIS's paid Data
> Subscription Service instead of grinding through it request-by-request.

## Step 0 — check the local case file first

Before any network call, check whether the documents already exist on disk (a prior
download, a party's own filing, an OCR'd copy from a comment letter):

```bash
rg -il -e "sonris" -e "dDocname" -e "UIC CLASS VI" -e "<well/operator name>" .
```

If the case directory already has the SONRIS documents needed, use those — say so
explicitly rather than re-downloading.

## Step 1 — resolve inputs

- If given a company name instead of an operator code, run `bayou:sonris-operator-lookup`
  first.
- Confirm a session: `node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js --check`.
  If none, walk the user through `bayou:sonris-session` before continuing. If the user
  pastes a "Copy as cURL" capture, save it to a scratch file, load it with `--curl-file`,
  then delete the file. It holds their cookies. Never echo cookie values back.
- If given a coastal use permit number (`P2026nnnn`), use the recipe under "Coastal use
  permits" below.

## Step 2 — build the search

Two paths, prefer the first:

**A. A user-pasted SONRIS results URL** (`.../document_access/findalldocumentsresults?p22_query=...&cs=...`)
— if the user already ran a search in their own browser and copied the URL, use it
as-is via `sonris_get.js`. Its `cs=` checksum is valid for that exact query only (see
`references/sonris-vocabulary.md`) — don't try to edit the query string and reuse the
checksum.

**B. Constructed `idx`/`val` search** — build one URL per known field (see
`references/sonris-vocabulary.md` for the confirmed/hypothesized field list):

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_get.js \
  --url "https://sonlite.dnr.state.la.us/ords/r/sonris/ucmsearch/finddocuments?idx=xOperatorCode&val=H1166" \
  --throttle 2500
```

**Batch every search for a step into one call** (`--url-file`, one URL per line). With the
browser transport, each `sonris_get.js` run opens one visible Chrome window. One call per
URL from a shell loop means a window opening and closing every few seconds, which looks
machine-like to the site and risks crash dialogs for the user. To keep each search's
HTML, add `--out-dir <dir>`; searches are saved as `search_<idx>_<val>.html`.

**Only one `idx`/`val` pair per request is confirmed to work.** For a multi-condition
search (operator + parish + doctype, matching what the user's own example search does),
run one request per condition and **intersect the results client-side** by matching
`dDocname` values across the result sets, rather than assuming the URL accepts repeated
params — see the vocabulary reference for why.

## Step 3 — parse results

The result page's structure hasn't been formally documented (see the vocabulary
reference); the reliable extraction heuristic is to pull every `dDocname=` value out of
the returned HTML, since SONRIS's own document links always embed it:

```bash
python3 -c "
import re, sys
html = sys.stdin.read()
ids = sorted(set(re.findall(r'dDocname=([A-Za-z0-9_.-]+)', html)))
for i in ids:
    print(i)
"
```

Pull whatever title/doctype/date text sits near each match in the surrounding HTML too —
inspect a real result page once per session to confirm the row structure hasn't drifted,
rather than assuming a fixed column layout.

If a search returns zero `dDocname` hits, don't assume "no documents" — first check
whether the response is actually the CAPTCHA page (`sonris_get.js` should have already
caught this and exited 2, but verify) or a Cloudflare/edge block that slipped through as
an empty-looking body (exit 3 or 5 — see `bayou:sonris-session`'s exit-code table) before
reporting an empty result to the user.

## Step 4 — download

Direct document bytes are at `dnrservices/redirectUrl.jsp`:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_get.js \
  --url "https://sonlite.dnr.state.la.us/dnrservices/redirectUrl.jsp?dDocname=<id>&showInline=True" \
  --out-dir . --throttle 2500
```

**Fetch the first document on its own and run `file` on it.** Request the rest only if it
reports a PDF (or the expected format), not `HTML document`. On 2026-11-23 a batch of 17
"downloads" were 601-byte HTML stubs and nobody noticed. Then put **all the remaining downloads
in one run** with `--url-file`; don't call `sonris_get.js` once per document. Default
output directory should be the current case-file directory unless the user names another,
matching the existing `~1.pdf`-style convention already used for hand-downloaded SONRIS
files in these folders.

If the user asks to "download all" on a large result set, warn them first how many
documents that is and confirm before running — mirrors `bayou:ldeq-edms-download`'s
batching warning, even though this flow has no per-batch CAPTCHA (just the throttle).

## Coastal use permits (CUP number → site)

The OCM semi-monthly status reports and the parish notices give only applicant, parish and
CUP number. To find where a permit is, read its AUTHORIZATIONS document. Confirmed
2026-10-07:

1. **Search by permit number.** `idx=xRefNum&val=<CUP number>` (for example
   `P20260443`) returns that permit's documents. Types seen: OUTGOING CORRESPONDENCE,
   INTERNAL COMMENTS, AUTHORIZATIONS, NEEDS / ALTERNATIVES REVIEW, APPLICATION PLATS
   REVISIONS. Put all the permits' searches in **one** `sonris_get.js --url-file … --out-dir
   <dir>` run.
2. **Pick one document per permit:** the newest AUTHORIZATIONS row's Content Id
   (`dDocname`), else the newest APPLICATION. Don't download everything.
3. **Download one pick alone and check it with `file`, then the rest in one run**
   (`redirectUrl.jsp?dDocname=<id>&showInline=True`).
4. **Read the site:**
   `pdftotext -layout <file> - | rg -i -m3 -A2 "^LOCATION:|^DESCRIPTION:"`.
   `LOCATION:` gives lat/long, parish and section/township, and `DESCRIPTION:` gives the
   work.

**Older permits (confirmed 2026-11-01 on P20070461, a 2007 application).**
- **Image-only scans.** Documents scanned in the 2009 back-file load (indexed 2009, often
  with 6-digit Content Ids) have no text layer, so step 4's `pdftotext` returns nothing.
  Check with `pdftotext f.pdf - | wc -c`. OCR them with `bayou:document-ocr`. Chronologies
  and code sheets are partly handwritten, and Azure Document Intelligence read them far
  better than tesseract. Label handwritten readings as machine readings.
- **"AUTHORIZATIONS" doesn't mean approved.** On an old permit the newest AUTHORIZATIONS row
  can be a "WITHDRAWAL LETTER" or a "no permit required" determination. Read the row's
  description column before calling a permit issued.
- **A withdrawal can carry a federal objection.** A withdrawal letter can double as the
  State's objection under the federal Coastal Zone Management Act, which bars the Corps from
  issuing its permit. Quote the stated basis. P20070461's objection was "based on the lack of
  information", not on the merits.
- **Follow the enforcement trail.** An "OUTGOING LETTER FROM ENFORCEMENT" or a CHRONOLOGY row
  points to a violation number (`E<yyyy><nnn>`). The violation is usually closed by a separate
  after-the-fact CUP with its own `P` number, which is named in the enforcement letter or
  chronology. Search that number by `xRefNum` too. Its AUTHORIZATIONS document lists the
  unpermitted work, the mitigation and the penalty. For P20070461 that permit was P20090014.
- **Results come newest first, 20 to a page, and a saved search holds only page 1.** Check
  the pagination label in the HTML (`a-IRR-pagination-label`, e.g. "1 - 20 of 43") before
  calling a list complete. An old permit's APPLICATION, plats and the State's own field
  report are usually past row 20. In P20090805 the Biological Investigation Report (the
  State's wetland acreage) was row 29 of 43. The interactive report's "Rows" selector
  (`#DR_IR_row_select`) goes up to 50, which shows most permits on one page. `sonris_get.js`
  can't page an APEX report. The tested way (2026-12-27) is the user's own browser through
  Claude in Chrome:
  1. **Count first.** Run `node ~/.claude/plugins/bayou/skills/sonris-session/sonris_count.js <n>`
     and go ahead only on exit 0 (5: blocked, stop and tell the user; 6: over the cap, wait).
     Opening a search URL is 2 requests. Each "Rows" change, pager click, filter or search is 1.
  2. Open the search URL (it loads without a CAPTCHA if the user has passed one recently).
     Set the selector to 50, dispatch `change`, wait about 8 seconds, and read the rows from
     `table.a-IRR-table tr`. The Pages column is the document's page count.
  3. **Jump, don't page through.** On a list of hundreds, set the Next button's
     `data-pagination` to `pgR_min_row=<N>max_rows=50rows_fetched=50` (Next button:
     `.a-IRR-pagination button`) and click it. One request lands on row N. Go straight to the
     rows around the authorization date. Opening the URL again resets this and any filter.
  4. The report's search box finds words such as `AUTHORIZATIONS`, but not dates:
     `07/22/2024` returned no rows on a list that has that date.

  Then download the new `dDocname`s with `sonris_get.js --url-file` as usual.

If a step stops with exit 4 (the browser window died), resume from the
`sonris_resume_<ts>.txt` it writes once the cause is known. Don't relaunch in a loop.

**Finding the State's reasons for a CUP decision (2026-12-27, nine contested CUPs).**
- **No document type marks the decision.** P20200134's 32-page Basis of Decision is filed as
  "EXTERNAL COMMENTS" with no description, the same as a commenter's letter. Look for an
  EXTERNAL COMMENTS row dated within a few days of an AUTHORIZATIONS row, with a page count that
  matches any figure a court ruling or petition gives. Until the document is opened, it is a
  candidate: a request for reconsideration can have the same date range and length.
- **AUTHORIZATIONS can be a determination that no permit is required**, with the basis of decision
  inside it (P20201021, 12/17/2021).
- **The reasoning may be in other rows.** That determination relies on a separate Basic Findings
  and Guideline Conformance Checklist and a needs and alternatives review. Look for a
  NEEDS / ALTERNATIVES REVIEW row before the authorization. P20160166's 9-page review records a
  design change that its decision leaves out. The checklist (INTERNAL COMMENTS, 7 pages) is a
  tick-box form: all seven opened had no reasoning in them.
- **To find out whether comments changed the permit**, follow
  `skills/comment-uptake/references/coastal-use-permits.md` (`bayou:comment-uptake`).

**Identifying an unfamiliar number (2026-11-29).** Search-result rows can leave Applicant Name
empty. To learn whose file a `P` number is, download one letter: a Local Concern or
authorization letter names the applicant and site; an "APPLICATION CHECKLIST" may not.
`xRefNum` also takes violation numbers (`E<yyyy><nnn>`); the "REPORT FORM FOR POSSIBLE LCRP
VIOLATIONS" gives the party, lat/long and the work.

**Conditions in other permits.** An authorization lists its operating conditions. P20230831
(Terrebonne, 2023) carries a Chitimacha discovery-notification condition, a model for asking
for the same on a site OPC's GIS flags.

Other searches tried on 2026-10-07, and why they don't enumerate CUPs:
- `xApplicantName=ENTERGY LOUISIANA, LLC` returned "No documents found". The match is
  exact and the stored form differs.
- `xParishCode=45` returns mostly Class VI documents.

## State leases and operating agreements

State mineral leases, State Agency Leases and the CCS operating agreements (`CS01A` … `CS006`)
are indexed by `idx=xstateleasenum`. Get the exact value from `bayou:la-state-lands lease <id>`
(SL numbers are zero-padded to five digits), which also gives the operator for a CS number.
The executed CCS agreements are posted outside SONRIS, so `la-state-lands get` fetches them
without a session.

## Step 5 — hand off

Once files are down, offer:
- `bayou:document-ocr` for any image-only scan (check `pdftotext file.pdf - | wc -c` — a
  near-zero byte count means it's a scan needing OCR, same check already used on
  `Resolution LA Mineral and Energy Board.pdf` in this case directory).
- `bayou:permit-analysis` once the set is text-readable.

## Presenting results

Table: `dDocname` | Title | Doctype | Date | Saved path (once downloaded). Note the
operator/well/parish the search was scoped to, and whether results came from a
user-pasted URL or a constructed `idx`/`val` search.

### Citation format

> SONRIS document `<dDocname>`, "<title>" (<doctype>, <date if known>), operator
> `<code>`, source: [sonlite.dnr.state.la.us](https://sonlite.dnr.state.la.us) (retrieved
> 2026-08-15, session-authenticated).

## Troubleshooting

- **`sonris_get.js` exits 2** — no valid session (missing or no longer carries the
  `SONRIS_CAPTCHA2.0` cookie); re-run `bayou:sonris-session`, then resume from wherever
  the batch stopped (don't restart a large download from scratch).
- **`sonris_get.js` exits 3** — a challenge page or the wrong content came back, **not** a
  session problem. Stop and read it before sending anything else.
- **`sonris_get.js` exits 5** (429/502/504/52x) — the IP is blocked or rate-limited. Send
  nothing more to SONRIS and follow "A 502, 504 or 52x means blocked" in `bayou:sonris-session`.
- **`sonris_get.js` exits 6** — the shared request cap is reached. It prints when the next
  request is allowed; resume from the `sonris_resume_<ts>.txt` it wrote after that time.
- **Zero results for a known-good operator** — double check the operator code (not the
  company name) is what's in `val=`, and that `idx=` field casing/name is right per the
  vocabulary reference; try the DCE Class VI page or `bayou:la-class-vi` as a
  cross-check if the operator is CCS-related.
- **`sonris_get.js` exits 4 / "Google Chrome quit unexpectedly" dialogs**: the visible
  browser window crashed or was closed. See `bayou:sonris-session` Troubleshooting. Check it
  offline before spending more SONRIS requests.
- **A downloaded file is 0 bytes or looks like an HTML error page, not a PDF** —
  `sonris_get.js` catches this itself from the body's first bytes (exit 3, file not written,
  run stopped). If one slips through anyway, confirm with `file <path>`.

$ARGUMENTS
