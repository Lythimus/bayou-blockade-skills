# Design system

The site exists to get a neighbor to act. Its look comes from the material of the fight
itself: the zoning sign staked on the property, the legal notice in the parish paper,
the land-use map, the agency docket. The audience arrives from Nextdoor or an email on a
phone, and many readers are older. The page should read as a civic notice put together
by residents, not as a startup landing page.

## Tokens

| Token | Hex | Meaning |
|---|---|---|
| `--survey` | `#EDF0EC` | Page background: cool survey-paper grey-green |
| `--paper` | `#FFFFFF` | Panels that hold an action or a record |
| `--bayou` | `#12343B` | Text, rules, buttons |
| `--bayou-soft` | `#4A6268` | Sources, captions, secondary text |
| `--industrial` | `#6B3FA0` | Land-use-map violet: what is proposed (industrial zoning, the plant) and focus rings |
| `--residential` | `#F2C230` | Land-use-map yellow: the notice-sign field. Background only, never text |
| `--deadline` | `#C3202F` | Dates and deadlines only |
| `--cane` | `#5E7F3A` | Land, wetlands, outcomes won |
| `--rule` | `#C9D1CC` | Hairlines in the docket and sidenotes |

Color carries meaning. Don't use violet for decoration or red for emphasis that isn't a
date.

The hexes above are the template's. A site's own values live in `~/.claude/bayou-brand.md`
(`palette`, keyed by these token names; template in `bayou-brand.example.md` at the plugin
root), which meeting clips read too. The meanings in this table stay fixed when the hexes
change.

## Type

- **Overpass** (highway-sign lettering, OFL) for the notice, headings, navigation,
  buttons, the docket.
- **Source Serif 4** (OFL) for body copy, 18 px base, line-height 1.6, measure about
  66 characters (`--measure: 40rem`).
- Scale: 1.25 ratio (`--step--1` … `--step-4`).
- Both are self-hosted from `src/assets/fonts/` (`fetch_fonts.sh`). The site makes no
  third-party font or icon requests.

## Layout

- Left-aligned single reading column; `main` max 62rem.
- Order on a campaign page: status box (if not open) → h1 → lede → **notice** →
  **action panel** → body → secondary actions → share.
- On wide screens, `source` sidenotes sit in a right column beside the claim they
  support; on narrow screens they fold under it.
- The homepage is the featured campaign in full, then the docket of all others.

## The one loud element

The notice: a yellow field with a heavy ink border and uppercase sign lettering, in the
form of the sign posted on a rezoning site. The agency variant (`kind: agency`) is a
white printed-notice version for permits. Everything else on the page stays quiet.
The notice is the only place uppercase is used.

## Anti-patterns

These mark a page as template-generated. Don't add them:
- gradient backgrounds or washes, frosted-glass panels, drop shadows on cards
- content chopped into identical rounded cards; hover lifts; pulsing or shaking badges
- fade-and-slide-up on scroll; any motion not caused by the reader
- icon fonts (Font Awesome etc.); icons that repeat the word next to them
- uppercase eyebrow labels above headings; "→" on buttons; one word in a headline
  colored or italicized for emphasis
- big-number stat rows as decoration (a number belongs in a sentence with its source)
- numbered markers on content that isn't a sequence (the short version's reasons are the one
  exception: they're read as a set)
- a wall of claims at one volume; a menu of more than five points to make
- generic summary labels ("Learn more", "Technical details")
- hiding the action or the date inside a collapsed block

Motion: only the copy confirmation. `prefers-reduced-motion` is respected globally.

## Layers

The visible layer carries what a reader needs to act and remember; everything else sits in
closed `details.evidence` blocks ([narrative.md](narrative.md)). The style is quiet: a top
hairline (`--rule`), the summary in the sans face at body size and weight 600, a plain
triangle marker, a tap target of at least 44 px, the violet focus ring. No card, shadow or
background.

## Accessibility floor

- AA contrast for all text. `--residential` is never a text color.
- Visible focus (`:focus-visible` violet ring), skip link, real `<button>`s.
- Buttons say what happens: "Add to my calendar", "Email this comment",
  "Copy this comment", "Get directions", "Join the mailing list".
- Pages work without JavaScript: mailto links carry the sample comment; the textarea can
  be copied by hand.
