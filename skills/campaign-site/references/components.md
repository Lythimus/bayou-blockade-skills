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

Headings in the body start at `h2`. The build supplies the h1, notice, action panel,
share block and docket; don't hand-write those.
