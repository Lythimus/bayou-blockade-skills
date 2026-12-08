---
name: campaign-site
description: "Build and maintain a small static campaign website (raw HTML plus a stdlib Python build, deployed by rsync to shared hosting) whose job is to get residents to act on a permit, rezoning or financing fight — file a comment, speak at a hearing, email a decision-maker. Features one active campaign on the homepage with a notice-style hero and an action panel (calendar file, directions, editable sample comment with mailto and copy), keeps a docket of every other campaign and its status, and has an About page. Pages are layered: one spine and a few reasons visible, the technical evidence in closed expandable blocks. Use to start a site, add or feature a campaign, update campaign statuses, port an old hand-written campaign page into the template, or build, preview and deploy. Deploy is dry-run by default and always needs the user's confirmation."
argument-hint: <new-campaign|tighten|feature|update-status|port|build|deploy> [slug] [--project <path>]
allowed-tools: Read, Write, Edit, Glob, Grep, Bash, AskUserQuestion, Skill
metadata:
  freshness-cadence: "annual"
  freshness-watch: "shared-host rsync/SSH behavior; pinned CDN asset versions; calendar-file and mailto conventions"
---

# bayou:campaign-site — the campaign website

A campaign site in this style is a folder of plain files that an LLM can read, edit and
rebuild without a CMS:

```
<site>/
  site.json        name, https base_url, mailing-list URL, active campaign, nav, redirects
  CLAUDE.md        this site's voice, guardrails and identity (not in this skill)
  build.py         src/ -> dist/, with checks; stdlib only
  deploy.sh        rsync dist/ to the host; dry run unless --go
  fetch_fonts.sh   self-hosted fonts (run once, needs network)
  textdiff.py      visible-text diff for ports
  src/layout.html, src/about.html, src/assets/{site.css,site.js,fonts/}
  src/campaigns/<slug>/{campaign.json, body.html, comment.txt, img/}
  dist/            output; gitignored; the only thing ever uploaded
```

Templates for every file are in `templates/` beside this file. Read before working:
- [references/design.md](references/design.md) — tokens, type, layout, and the
  anti-patterns that make a page read as generated. Extend the system; don't restyle it.
- [references/narrative.md](references/narrative.md) — one spine, three layers, triage and
  the tests a page must pass. Read before writing or tightening any body.
- [references/components.md](references/components.md) — the HTML vocabulary for
  `body.html` and the `campaign.json` schema.
- [references/content-guardrails.md](references/content-guardrails.md) — the
  pre-publish checklist. Run it on every page before deploy.
- [references/hosting.md](references/hosting.md) — shared-hosting deploy, backups,
  redirects.

## Locating the site

Read `~/.claude/bayou-credentials.md` for `CAMPAIGN_SITE_ROOT` (local path to the site
folder), `CAMPAIGN_SITE_SSH_HOST` and `CAMPAIGN_SITE_REMOTE_ROOT`. If they're missing,
ask the user and add them under a `## Campaign site` section. Then read the site's own
`CLAUDE.md` and `site.json` — site identity, voice and who runs it live there, never in
this skill (the bayou repo is public).

## Workflows

### new-campaign <slug> --project <path>
1. Read the project's `PROJECT.md` and its vetted public fact base: the claim ledger its
   `CLAUDE.md` names (for example `campaign/fact-base.md`; [project layout](../../references/project-layout.md)), using only entries cleared for public use. If the project has no vetted fact base, stop and say so:
   a public page needs one. Read any finished posts or emails for the campaign
   (`nextdoor-campaign`, `kit-dissemination` output) so the page uses the same framing
   and the same ask.
2. Copy `templates/src/campaigns/_example/` to `src/campaigns/<slug>/` and fill
   `campaign.json` (schema in components.md). Choose one primary action. The action is
   the point of the page: date, place, the ask in one sentence, and steps.
3. Write the spine sentence ([narrative.md](references/narrative.md)). Then draft a triage
   table of fact-base items: visible (at most three reasons), evidence, or cut. Show it to
   the user before writing the body.
4. Write `body.html`: the visible layer first ("The short version", what to say, the top
   don't-say rules), then each remaining claim in a closed `details.evidence` block whose
   summary states the claim. Every factual claim keeps a `source` sidenote.
5. Write `comment.txt` when there's a comment or email action. Write it short, in the SAFE
   order from [lay-comment](../../references/lay-comment.md): blanks for name and address,
   the ask, one fact from the record, and a slot for a sentence of the reader's own. Build
   the page's "What to say" list (three to five visible points, the rest in a closed "More
   points" block) and its "don't say" list (top three visible, full list in evidence) from the
   same reference. Venue-specific content, such as LDEQ's mailing-address rule or a hearing
   request, goes under the letters. The letters themselves don't change.
6. Build, preview, run the guardrails checklist (including Editorial), show the user.

### tighten <slug>
Re-triage an existing page that has grown into a wall. Read the page and the fact base,
write the spine, and show the user a table of every section: visible, evidence or cut, with
the reason. Edit only after they approve it. Move claims into evidence blocks verbatim, then
run `textdiff.py` against the live page and confirm every moved claim survived; wording
changes should be limited to the short version, the lede and the comment text.

### feature <slug>
Set `site.json` `active` to the slug. The previously featured campaign keeps its URL
(`/campaigns/<old>/`) and moves to the docket. Update the old campaign's `status`,
`status_text`, `status_checked` and its action (a past deadline fails the build).

### update-status
For each campaign, read its project's `PROJECT.md` (path in the site's `CLAUDE.md`
table or the user's portfolio) and draft `status`, `status_text`, `status_detail`.
Show the drafts as a table and get the user's confirmation for each one before
writing — summaries go stale, and an outcome claim ("approved", "withdrawn", "we
stopped it") must come from the user or a document, not from inference. Set
`status_checked` to today only for rows actually checked.

### port <old-page.html> <slug>
Rebuild an old hand-written page in the template. Ports keep their word-for-word rule and
are not layered: set `"layered": false` in `campaign.json` so the build skips the layering
warnings.
1. Copy the page's body copy into `body.html` word for word, mapping its layout to
   components. Drop inline styles, icon fonts, animations, and per-page CSS.
2. Don't rewrite vetted copy. If the page's call to action has expired, leave it and
   let the status box (from `status`/`status_detail`) say what's changed; set the
   action to `watch` or `none`.
3. Copy images into `src/campaigns/<slug>/img/` and fix paths.
4. Build, then `python3 textdiff.py <old> dist/campaigns/<slug>/index.html`. Show the
   user every wording difference beyond chrome and the status box.
5. Add `"<old URL>": "/campaigns/<slug>/"` to `site.json` `redirects`.

### build / preview
```bash
cd "$CAMPAIGN_SITE_ROOT" && python3 build.py
python3 -m http.server 8000 -d dist     # then open http://localhost:8000
```
The build fails on: a non-https `og:image`/`og:url`, a link to a missing local file, an
action whose deadline has passed, a missing required field, an unfilled placeholder.
It warns on statuses not checked in 60 days, on missing font files, on more than 900
words outside `<details>`, and on a `<summary>` that is a generic label or under four words. Fix the source
in `src/` or `site.json`; never edit `dist/`.

For a visual check, take screenshots at 375 px and 1280 px wide (Chrome tools, or
`/a11y-axe` if available for contrast). On a phone-width screen, the action panel's
date, place and ask must be visible without scrolling past background.

### deploy (outward-facing — always confirm)
1. Run the guardrails checklist on every changed page.
2. `./deploy.sh` (dry run). Show the user the itemized list.
3. Only after the user says to upload in this conversation: `./deploy.sh --go`.
4. After upload, `curl -sI` the homepage, each changed page, and each redirected URL.
First deploy to a host: run `./deploy.sh --backup` before anything else.

## Starting a new site
Copy `templates/` to the site folder, rename `site.example.json` to `site.json` and
`gitignore.example` to `.gitignore`, write a `CLAUDE.md` from `CLAUDE.md.example`,
`git init`, run `fetch_fonts.sh`, and add the three `CAMPAIGN_SITE_*` lines to the
credentials file. Then apply the brand:

1. Read `~/.claude/bayou-brand.md` with `Read`. If it doesn't exist, offer to copy
   `${CLAUDE_PLUGIN_ROOT}/bayou-brand.example.md` there with the user's group name and domain;
   its values are this template's, so nothing changes until they edit it.
2. Write each `palette` entry into the `:root` block of `src/assets/site.css` as `--<name>`.
   Keep each token's meaning from [references/design.md](references/design.md) when the hex
   changes, and check AA contrast for any colour used as text.
3. If `fonts` names other families than `overpass` and `source-serif-4`, change the slugs in
   `fetch_fonts.sh` and the `@font-face` rules and `--sans`/`--serif` in `site.css` to match.

The brand file is shared with `meeting-clips` (clip colours and fonts), so a colour or font
changes there first, then in `site.css`. `build.py` warns when a `site.css` token and the
brand palette disagree. Keep the site folder separate from research folders: deploy uploads
only `dist/`, but a clean repo keeps petition lists and records out of history too.

## No tracking
The site loads no third-party code: fonts are self-hosted, and there are no analytics, ad pixels
(Meta, Nextdoor, Google) or embedded trackers. A meeting clip uses the click-to-load facade in
[components.md](references/components.md): until the reader clicks, the page requests nothing from YouTube. A pixel would tell an ad platform which residents read
the health and exposure pages, and some readers work at the plant. Don't add one when asked to "grow
the list" or "build an audience". Count each channel's results with a distinct URL path or QR target
instead, and build ad audiences from consented sign-ups
(`${CLAUDE_PLUGIN_ROOT}/references/outreach-channels.md`).

## Related skills
- `bayou:nextdoor-campaign`, `bayou:kit-dissemination`: posts and emails should link
  to the campaign's permanent `/campaigns/<slug>/` URL, and share the page's ask.
- `bayou:press-kit`: flyer, door hanger, church bulletin, radio, event post and press
  release for the featured campaign, all read from its `action` block. `kit_lint.py`
  checks them, and any Nextdoor series, against that block, so update campaign.json first
  when a date or room changes.
- `bayou:hearing-turnout`: the day-one hearing, extension and notice-list letters.
- Copy that sends people somewhere follows [organizer-legal-risk](../../references/organizer-legal-risk.md)'s operating rules. The site is English;
  translated flyers and posts follow `${CLAUDE_PLUGIN_ROOT}/references/translation.md`.
- `bayou:public-comment`: a filed comment can be condensed into `comment.txt`.
- `bayou:hearing-prep`: its `--questions` output can feed the "how to speak" steps.
- `bayou:story-atlas`: quotes about the place come only from its `STORIES-public.md`
  (unpublished stories only with the teller's permission, burial places by parish), and still pass the fact checks
  in `references/content-guardrails.md`.
