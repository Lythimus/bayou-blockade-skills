---
name: story-atlas
description: Build a place-keyed index of the stories told about the land and water near a site — oral histories (NOAA Voices, Library of Congress American Folklife Center, Southern Foodways Alliance, LSU's T. Harry Williams Center through the Louisiana Digital Library, the Louisiana Digital Media Archive, UL Lafayette's Center for Louisiana Studies field recordings), Louisiana Folklife Program essays, old newspapers, local histories, and residents' own testimony and comment letters from earlier LDEQ hearings in EDMS, with a guide to further archives by region and by kind of story (fishing, trapping and hunting, farming, floods, industry). Each passage is tied to a located place, with a short quote, citation, rights status, narrator status (deceased, public figure, living private person) and sharing scope; `stories.py` (init, add, set, list, check, render, geojson, invite) checks the rules and writes a campaign index, a public index that names tellers of published stories, uses unpublished ones only with permission, and shows burial places by parish only, public map points with distances to the site, a private list of narrators and descendants to invite to speak for themselves, and, once there are more than a couple of stories, a campaign narrative of the themes, cause-and-effect sequences, legends and missing voices that connect them. The project's effect is stated about the place ("the reef she described is 2 km from the outfall"), never put in a narrator's mouth. Use to give a comment, site page, post or hearing turnout a history of the place, or to find people who have already spoken about it.
argument-hint: "build --site <lat,lon> | --footprint <site.geojson> [--places \"<names>\"] | add | check | render [--audience campaign|public] | geojson | invite --out <private dir>"
allowed-tools: Bash, Read, Write, Grep, WebSearch, Skill, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "lib.lsu.edu oral-history catalog; NOAA Voices search URL and permalink pattern on noaa.gov (WAF-checked, 2026-12-07) and the S3 transcript path; Louisiana Digital Library TLS chain and search URL; loc.gov AFC rights statements; EDMS documentSearch/filter fields and the 500-row page; Southern Foodways oral-history page layout; louisianafolklife.org essay paths; ladigitalmedia.org XML routes /search/<term>/ALLFIELDS and /assetDetailsApi/<id>; louisianastudies.louisiana.edu/media keys filter and clsshare MP3 links; hurricanearchive.org static copy and page-code search; Advantage Archives Louisiana directory; Digital Commons OAI bases at repository.lsu.edu and scholarworks.lsuneworleans.edu; LOC AFC 2022/006 rights note; MVN and AAPB script refusals; laseagrant.org Cloudflare list page and wp-content transcript PDF path; LOC slave-narratives collection (no Louisiana volume); rosenwald.fisk.edu and amistadresearchcenter.org reachability; louisianafolklife.org Creole ranching essay (all 2026-12-07)"
---

# bayou:story-atlas — what people have said about this place

A comment, a flyer or a site page that says a bayou is "important to the community" persuades no
one. One that says "the oyster reef a Bayou Gauche woman described tonging every winter in the 1960s
lies 2.1 km from the proposed outfall (NOAA Voices, 2011)" is specific, and a reader can check it.
This skill finds those passages, ties each to a place, and keeps the rules about who may be named.

**Tie the story to the place, and state the project's effect about the place.** The distance and
the permit's effect on that reach are our analysis, drawn from the record. What the narrator said is
theirs. Never write that a project "would harm" a narrator, or that they oppose it, unless they said
so themselves about this project. That would be a claim on their behalf.

**Who may be named** (user decision, 2026-12-07). A story told in an intentionally findable public
place may be quoted and its teller named without asking: a printed book, a newspaper, a searchable
online archive or oral-history collection, testimony at a public hearing, a letter filed with an
agency. A story that was never meant for wider spreading needs the teller's permission before it
goes public, named or not: a zine, an unpublished diary or letter, a family recording, something
told to the campaign. The `published` column records which it is.

Read [`references/schema.md`](references/schema.md) before adding rows. It defines the columns, the
rules `stories.py check` enforces, and what each audience sees. Read
`${CLAUDE_PLUGIN_ROOT}/references/community-information.md` too: its rules on attribution and sharing
scope govern every row.

Boundaries:
- **Burials.** A passage that locates graves, a cemetery or human remains is `burial: yes`. Public
  output shows the parish only, as `bayou:unmarked-burial-screen` requires. Screen a site itself with
  that skill, not this one.
- **Tribes.** Notify tribal governments through `bayou:tribal-context` and let them speak. Do not
  index a tribe's history from secondary sources as if it were a story about the place. A
  collection the tribe's own citizens made (the United Houma Nation collection at the Library of
  Congress) may be indexed, at `scope: campaign`: its holder asks users to seek a cultural
  authority's or tribal government's permission, so public use waits on asking the tribe through
  `bayou:tribal-context`. That is the holder's condition on top of the naming rule above.
- **Statements made at the same hearing you are fighting.** Those belong in the record under
  `bayou:public-comment`. This index is for what came before.
- **St. Charles Parish** place names, communities and churches come from `scp-civics:scp-communities`.
  Use its names so the index and the parish profiles agree.

## Running

```bash
S=${CLAUDE_PLUGIN_ROOT}/skills/story-atlas
python3 -I $S/stories.py init                      # <root>/stories/stories.csv
python3 -I $S/stories.py add --place "..." --parish "..." ...   # one row per passage
python3 -I $S/stories.py check
python3 -I $S/stories.py render --footprint <site.geojson>                    # STORIES.md
python3 -I $S/stories.py render --audience public --footprint <site.geojson>  # STORIES-public.md
python3 -I $S/stories.py geojson --footprint <site.geojson>                   # stories-public.geojson
python3 -I $S/stories.py invite --out ~/private/<campaign>/outreach           # invite.csv
```

The index lives at `<root>/stories/stories.csv`, where the root is the folder holding `PROJECT.md`.
`--file` overrides it. The script refuses to write inside the plugin, and `invite` refuses a folder
inside a git work tree. Stdlib only.

## Step 0: The place

1. Get the site: a point, or better a footprint from `bayou:parish-assessor-gis`
   (`parcels.py footprint ... --out site.geojson`). Distances are measured from its boundary.
2. List the place names to search, widest first: parish; towns and unincorporated communities
   within about 5 miles; the water bodies (bayou, canal, lake, river reach, named reefs and
   seed grounds from `bayou:la-fisheries`); plantations and landings the site sits on (from
   `bayou:eclerks-land-index` title work or `bayou:usgs-historic-topo-lidar`); churches,
   schools and cemeteries. Old names matter: a plantation name often outlives the plantation.
   Name the places archives index least: Black churches and their cemeteries, pre-integration
   and Rosenwald schools, benevolent and burial societies, freedmen's settlements, Creole
   communities and trail-ride clubs, and the quarters of a plantation as well as its house.
3. Ask the user once (AskUserQuestion) what they already know: families, a church history, a
   book, and who holds the memory the archives skipped (a Black church's anniversary booklet, an
   altar society or home demonstration club, a family reunion, a retired teacher or midwife). Locally held knowledge beats any archive, but it arrives with its owner's sharing scope.
   Record that scope as given.

## Step 1: Sources

Search the place names in each source, nearest-to-the-fight first. Read the passage itself before
recording it. A search snippet is not a source.

The table holds the sources searched for every site. Then open
[`references/sources.md`](references/sources.md): pick the row for the site's region and the rows
for the kinds of story wanted (fishing, hunting and trapping, farming, floods, industry…). It lists
the further archives for each, how to reach them, what place field they carry and the `rights`
value to record, plus the collections held offline and the gaps where only people can help.

| Source | What it holds | How to reach it (checked 2026-12-07) | Rights come from |
|---|---|---|---|
| **LDEQ EDMS: earlier hearings and comments** | Residents' own words, on the record, about this site or the plant next door: hearing packages with transcripts, "Public Comment(s) Received", the response-to-comments in a Basis for Decision, OCM reports of public hearings filed with a water quality certification | Recipe below. Pull every AI within a few miles (`bayou:ldeq-ai-lookup`, `bayou:ldeq-eric-emissions radius`), not just the applicant's | Agency record: `public-record`. The speakers are still mostly living private people |
| **NOAA Voices Oral History Archives** (moved to `noaa.gov/noaa-collections/noaa-voices`; old `voices.nmfs.noaa.gov/<slug>` links redirect to its home page) | About 2,700 interviews, among them the Louisiana Sea Grant Coastal Changes project, Deepwater Horizon oral histories, CWPPRA "I Remember", Southern Foodways Gulf interviews and University of Southern Mississippi collections. Each interview page gives the interviewee, "Location of Interview" (town, state), date, collection, an abstract, a citation and a transcript PDF | The site sits behind an AWS WAF bot check: scripts get 403, so search in the user's browser (Claude in Chrome, after the user passes the check once): `noaa.gov/noaa-collections/search/noaa-voices?search_api_fulltext=<terms>`, with facets for collection and affiliation. An interview's permalink is `noaa.gov/noaa-collections/noaa-voices/<slug>`. **Transcript PDFs download by script** from NOAA's S3 bucket (`s3.amazonaws.com/s3-east-testmedia-noaa.woc.noaa.gov/dam/interviews/<YYYY-MM>/<file>.pdf`, the path the page links; checked on one interview), with a text layer. Without a browser: Wayback captures of the old `voices.nmfs.noaa.gov/<slug>` and `/location/<town-la>` pages are script-readable (`archive.org/wayback/available?url=...`) and carry the same fields and the old PDF link; WebSearch `site:voices.nmfs.noaa.gov <place>` still lists the old slugs | The page's note: interviews "are protected by copyright" and offered for educational, research and personal use under fair use; NOAA asks to be told how they are used (Voices@noaa.gov). Use `narrator-retains`, quote briefly, link the permalink. Interviews went public only after the interviewer confirmed consent |
| **Library of Congress, American Folklife Center** | Occupational Folklife Project and Archie Green Fellows interviews, WPA-era and folklife field recordings, with summaries and often transcripts | The `libofcongress` connector: `libofcongress_search_items` with `location: "louisiana"` and a plain query (no `OR`), or `contributor: "occupational folklife project"`; `libofcongress_get_item` for the record, which carries `rights_information` and transcript pages | `get_item`'s `rights_information`. AFC interviewees keep copyright and permit educational access: `narrator-retains` |
| **Louisiana Digital Library** and **LSU's T. Harry Williams Center for Oral History** | Interviews and community collections from 25 Louisiana institutions. The Williams Center is the state's largest oral-history repository; LSU says its digitized interviews play through LDL, and its own catalog (`lib.lsu.edu/oralhistory/collections`, about 1,265 collections) lists the rest | Use `anthropic-skills:louisiana-digital-library` (WebSearch with `site:louisianadigitallibrary.org`) and WebSearch `site:lib.lsu.edu oralhistory <place>`. LDL's certificate is invalid: browsers warn too (2026-12-07), and scripts fail verification; lib.lsu.edu failed the same way from the test machine. Read public pages in the browser past the warning if the user agrees; never log in or submit anything there, and never turn certificate checks off in a script | The item's rights field |
| **Louisiana Folklife Program** (louisianafolklife.org) | Essays on regional cultures: Cajun and Creole, Houma, Isleño, Vietnamese fishing communities, river parish traditions, with named tradition-bearers | Static pages; `curl` works. Find essays with `WebSearch` `site:louisianafolklife.org <place or community>` | Office of Cultural Development, `publisher-copyright` unless the page says otherwise |
| **Southern Foodways Alliance oral histories** | Interviews with Gulf fishers, processors, cooks and markets | `southernfoodways.org/oral-history/` lists projects in plain HTML; `WebSearch` `site:southernfoodways.org oral history <place>` finds interviews | No reuse statement on interview pages or the FAQ (checked 2026-12-07): `publisher-copyright`, brief quote and link |
| **Louisiana Digital Media Archive** (State Archives oral histories, LPB, TV news film) | Video oral histories (series `OH`, `EGRM`, `LVWOH`) and decades of news clips, each with a spatial coverage field | Script: `curl https://ladigitalmedia.org/search/<term>/ALLFIELDS` (XML list), then `/assetDetailsApi/<Identifier>` (XML record). Permalink `ladigitalmedia.org/video_v2/asset-detail/<Identifier>`. No transcripts: quote the video at a timestamp. Keep interviews (contributor role `Interviewee`, series "Oral History"); news clips are `press` | The record's Copyright Holder: `publisher-copyright` |
| **Center for Louisiana Studies archive catalog** (UL Lafayette) | Field recordings since the 1970s, much in French, with content logs and online MP3s | Script: `curl "https://louisianastudies.louisiana.edu/media?keys=<terms>&field_media_type_value=Audio"`; each result shows informants, date, `Coverage Spatial` and a media link | "All Rights Reserved": `publisher-copyright` |
| **Old newspapers and local histories** | Floods, epidemics, plantation sales, church founding, fish kills | `bayou:historic-newspaper-search` (Chronicling America to 1963, Internet Archive full text) | Pre-1931 publications: `public-domain`; later: `publisher-copyright` |
| **Published books** | Parish and river-parish histories, memoirs | Cite and quote briefly; never copy chapters | `publisher-copyright` |

Not used: social media posts by private people (no consent, and screenshots travel); genealogy
sites' family trees of living people; anything behind a login.

**Reading long sources.** Don't read a 40-page transcript or a full OCR page into the main
context. Grep the text for the place names (with transcribers' misspellings: "Shinutig" for
Chenier au Tigre) and the themes first. Then hand the files that hit to a cheaper agent (Sonnet or
Haiku) that writes each passage to a file with its line number, speaker and a verbatim excerpt.
Check every excerpt against the source yourself before `add`; the agent only finds passages.
Audio and video with no transcript (Digital Media Archive, CLS MP3s) can be transcribed locally
with Whisper if it is installed (large-v3 with `--language fr` handles Cajun French well enough to
find passages, but mangles names and places: "Fork Island", "Rinten"). State each file's size
before downloading it, keep the media in a temporary folder, and delete it once its transcript is
written; the transcript and the archive's link are what the index needs. Don't upload archive
recordings to a captioning or transcription service: that copies a rights holder's recording to a
third party. A machine transcript is a finding aid: keep the row at `scope: campaign` until someone
has listened at the timestamp. Television programs often name speakers only in on-screen captions,
which a transcript doesn't carry. Read them before deleting the video, or stream it again:
`ffmpeg -t <seconds> -i <mp4 url> -vf "fps=1,crop=..."` pulls one frame a second over HTTP
without saving the video (crop to the caption band, above any station logo). Tesseract on those
crops is too noisy to read names, but it finds the seconds that carry text; look at those frames
and take the name from the caption. Until then record the speaker as "unidentified interviewee". An LPB *En Français* episode pairs about
12 minutes of a documentary part with an unrelated studio segment; read only the segment the
episode title names for the place.

**Louisiana Sea Grant oral histories** (`laseagrant.org`, Coastal Changes; about 60 interviews by Don
Davis and Carl Brasseaux, many from the Chenier Plain and the fur and cattle marsh). The list page
sits behind a Cloudflare check, so open it in the browser. The transcript PDFs download by script
from `laseagrant.org/wp-content/uploads/<First-Last>-transcript.pdf` (checked 2026-12-07; some names
differ, e.g. `Sellers-transcript.pdf`). The page shows "RESTRICTIONS: none" and no reuse statement:
`publisher-copyright`, brief quote and link.

### Keep a source log

As you search, keep `<root>/stories/SOURCES.md` from [`templates/sources-log.md`](templates/sources-log.md):
one row per source searched, including sources that gave nothing. Record the terms and date, the
results, the rows indexed, whom the collection says it set out to record, and the tellers opened,
counted as the source states them (woman, man, not stated; race, ethnicity or nation). These are
the stated markers each core source carries (checked 2026-12-07):

- Digital Media Archive: `<Contributor>` names and roles, which sometimes carry an honorific
  ("Bourque, Mrs. Tertule", Guest), and `<Subject>` headings ("African Americans", "CAJUNS",
  "ATAKAPA-ISHAK NATION").
- Center for Louisiana Studies: the Informants field, which sometimes carries an honorific
  ("Mrs. Eurazie Roberts"), and content-log pronouns ("He was born in Pecan Island").
- NOAA Voices and LOC AFC: the abstract and the record's subject terms. Louisiana Sea Grant and
  other transcripts: the interviewer's introduction.

A subject heading says what a recording is about, not who speaks in it: it flags a lead, not a
count. Catalogs mark women and minorities and usually leave men and white tellers unmarked, so
report "not stated" as it is. Never count it as men or as white. The log's profile line per
source ("of 5 interviews opened, 2 tellers stated as men, 3 not stated") is what the second pass
and Step 4 work from. `references/sources.md` "Whose voices each collection holds" gives
starting profiles from earlier runs.

### Second pass: the voices the first pass missed

Archives decide whose stories exist. Searching by place name and trade (cattle, trapping, oil)
mostly returns the people collectors went looking for: owners, managers and men. Catalogs list a
husband as the informant when a couple was interviewed together. Before Step 4, read the source log's
profiles and count the tellers found so far. Then search again for the voices that
are missing. This pass is required, not optional.

- **Women's lives and work**: the trades plus the work beside them. Terms: `traiteur`/`traiteuse`
  (treaters), midwife, teacher, cook (trapping camp, boat), net-making, moss picking, shrimp
  drying and picking sheds, oyster shucking, sewing, the church altar society, the home
  demonstration club, "Mrs.", "wife". In a joint interview, listen or read to find who is
  speaking, and index her passages under her own name, not his. CLS returned 16 results for
  "traiteur" and 6 for "midwife"; the Digital Media Archive returned 6 for "midwife" (2026-12-07).
- **Black and Creole voices**: "Creole", church denominations and church names, zydeco, juré, la-la,
  trail ride, "Creole cowboy", sharecropping, Emancipation Day, benevolent society, Rosenwald
  school. Use the historic catalog terms too ("colored", "Negro") as search words, and quote them
  only as the source prints them. CLS returned 64 results for "zydeco", 12 for "Creole cowboy"
  and 10 for "trail ride"; the Digital Media Archive returned 158 for "Creole" (2026-12-07).
  [`references/sources.md`](references/sources.md) "By voice" lists further collections.
- **Teller, not subject.** A white reporter writing about Black residents, or a husband describing
  his wife's work, is not her voice: record the teller as the source states, and say in `note`
  whose life the passage describes. Federal Writers' Project narratives were taken down and edited
  by interviewers; say so in `note`.
- **Record identity only as stated.** Gender, race, ethnicity or nation goes in `note` with where
  the source states it ("Vietnamese: interviewer's introduction, p. 1"), never inferred from a name
  and never put in `narrator_role`, which public output shows. Where video shows the speaker, a
  gender may be noted as assumed ("gender assumed from video, not stated"), never as confirmed;
  count it under "not stated" in the source log, with the assumed count beside it. Race,
  ethnicity and nation are never assumed from appearance.
- **Don't pad for balance.** A weak passage indexed so the count looks better misleads the reader.
  When the pass finds nothing usable, name the missing voices and the leads in `NARRATIVE.md`, and
  take the gap to Step 0's question and to Step 5.

### A deep-research sweep (optional)

To cast wider than these sources, fill [`templates/research-prompt.md`](templates/research-prompt.md)
from Step 0 and give the prompt to the user to run in a deep-research tool. It carries only public facts
about the place, and its output columns match the schema. Treat what comes back as leads: open each
source, check the quote against it, and confirm the rights and narrator status before `add`. Rows
marked PARAPHRASE, low-confidence rows, and sources the tool could not open stay out until checked.

### EDMS: hearings and comments for an AI

The `keywords` filter does nothing on this endpoint, so filter by the `Permits` function on the
server and match the description in Python. `rows` caps at 500; page with `start`. A large refinery
holds more than 1,500 Permits documents.

```bash
python3 -I - <<'PY'
import json, re, urllib.request
AIS = [198351]          # the site and its neighbours
URL = "https://edms.deq.louisiana.gov/edmsv2/documentSearch/filter"
PAT = re.compile(r"hearing|transcript|public comment|comments? (rec|from|submitted)|response to comment|\bRTC\b", re.I)
def page(ai, start):
    body = {"filter": {"numberOfRecordsPerPage": 100, "skip": 0, "totalCount": 0, "filters": [], "keywords": [],
            "keywordValues": [], "descriptionMode": "Exact", "contentSearchMode": "Exact", "descriptionFuzzy": False,
            "documentDateRange": {"start": None, "end": None}, "entryDateRange": {"start": None, "end": None},
            "aiInformation": str(ai)},
            "refinerFilter": {"documentDates": [], "functions": ["Permits"], "medias": [], "documentTypes": [],
            "documentSubtypes": [], "ais": [], "activities": [], "classifications": [], "pwsids": []},
            "start": start, "rows": 500, "sort": "documentDate", "asc": False, "highlight": False}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"content-type": "application/json",
          "accept": "application/json", "user-agent": "Mozilla/5.0 (bayou-story-atlas)"})
    return json.load(urllib.request.urlopen(req, timeout=120))
for ai in AIS:
    start, total = 0, None
    while total is None or start < total:
        j = page(ai, start); total = j["total"]; start += 500
        for d in j["data"]:
            if PAT.search(d["description"] or ""):
                print(d["documentDate"][:10], d.get("documentType"), d.get("documentSubtype"),
                      "%sp" % d["pages"], d["description"][:90],
                      "https://edms.deq.louisiana.gov/edmsv2/document/%s" % d.get("docIDSecured"))
PY
```

Checked 2026-12-07 on AI 198351 (FG LA): the Permits filter narrowed 552 documents to 253, and the
match found the 723-page "Public Hearing Package" for the 7/9/2019 hearing (type Permits, subtype
Public Notice), five "Public Comment(s) Received" sets for WQC 180816-01 (Correspondence-Received,
up to 635 pages), the "Basis for Decision and Public Comments Response Summary" (182 pages), and an
OCM "Report of Public Hearing 12/6/18". Download with `bayou:ldeq-edms-download` and OCR with
`bayou:document-ocr`. Comment letters often carry the writer's street address. Never copy an
address into the index.

## Step 2: Record each passage

One row per passage and place. Fill `narrator_status` honestly: a hearing speaker or an interviewee
with no public role is `living-private`, and so is anyone whose status you can't establish. Set
`published` (`add` fills `yes` for books, newspapers, archives, oral-history collections, hearing
transcripts and filed comments; anything else must say). For an unpublished story, write
`narrator_role` as public output will show it if the teller agrees to be quoted but not named: a
coarse place and a role ("a Bayou Gauche oysterwoman"), with no street, employer or family detail.

```bash
python3 -I $S/stories.py add --place "Bayou Gauche oyster reefs" --parish "St. Charles" \
  --lat 29.78 --lon -90.41 --precision place --theme fishing --period 1960s --told 2011 \
  --narrator "<as the source names them>" --narrator-status living-private \
  --source-kind oral-history --source "NOAA Voices, Louisiana Sea Grant Coastal Changes" \
  --citation "<interviewee> interview, <date>, transcript p. 4" --url "<interview permalink>" \
  --quote "<at most 50 words, verbatim>" --rights narrator-retains --scope public \
  --retrieved 2026-12-07 --invite yes
```

- **Narrator status.** An interviewee born long ago may have died; check an obituary before
  setting `deceased`. Until then the row is `living-private` or `unknown`.
- **Location.** Use `point` only when the source pins the spot. Otherwise geocode the named place
  (`bayou:geo-distance`, Nominatim) as `place`, or leave the coordinates out at `parish`. Don't
  sharpen a vague place to make the distance look better.
- **Unpublished stories.** `check` refuses `scope: public` for a `published: no` row until the
  teller says yes: `--consent "granted 2026-12-09"` (quote and name) or `"anonymous 2026-12-09"`
  (quote, no name). An anonymous row needs `--narrator-role` and `--public-citation`, a citation
  without the name, and `check` fails if any part of the name shows up in what the public view
  prints. Linking a published archive page is always fine, even when its address carries a name.
- **Quote** in the source's own words, checked against the recording or page image, not an OCR
  layer. 50 words at most, enough to carry the point. Link the rest.
- **Scope.** A story a resident gave you carries their scope. Archive and agency material may be
  `public` once its rights are known. `set` refuses to widen a row's scope without a `--note`.
- **Consent** is the teller's own answer, recorded as `granted`, `anonymous`, `asked` or
  `declined` with a date. A relative's say-so is not consent. Record what they agreed to in `note`
  ("named on the site page, not in press"). Published stories need none, but a person invited to
  testify (Step 5) can still say no to being featured; respect that.

## Step 3: Check and render

`stories.py check` must pass before `render` or `geojson` will run. Then:

- `STORIES.md` (campaign view): every `campaign` and `public` row with names, grouped by place,
  nearest first. For the organizers.
- `STORIES-public.md`: `public` rows only; tellers of unpublished stories who asked not to be named
  appear by role with the name-free citation; burial places by parish with no quote; coordinates
  rounded to about 1 km. This is the only file that goes into a public draft.
- `stories-public.geojson`: the same rows as points with `km_boundary` (or `km_site`), for a map
  layer or a site page. `bayou:ej-map` has no point overlay yet; use the file in another map tool,
  or list the nearest places in the map's caption.

Open `STORIES-public.md` and read it as a stranger would: no name, street or family detail of a living
private person should be in it. `check` catches the narrator's own name, not a relative's or a
neighbour's; reading it is still the test.

## Step 4: Find the narrative

When the index holds more than a couple of stories (three or more rows with a quote or a substantive
lead), look for what connects them, and write it to `<root>/stories/NARRATIVE.md` from
[`templates/narrative.md`](templates/narrative.md). `render` never touches that file. Rebuild it after
adding rows. If the stories don't connect, write that instead of forcing a story.

Read the campaign view (`STORIES.md`) and the rows' notes, and look for:

- **Themes** that recur across tellers, places and decades: isolation, a livelihood, water turning
  salt, who owned the land and who worked it.
- **Sequences and causes.** Order the rows by `period`. Look for chains in which one change led to the
  next: a canal dug, then salt water in, then grass dead, then open water after a storm. Mark every
  link. Either a source says it (cite the row, or the agency or scientific source behind it), or it
  is our inference. A narrator's account shows that a change happened. It shows why only when the
  narrator says why. Public text states only the links a source supports.
- **Connections** between rows: the same land, family, company, canal or storm seen by different
  tellers; one teller naming another (a lead for Step 5).
- **Contrasts:** before and after, local and outside, owner and tenant, what was promised and what
  happened.
- **Allegories and legends:** a place-name legend, a founder tale, a pirate or treasure story, a
  recurring image. Say what it carries about the place. Use a folklorist's or historian's published
  reading where one exists, cite it, and label any reading of your own as interpretation.
- **Rhymes with the fight.** Note where the pending project repeats an earlier pattern on the same
  land or water. That is the campaign's framing: state it about the place, never as something a
  narrator said or would say.
- **Counter-evidence.** List the rows that cut against the frame. Don't drop them.
- **Whose voices.** From `SOURCES.md` and the rows, count the tellers by role (owner, company, worker, resident, scholar,
  reporter) and by gender, race, ethnicity and tribal nation, but only where the source states them.
  Never infer any of these from a name: where the source doesn't state it, write "not stated" and
  don't describe the group. Name the voices that are missing and the leads that could
  supply them. A frame built from one kind of voice is a finding about the sources, not about the
  place.

`NARRATIVE.md` is a campaign draft. It cites row ids. A public draft built from it quotes only rows that
are `public` in `STORIES-public.md` and carries the same rule as every row: the effect of the project
is our analysis, stated about the place.

## Step 5: Invite people to speak for themselves

The strongest use of an old interview is to find the narrator, or their children, and ask whether
they want to speak at the hearing or sign a comment. `invite` writes `invite.csv` (rows marked
`invite: yes` and not declined) to a private folder. Handle it under `bayou:canvass-lists`' privacy
rules: household and organizer use only, never in the site source, a shared drive or a public draft.

Draft an invitation for each, and send nothing yourself. It should say who is asking and why. It
should quote what they said and where, ask whether they would speak, and give the hearing details
from the campaign's turnout plan (`bayou:hearing-turnout`). It should make clear that saying no ends it. Record the answer with
`set <id> --consent "declined 2026-12-09"` (or `granted`). A declined row is never invited again.

## Using the index elsewhere

- **`bayou:public-comment`**: a place-history paragraph, cited row by row from `STORIES-public.md`,
  with the distance as our analysis. `NARRATIVE.md` supplies its frame. Hearing testimony from earlier permits also shows the agency had
  notice of the concern.
- **`bayou:campaign-site`**: one or two quotes in a closed "This place" block. Each still passes the
  fact-base gate in its `content-guardrails.md`.
- **`bayou:nextdoor-campaign`** and **`bayou:press-kit`**: a history-of-the-place post or a radio
  line. Step 6's "what neighbors are already doing" post can quote an earlier hearing speaker.
- **`bayou:hearing-turnout`**: invited narrators who agreed are part of its turnout plan; its hearing
  request letter can note that residents have spoken about this place before (cite the EDMS rows).
- **`bayou:meeting-clips`**: never cut a clip from an archive recording without its rights holder's
  permission. Link to it instead.

## Related skills

`bayou:historic-newspaper-search` (newspapers and Internet Archive), `bayou:ldeq-edms-search` and
`bayou:ldeq-edms-download` (EDMS), `bayou:document-ocr` (transcripts), `bayou:unmarked-burial-screen`
(burials), `bayou:tribal-context` (tribal notification), `bayou:la-fisheries` (reefs, seed grounds,
landings), `bayou:parish-assessor-gis` (footprint), `bayou:canvass-lists` (privacy rules for lists of
people), `anthropic-skills:louisiana-digital-library` (LDL search), `scp-civics:scp-communities`
(St. Charles place names).

$ARGUMENTS
