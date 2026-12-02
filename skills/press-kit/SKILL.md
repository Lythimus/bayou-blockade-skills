---
name: press-kit
description: One event, every format. From a campaign's campaign.json action block (date, time, place, ask) and its vetted fact base, drafts a flyer and door hanger laid out in the user's Canva account from their own templates and photos with no generative AI assets (or a plain PDF proof through headless Chrome), a church-bulletin notice, 15/30/60-second radio spots plus a community-calendar listing, a single event post for a Facebook group or Nextdoor, a press release and a media advisory, each ending in a "Facts used" list. kit_lint.py checks every piece against campaign.json (weekday matches date, date/time/place/ask present, numbers sourced, word and airtime budgets, plain language, no threat, obstruction, trespass or drone wording, nothing mistakable for an official notice, the fact base's "Don't say" list, translations carrying the same numbers) and also lints nextdoor-campaign output. Drafts only. Use when a hearing or comment deadline is set and it's time to get the word out beyond social media.
argument-hint: <campaign.json> [--fact-base <path>] [--pieces flyer,door-hanger,church-bulletin,radio,event-post,press-release,media-advisory] [--translate es,vi] [--out <dir>]
allowed-tools: Read, Write, Edit, Bash, Glob, Grep, AskUserQuestion, Skill, mcp__claude_ai_Canva__search-designs, mcp__claude_ai_Canva__search-brand-templates, mcp__claude_ai_Canva__copy-design, mcp__claude_ai_Canva__create-design-from-brand-template, mcp__claude_ai_Canva__get-brand-template-dataset, mcp__claude_ai_Canva__autofill-design, mcp__claude_ai_Canva__create-design, mcp__claude_ai_Canva__get-create-design-async-job, mcp__claude_ai_Canva__read-design, mcp__claude_ai_Canva__edit-design, mcp__claude_ai_Canva__create-upload-url, mcp__claude_ai_Canva__upload-asset-from-url, mcp__claude_ai_Canva__get-export-formats, mcp__claude_ai_Canva__export-design
metadata:
  freshness-cadence: "annual"
  freshness-watch: "Canva MCP tool names; mail and posting rules (18 U.S.C. 1725); legal-risk reference dates"
---

# bayou:press-kit — one event, every format

A hearing gets turned out by many small pieces saying the same thing: a flyer at the corner store,
a door hanger, two lines in a church bulletin, a radio calendar listing, one post in the
neighborhood Facebook group, an advisory to the local paper. This skill drafts all of them from one
source, so the date, time, place and ask can't drift between them, and lints them before anyone
prints.

**It drafts. It never posts, prints, emails a reporter or submits to a station.**

Bundled:
- `scripts/kit_lint.py`: checks pieces (and `nextdoor-campaign` output) against `campaign.json`
- `scripts/render.py`: plain proof (and no-Canva fallback) of the flyer, door hanger and bulletin insert as HTML and PDF
- `templates/print.html`: the print stylesheet
- `tests/test_kit_lint.py`: offline tests (`python3 -m unittest discover -s tests`)

Read first: `${CLAUDE_PLUGIN_ROOT}/references/organizer-legal-risk.md` (operating rules 1–7 bind
every piece) and `${CLAUDE_PLUGIN_ROOT}/references/community-information.md` (when a piece uses a
resident's account).

## How this relates to nextdoor-campaign

| | `press-kit` | `nextdoor-campaign` |
|---|---|---|
| Output | One event in many formats | A paced series of posts over weeks |
| Social piece | One event post (what, when, where, ask, link) for a Facebook group or Nextdoor | Five to nine posts, each pitched at an audience |
| Voice | The site's: plain, local, sourced, "we". Press pieces neutral | `toxic-truth-teller-style` by default |
| Profile | Not read. Identity and contact come from the site's `CLAUDE.md` and `site.json` | Read for narrative angles |

Both take date, time, place and ask from the same `campaign.json` `action` block, and
`kit_lint.py --nextdoor <posts.md>` checks the series against it too. For a series, use
`nextdoor-campaign`. Don't draft one here.

## Step 1: Inputs

- **`campaign.json`** for the campaign (a `bayou:campaign-site` page). The `action` block is the only
  source for date, time, place and ask. If there's no site, ask the user for those four, write them
  into a minimal `campaign.json` (`action.type`, `deadline`, `date_confirmed`, `where`, `ask`) in the
  output folder, and say so. If `date_confirmed` is false, every piece says "expected".
- **The site folder** (`site.json`, `CLAUDE.md`): group name, public contact, the "who runs this"
  rules (for Bayou Blockade: an informal group, not a nonprofit; no donation asks; contact
  joseph@bayoublockade.com).
- **The fact base** named in the site's `CLAUDE.md` campaign table. Every number and claim in a piece
  comes from it, and its "Don't say" section is read line by line.
- **Pieces wanted** (`--pieces`). The default is all of them for a first kit.

Check the date before drafting: `date -j -f "%Y-%m-%d" "<date>" "+%A, %B %-d, %Y"`. If the event is
past, stop.

## Step 2: Draft the pieces

Write one file per piece in `<out>/<slug>-press-kit/` (default `notes/` under the project root if present, else the project root, the folder that holds
`PROJECT.md`, else the current directory; [project layout](../../references/project-layout.md)). Each file starts with front matter and ends with a facts list:

```markdown
---
piece: flyer
lang: en
---
# Headline in the reader's terms

...

## Facts used
- 399 acres M-2 — Ordinance 2026-0340; Staff Report
- Thursday, Dec. 3, 6 p.m., 15045 River Road, Hahnville — Herald Guide legal notice, Nov. 5 and 12
```

Every number, date, time and address in the body needs a line in "Facts used", with its source after
an em dash. Radio copy spells numbers out, so the footer is the only place the linter sees them.

| Piece | Budget (plugin heuristic) | Must state | Notes |
|---|---|---|---|
| `flyer` | ≤ 150 words | date, time, place with street address, ask, group, a "not from the parish/agency" line | Headline in the reader's terms; date and time on their own `##` line; the campaign page URL. No seal, no "NOTICE" header, nothing styled like a legal notice |
| `door-hanger` | ≤ 90 words | same as flyer | Shorter; the top 2 in. is the knob hole |
| `church-bulletin` | ≤ 80 words | date, time, place, group | "Submitted by" the group. Never implies the church's or pastor's position. The user asks the church office; nothing is sent from here |
| `radio-15`, `radio-30`, `radio-60` | ≤ 37 / 75 / 150 words (about 2.5 words a second) | date, time, place, group; 30 and 60 also the ask | Numbers spelled as read ("six p.m."). Each station decides what it airs and under what rules. Don't assert any |
| `radio-calendar` | ≤ 60 words | date, time, place | Neutral listing (what, when, where, "the public may speak"), no ask: the version a community calendar will take |
| `event-post` | ≤ 180 words | date, time, place with address, ask | One post for a Facebook group or Nextdoor. Opening line through `nextdoor-campaign/scripts/preview_subject_line.py`. Link the permanent `/campaigns/<slug>/` URL, not the homepage. The group's own posting rules apply |
| `press-release` | 250–700 words | date, time, place, group, contact | Neutral news style; headline, dateline, lede with the event, one or two sourced facts, a quote marked `[Spokesperson quote: the user writes this]`, contact, `###`. Never a quote attributed to a person who didn't give it |
| `media-advisory` | ≤ 250 words | WHAT / WHEN / WHERE lines, address, group, contact | WHO and visuals optional ("residents speaking at the public microphone"). Not the press release |

The voice for flyer, door hanger and event post is the site's (`CLAUDE.md` "Voice"): plain, local,
"we", "do it in the right order", not "no industry". Apply `bayou:toxic-truth-teller-style` only if
the user asks for it by name, and never to the press release, advisory, bulletin or radio.

When the action is a comment or email, a flyer or event post that has room can carry the four
SAFE lines from [lay-comment](../../references/lay-comment.md): Say who you are, Ask, one Fact, your
own Experience. They take about 25 words, so a door hanger usually can't fit them. A translated
piece carries the four sentence starters, not the letters.

The ask in each piece is the `action.ask`, shortened if needed but not changed. A piece that can't
fit the ask (a calendar listing) leaves it out rather than rewording it.

## Step 3: Lint

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/press-kit/scripts/kit_lint.py \
  --campaign <site>/src/campaigns/<slug>/campaign.json --site <site> \
  --fact-base <fact-base.md> <out>/<slug>-press-kit/*.md [--nextdoor <posts.md>]
```

Fix every ERROR, then rerun. Errors cover:
- a weekday that doesn't match its date;
- a missing date, time, place, address or ask;
- a number with no source line;
- over budget;
- an acronym outside ej-meme's allowlist plus the campaign's own zoning codes (`--allow` adds
  more);
- threat, obstruction, trespass or drone-invitation wording. The group name "Bayou Blockade" is
  exempt; "block the road" is not;
- "public notice" styling on printed pieces, or a missing "not from the parish" line;
- a donation ask;
- an endorsement implied in a bulletin;
- a "Don't say" phrase;
- an unconfirmed date without "expected";
- an event already past;
- translation numbers that differ from the English piece.

Read every WARN. The list of "Don't say" items that can't be phrase-matched is printed at the end.
Check each of those by reading. The phrase match only catches the fact base's own wording, not a
paraphrase of it.

## Step 4: Design the print pieces in Canva, with no generative AI assets

The flyer, door hanger and bulletin insert are laid out in the user's Canva account through the Canva
MCP tools. The linted markdown is the copy. Canva handles only the layout.

**No generative AI assets, ever.** Never call `generate-image`, `generate-design`,
`generate-design-structured`, `create-design-from-candidate`, `remove-background`,
`separate-image-layers` or `create-video`; none is in this skill's allowed-tools. Never accept an AI-generated photo,
illustration, icon, background or "magic" element a design tool offers. Never use AI to rewrite the
copy: the text that goes in is the linted text, word for word. Images come from three places only,
and each one's source is written down:
- photos the user or a resident took and agreed to share (under `community-information.md`: no
  recognizable people without permission);
- public-record images with their source (a parish map, an agency exhibit);
- the campaign's own `og_image` or site images.

No company or agency logos (`ej-meme/references/tone-and-boundaries.md`). A plain type-only layout is
always acceptable and is often the strongest.

Route, in order of preference:
1. **The user's own template or a past flyer.** Find it with `search-designs`, or with
   `search-brand-templates` if the account has brand templates. Make a copy (`copy-design` or
   `create-design-from-brand-template`), or use `autofill-design` where the template has data fields.
   Then replace the text with `edit-design` (`find_and_replace_text` / `replace_text`) from the linted
   piece. This route adds no new imagery.
2. **No template, and only with the user's yes.** Canva has no tool that opens a blank page:
   `create-design` *generates* a layout from a brief. Its schema, read 2026-11-20, describes it as
   "Generate a new Canva design from a written brief", so this route uses Canva's AI for the layout
   and must be swept afterward. Tell the user that before calling it, and offer route 3 instead.
   - Call it with format "Flyer (Portrait US Letter)" (or a custom door-hanger size), the user's
     photos as `references`, and a brief that gives the exact copy and says "use only the supplied
     text and images; no generated, stock or AI imagery; no illustrations; type-only if no image is
     supplied."
   - Generation can still add elements and rewrite the text. Before the user sees the design, run
     `read-design` and remove every image, icon or graphic the user didn't supply, with `edit-design`
     `delete_element`. Plain shapes and colour blocks may stay. If a generated element can't be told
     apart from a supplied one, delete it.
   - Then set every text box back to the linted copy (`replace_text`), so no generated wording
     survives.
   - `import-design-from-url` is not a way around this: it takes only an already public URL, and its
     terms forbid hosting a local or generated file to make one.
3. **Canva not connected, or the user declines:** fall back to `scripts/render.py` (below).

Route 1 is the default. On a copy of the user's design, `edit-design` can also build a fresh layout
with no generation: `add_page`, `add_text`, `insert_shape`, and `insert_fill` with an uploaded photo.

Upload a user's photo with `create-upload-url` (a local file) or `upload-asset-from-url` (a public
URL). Use `edit-design` only in a transaction. Show the user the preview and get a yes before
`commit`, because a commit can't be undone.

After the user approves, `export-design` as PDF (letter for the flyer). Then run `kit_lint.py` again
on the markdown, and read the exported PDF against it. Text retyped or reflowed in Canva can drop the
"not from the parish" line or garble a date, so check those two by eye. Keep the Canva design link,
and a list of every image with its source, in the hand-back.

**Proof and fallback: `render.py`.**

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/press-kit/scripts/render.py <out>/<slug>-press-kit/flyer.md
```

This writes a plain type-only `flyer.html` and, with Chrome, `flyer.pdf`: letter for a flyer,
4.25 × 11 in with a knob-hole guide for a door hanger, half-letter for a bulletin insert. The facts
list prints small at the foot as "Sources" (`--no-sources` drops it). Use it as the review proof
before Canva, and as the printable piece when there's no Canva. It should be one page, with the date
readable from across a room and no text under the knob hole.

## Step 5: Translations (`--translate`)

Follow `${CLAUDE_PLUGIN_ROOT}/references/translation.md`. In short:
- Use the languages `bayou:hearing-turnout`'s `turnout.py languages` flags.
- Translate one file per piece: `flyer.es.md` with `lang: es` in its front matter.
- Each translation stays a DRAFT, and `render.py` prints a red DRAFT TRANSLATION band on it, until a
  fluent reader's name goes in `reviewed_by:`.
- Lint the English and the translations in one run. Each translation must carry the same numbers as
  its English piece. A numbered month ("tháng 12") must match the English month, and the street
  address stays as written. The linter warns on the church word for "Parish" (*giáo xứ*,
  *parroquia*).
- Letters to agencies stay in English.

## Step 6: Review pause, then hand back

Stop and show the user the lint result and the proofs. Don't build the Canva designs or the
translations until they've read the English.

Hand back:
- the folder;
- the lint summary;
- the Canva design links, with every image's source;
- for each piece, where it goes and who decides:
  - **Door hangers** go on the door handle or under the mat, never in or on a mailbox (18 U.S.C.
    1725). Distributors stay on public sidewalks and leave a property when asked.
  - **Flyers** go on public boards and in businesses that say yes.
  - **Church bulletins** go to the church office.
  - **Radio:** stations and community calendars decide what they air.
  - **The event post** goes to the group's admins if the group requires approval.
  - **The press release and advisory** go to reporters the user knows, from the user's own email.
- Check local handbill and canvassing rules: `organizer-legal-risk.md` lists them under "Not
  verified". In St. Charles, use `scp-civics:scp-ordinances`.

## Limits

- Budgets are the plugin's heuristic, not a station's or platform's rule.
- The linter is mechanical. It doesn't know whether a sourced claim is fairly stated, whether a
  photo shows someone recognizable, or whether a translation is right. A person reads every piece.
- Canva's design generation can add elements nobody supplied. Step 4's `read-design` sweep is
  the control, and it depends on someone looking.
- `render.py` uses system fonts. A translation into a script those fonts lack (Khmer, Lao) needs a
  font installed and a proof checked by eye.

$ARGUMENTS
