# Components and schema

## campaign.json

| Field | Required | Notes |
|---|---|---|
| `title` | yes | Short name for the docket and the browser tab ("Smith Road rezoning") |
| `place` | | Town or area, shown under the title in the docket |
| `headline` | yes | The page's h1: what's at stake in the reader's terms |
| `lede` | | One or two sentences under the h1 |
| `summary` | yes | One line for the docket and link previews |
| `decided_by` | | The body that decides ("Planning & Zoning Commission, then Parish Council") |
| `case` | | Case, permit or docket numbers |
| `status` | yes | `open` (action open now), `pending` (decision pending), `watching`, `won`, `lost`, `closed` |
| `status_text` | yes | Short status in plain words ("Comment period closed; Corps decision pending") |
| `status_detail` | | One or two sentences for the status box on non-open pages |
| `status_checked` | yes | YYYY-MM-DD the status was last confirmed. Not the build date |
| `og_image` | | Path under the campaign folder (`img/og.jpg`); 1200×630 works best |
| `share_text` | | The line people copy into Nextdoor; include the date and the ask |
| `notice` | | `{kind: zoning\|agency, title, subtitle, rows: [[label, value], …]}`. The build appends the hearing date/place or comment deadline from `action` |
| `action` | | The primary action (below) |
| `secondary_actions` | | More actions, rendered after the body (an email option for people who can't attend) |
| `extra_scripts`, `extra_styles` | | Per-page assets, such as a Leaflet map. Pin exact versions |
| `layered` | | `false` skips the layering warnings (ported pages) |
| `hidden` | | `true` keeps a page built but out of the docket |

### action

| Field | Notes |
|---|---|
| `type` | `hearing`, `comment`, `email`, `watch`, `none` |
| `deadline` | `YYYY-MM-DDTHH:MM` local time. Required for `hearing` and `comment`. A past deadline fails the build |
| `date_confirmed` | `false` until the posted agenda or legal notice confirms the date. While false, the date reads "expected" and no calendar file is made |
| `body` | Who's meeting or receiving comments |
| `where` | Street address of the meeting; produces a "Get directions" link |
| `ask` | The ask in one sentence |
| `how` | Steps, rendered as a numbered list (they're a sequence) |
| `note` | One line of caveat ("We'll confirm when the agenda posts") |
| `portal_url`, `portal_label` | An agency's online comment form |
| `comment` | `{to: [emails], subject, template: "comment.txt", label, email_label}` |
| `heading` | Overrides the default panel heading |
| `calendar_title`, `duration_hours` | For the `.ics` file |

The notice and the primary action render together in `.hero-act`: side by side on wide
screens, stacked (notice first) on phones. A hearing or comment action next to a notice
leaves out its own When/Where lines, because the notice already shows them. Keep `ask` to one
sentence; put the fallback ask in the last `how` step so the main ask stays near the top on
a phone.

## body.html vocabulary

Plain HTML fragments. No inline styles, no per-page `<style>`.

**Prose with a source** — use on every factual claim:
```html
<div class="claim">
  <p>The developer's drainage study covers 515.6 acres as commercial and light industrial use.</p>
  <p class="source">Applicant's Drainage Impact Study, 9/30/2026, §2.1</p>
</div>
```

**What it would allow** — the uses a zoning district or permit would allow. Violet
because it's what's proposed:
```html
<section class="allows">
  <h3>What M-2 allows</h3>
  <ul><li>Refining and chemical processing</li></ul>
</section>
```

**Short version** — the first section of a layered page: one spine sentence, then at most
three reasons, then one figure. A numbered list is allowed because the reasons are read as a
set; keep the numbers quiet.
```html
<h2>The short version</h2>
<p class="spine">One sentence a neighbor could repeat.</p>
<ol class="reasons">
  <li><h3>Reason, as a claim.</h3><p>One or two sentences.</p>
      <p class="source">Document, section</p></li>
</ol>
```

**Evidence block** — every claim not needed to act goes in a closed `<details>`. The summary
is the finding, a complete claim of four or more words. Never "Learn more" or "Technical
details". `.claim` sidenotes work inside it.
```html
<details class="evidence">
<summary>The developer's consultant mapped 65 acres of wetland inside the M-2</summary>
<div class="claim"><p>…</p><p class="source">…</p></div>
</details>
```

**Known / not answered**:
```html
<div class="known-unknown">
  <div><h3>On the record</h3><ul><li>…</li></ul></div>
  <div><h3>Not answered</h3><ul><li>…</li></ul></div>
</div>
```

**Timeline** — only for a real dated chronology:
```html
<ol class="timeline">
  <li><time datetime="2026-10-08">Oct. 8</time> Commission votes 7–0 to recommend.</li>
</ol>
```

**Figure**:
```html
<figure><img src="img/site-map.jpg" alt="What the image shows, specifically">
<figcaption>Caption. Source: …</figcaption></figure>
```

**Quote** — `<blockquote>` with the source in a following `<p class="source">`.

**Meeting clip** (from `meeting-clips`): one per page, near the reason it supports. The poster is
a frame from the render saved under `img/` (never YouTube's own thumbnail, which would be a
request to Google on page load). Without JavaScript the poster is a link to the Short; with it,
a click swaps in the youtube-nocookie player. The caption names the body and date and links the
official recording at the moment shown, and a closed evidence block lists every line in the clip
with its timestamped official link (`make_clip.py describe` drafts them).
```html
<figure class="clip">
  <a class="clip-facade" href="https://www.youtube.com/shorts/VIDEO_ID" data-youtube="VIDEO_ID">
    <img src="img/clip-vote.jpg" alt="Commission vote, with the vote count on screen" width="1080" height="1920" loading="lazy">
    <span class="clip-play">Play the clip (opens YouTube)</span>
  </a>
  <figcaption>Planning Commission, Dec. 3. <a href="OFFICIAL_URL?t=2485">Full recording at 41:25</a>.</figcaption>
</figure>
<details class="evidence">
<summary>What was said in the clip, with links to the official recording</summary>
<ul><li><a href="OFFICIAL_URL?t=2485">41:25</a> Commission chair: "…"</li></ul>
</details>
```

**What to say** — for a comment or hearing action, two sections in SAFE order
([lay-comment](../../../references/lay-comment.md)):
- `<h2>What to say</h2>`: "Pick one point" with a `<ul>` of three to five plain-language points; put the rest in a closed evidence block titled "More points to make". Each
  point has a bold label and a sentence a person could say, and each comes from the
  fact base. Follow it with the simple version as a `<blockquote>` that matches
  `comment.txt`.
- `<h3>Keep it SAFE</h3>`: the top three overstatements to avoid, each with the accurate
  version. The full list goes in an evidence block.

```html
<h2>What to say</h2>
<p>Keep it SAFE: <strong>S</strong>ay who you are, <strong>A</strong>sk, one
<strong>F</strong>act from below, and your own <strong>E</strong>xperience.</p>
<ul><li><strong>The pond can't drain.</strong> "…"</li></ul>
```

Headings in the body start at `h2`. The build supplies the h1, notice, action panel,
share block and docket; don't hand-write those.
