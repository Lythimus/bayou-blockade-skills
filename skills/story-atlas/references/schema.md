---
metadata:
  freshness-cadence: "evergreen"
---

# Story index schema

One CSV per project, at `<root>/stories/stories.csv` (the project root is the folder that holds
`PROJECT.md`; see `references/project-layout.md`). `stories.py` reads and writes it, and other skills
read it. Every row is one passage from one source, tied to one place.

Columns that hold a fixed vocabulary are checked by `stories.py check`. An empty optional cell means
"not known", never "no".

| Column | Required | Values | Meaning |
|---|---|---|---|
| `id` | yes | `S001`… | Assigned by `add`. Never reused. |
| `place` | yes | text | The place the passage is about, as a reader would name it: "Bayou Gauche oyster reefs", "Good Hope", "the Hahnville ferry landing". |
| `parish` | yes | text | Parish of `place`. Public output falls back to this when the place is withheld. |
| `lat`, `lon` | no | decimal degrees | Where `place` is. Leave empty when it can't be located honestly. |
| `precision` | yes | `point`, `place`, `parish` | `point`: a spot the source identifies. `place`: a centroid for a named community, bayou or reach. `parish`: no finer location. |
| `theme` | yes | `fishing`, `hunting`, `farming`, `food`, `faith`, `burial`, `flood`, `land-loss`, `health`, `industry`, `labor`, `displacement`, `recreation`, `community`, `other` | One theme per row. Split a passage that carries two. `fishing` covers shrimping, oystering, crabbing and crawfishing; `hunting` covers hunting, trapping and gathering (moss, palmetto, cane) for a living or the table; `farming` covers gardens as well as fields; `recreation` is sport. A "living off the land" passage is split by what was done. |
| `period` | no | `1950s`, `1927`, `1998-2005` | When the passage describes. |
| `told` | no | `YYYY`, `YYYY-MM`, `YYYY-MM-DD` | When it was said or published. |
| `narrator` | no | text | The speaker or writer as the source names them. Empty for anonymous sources. |
| `narrator_role` | yes when the name is hidden (rule 3) | text | How public output refers to them without a name: "a Bayou Gauche oysterman", "a Hahnville resident at the 2019 hearing". Coarse place, no street, no family detail. |
| `narrator_status` | yes | `deceased`, `public-figure`, `organization`, `living-private`, `unknown` | Decides whether the name may appear in public output. Treat `unknown` as `living-private`. |
| `source_kind` | yes | `oral-history`, `folklife`, `newspaper`, `book`, `archive`, `hearing-transcript`, `comment-letter`, `press`, `other` | |
| `source` | yes | text | Collection or publisher: "NOAA Voices, Louisiana Sea Grant Coastal Changes", "LDEQ EDMS, AI 198351". |
| `citation` | yes | text | Full citation a reader can follow: title, date, page or timestamp. |
| `public_citation` | yes when `scope` is `public` and the name is hidden | text | The citation with no name in it: "Louisiana Sea Grant Coastal Changes oral history, 2011, transcript p. 4", "LDEQ EDMS, AI 198351, public comments received 2018-09-26". Public output prints it in place of `citation`, which often carries the speaker's name. Burial rows use it too, when set. |
| `url` | yes unless `locator` is set | URL | Public link to the item. |
| `locator` | no | text | Page, timestamp or EDMS document id within the item. |
| `quote` | no | text, at most 50 words | A short passage in the source's words. Never the whole work. |
| `rights` | yes | `public-domain`, `public-record`, `narrator-retains`, `publisher-copyright`, `unknown` | From the item's own rights statement, not from memory. Agency records are `public-record`. A Creative Commons license is `publisher-copyright` with the license named in `note` ("CC BY 4.0"). |
| `published` | yes | `yes`, `no` | `yes`: told in an intentionally findable public place (printed book, newspaper, searchable online archive or oral-history collection, public hearing, letter filed with an agency); the teller may be named. `no`: not meant for wider spreading (zine, unpublished diary or letter, family recording, told to the campaign); public use needs the teller's permission. `add` fills `yes` for every `source_kind` but `other`. |
| `scope` | yes | `private`, `campaign`, `public` | Who may see the row. Set by whoever supplied the story, or by the rights and narrator rules below. Never widened without a reason in `note`. |
| `consent` | no | `none`, `asked YYYY-MM-DD`, `granted YYYY-MM-DD`, `anonymous YYYY-MM-DD`, `declined YYYY-MM-DD` | The teller's own answer. `granted`: quote and name. `anonymous`: quote without the name. |
| `burial` | yes | `yes`, `no` | The passage locates graves, a cemetery, a burial ground or human remains. |
| `invite` | no | `yes`, `no` | A candidate to invite (or a descendant to find) to speak for themselves. |
| `retrieved` | yes | `YYYY-MM-DD` | When the source was read. |
| `note` | no | text | Why a scope was set, a consent detail, a doubt about the place. |

## Rules `check` enforces

1. Required cells are present and fixed-vocabulary cells hold a listed value.
2. `quote` is 50 words or fewer.
The name is **hidden** when the narrator is `living-private` or `unknown`, the story is `published: no`,
and `consent` is not `granted`.

3. A row whose name is hidden has a `narrator_role`.
4. `consent` dates parse. A `published: no` row is `scope: public` only with `consent` `granted` or
   `anonymous`. `granted` is the only value that lets an unpublished teller's name into
   public output.
5. `burial: yes` rows never carry `precision: point` coordinates into public output (`check` warns
   when a burial row is `scope: public` and has coordinates; the public render drops them anyway).
6. `hearing-transcript` and `comment-letter` rows are `public-record`.
7. A `scope: public` row with `rights: unknown` is a warning: find the item's rights statement.
8. A `scope: public` row whose name is hidden has a `public_citation`, and no word of the narrator's name (three
   letters or more) appears in `public_citation`, `quote`, `source`, `place` or `narrator_role`.
   The `url` may name them: archive narrators agreed to publication, so linking their page is fine.
9. A public burial row whose `citation` or `public_citation` repeats the `place` is a warning.

## How each audience sees a row

| | `private` view | `campaign` view | `public` view |
|---|---|---|---|
| Rows shown | all | `campaign` and `public` | `public` only |
| Narrator | name | name | name unless hidden (above); then `narrator_role` |
| Place | as written | as written | as written, except burial rows show the parish only |
| Coordinates | as written | as written | rounded to 2 decimals (about 1 km); none for burial rows |
| Citation | `citation` | `citation` | `public_citation` (no locator) when the name is hidden, or for a burial row that has one; otherwise `citation` |
| Quote | yes | yes | yes, except burial rows (a quote can say where the graves are) |
| Link | address | address | shown as "source"; the address itself is unchanged |

Distances to a site are computed at render time from `--site lat,lon` or `--footprint site.geojson`,
not stored, so one index serves every project in the same area.

## Files `stories.py` writes

All inside `<root>/stories/` unless `--out` says otherwise:

- `stories.csv`: the index.
- `STORIES.md` (campaign view) and `STORIES-public.md` (public view): place-keyed, nearest place
  first when a site is given.
- `stories-public.geojson`: points for the public view, for a map or a site page.
- `SOURCES.md`, the source log (one row per source searched, with the tellers each one states), is kept by hand from `templates/sources-log.md` (SKILL.md Step 1); `stories.py` never reads or writes it.
- `NARRATIVE.md` is written by hand from `templates/narrative.md` (SKILL.md Step 4), not by `stories.py`, and `render` never overwrites it.
- `invite.csv`: narrators and descendants marked `invite: yes`. Private, like a canvass list: never in
  a git work tree, a campaign-site source folder or a shared drive.
