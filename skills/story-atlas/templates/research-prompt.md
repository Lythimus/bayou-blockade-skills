# Deep-research prompt for a story sweep

Fill the `{{…}}` fields from Step 0 and hand the text below the line to the user for a deep-research
tool (Gemini Deep Research, ChatGPT deep research, Claude Research). It uses only public facts about
the place: no campaign strategy, internal findings, names of organizers or residents, or unpublished
leads. The output columns match `references/schema.md`, so verified rows go straight into
`stories.py add`.

| Field | Fill with | Example (a west-bank river parish site) |
|---|---|---|
| `{{SITE}}` | What the site is, by its public name | "the Esperanza Plantation tract, Luling, St. Charles Parish" |
| `{{LOCATION}}` | Roads, bank of the river, approximate lat/lon | "west bank of the Mississippi between LA 18 and LA 3127, about 29.93° N, 90.41° W" |
| `{{LAND}}` | What the land was and who held it, from public records | "former sugar land on the old German Coast; Ashton Plantation adjoins it" |
| `{{WATER}}` | Where it drains and the named water bodies | "the Hymel Canal to Lac des Allemands and Bayou des Allemands" |
| `{{PLACES}}` | Step 0's place list: towns, communities, bayous, reefs, landings, churches, within about 5–10 miles, plus across-river or across-bay neighbours | "Luling, Boutte, Ama, Paradis, Hahnville, Taft, Killona, Des Allemands, Bayou Gauche…" |
| `{{OLD_NAMES}}` | Historic names: plantations, landings, ferries, settlements, earlier names of towns | "west-bank plantation names; the Luling ferry landing" |
| `{{PEOPLES}}` | Communities whose history is tied to the area, as public sources name them | "descendants of enslaved people, German Coast settlers, Cajun and Creole families" |
| `{{THEMES}}` | Themes the place suggests, beyond the standing list | "the 1811 German Coast uprising; cypress logging" |
| `{{HEARINGS}}` | Earlier public hearings or permit fights nearby that a source might record | "LDEQ and Corps hearings on plants at Taft, Killona and Luling" |

Leave a field out rather than guess. Tribal history goes through `bayou:tribal-context`, not this
sweep: name a tribe in `{{PEOPLES}}` only where a public source ties it to the place, and the prompt
asks for published material only.

---

I'm researching the documented history of one place in Louisiana for a community campaign. I need
published first-person stories, testimony and local history about the land, water and communities
around it, each from a source a reader can open and check.

THE PLACE
- {{SITE}}. {{LOCATION}}.
- The land: {{LAND}}.
- Water: {{WATER}}.
- Nearby places to search: {{PLACES}}.
- Historic names: {{OLD_NAMES}}.
- Communities tied to the area: {{PEOPLES}}.

WHAT I'M LOOKING FOR
Passages in which people describe these places in their own words, or detailed published accounts of
life there. Themes: fishing, shrimping, oystering, crabbing, crawfishing, trapping and hunting;
gathering moss, palmetto and cane; gardens; logging; farming and plantation labor, including the
lives of enslaved people and later sharecroppers and wage workers; churches, schools and community life; floods, hurricanes and
drainage; land loss and wetland change; ferries, landings and travel by water; food traditions; the
arrival of industry and its effects on health, air, water, jobs and property; displacement or
buyouts; earlier fights over industrial projects. Also: {{THEMES}}.

SOURCES TO SEARCH (published, intentionally public)
- Oral-history archives: NOAA Voices Oral History Archives (noaa.gov/noaa-collections/noaa-voices);
  Library of Congress American Folklife Center; LSU's T. Harry Williams Center for Oral History and
  the Louisiana Digital Library; UL Lafayette's Center for Louisiana Studies (Archive of Cajun and
  Creole Folklore); Nicholls State, McNeese State, University of New Orleans, Tulane and Amistad
  Research Center collections; University of Southern Mississippi Center for Oral History; Southern
  Foodways Alliance; the Louisiana Digital Media Archive (ladigitalmedia.org); UL Lafayette's
  Center for Louisiana Studies catalog (louisianastudies.louisiana.edu/media); the Hurricane
  Digital Memory Bank; Baylor University Institute for Oral History; ScholarWorks@LSU New Orleans
  and the LSU Scholarly Repository (theses with interviews).
- The WPA Louisiana ex-slave narratives and Federal Writers' Project material on the parish.
- Louisiana Folklife Program essays (louisianafolklife.org) and Louisiana Folklore Miscellany.
- Newspapers: Chronicling America (before 1963), the parish's local papers (parish libraries'
  archives at communityhistoryarchives.com), and New Orleans, Baton
  Rouge, Lafayette or Lake Charles papers' archives where openly accessible.
- Books, theses and dissertations on the parish, its towns and waters (Google Books, Internet
  Archive, HathiTrust, university repositories); local historical and genealogical society
  publications; museum research on the area (for river parishes, the River Road African American
  Museum and Whitney Plantation; elsewhere, the local equivalent).
- Public hearing transcripts and filed public comments about industrial facilities and projects in
  the parish (LDEQ, US Army Corps of Engineers, Office of Coastal Management, Louisiana Public Service
  Commission, parish council and planning commission minutes; CPRA Coastal Master Plan hearing
  transcripts; Corps EIS public-meeting transcripts), especially: {{HEARINGS}}.

DO NOT USE
- Posts by private individuals on social media or forums, or genealogy family trees of living people.
- Unpublished or personal material (private letters, diaries, family papers) unless a library or
  archive has made it public.
- Anything you cannot actually open. If you only see a search snippet or a catalog record, say so and
  don't quote it.

BURIALS
If a source describes graves, cemeteries, burial grounds or human remains (including enslaved
people's burials on plantation land), include it and mark burial = yes, but describe the location
only as precisely as the source does. Don't add coordinates.

OUTPUT
A table, one row per passage (split a source into several rows if it talks about several places),
with these columns:
1. place: the specific place the passage is about, as the source names it
2. parish
3. location: the most precise location the source supports (town, bayou, road, landmark), and how
   you know
4. theme: one of fishing, hunting (including trapping and gathering), farming (including gardens),
   food, faith, burial, flood, land-loss, health, industry, labor, displacement, recreation,
   community, other
5. period: when the passage describes (e.g. 1930s)
6. told: when it was said or published
7. narrator: the person speaking or writing, as the source names them
8. narrator_status: deceased, public-figure, organization, living-private, or unknown (and your
   evidence)
9. source_kind: oral-history, folklife, newspaper, book, archive, hearing-transcript,
   comment-letter, press, or other
10. source: collection or publisher
11. citation: title, author or interviewee, date, page or timestamp
12. url: permalink where one exists
13. quote: a verbatim passage of 50 words or fewer, copied exactly from the source. If you can only
    paraphrase, write PARAPHRASE: before it.
14. rights: the rights or use statement shown on the source, verbatim if short
15. published: yes if the story was put in an intentionally public place (book, newspaper, archive,
    hearing), no otherwise
16. burial: yes or no
17. confidence: high, medium or low that the passage is really about this place, with one line of
    reasoning

After the table, list: (a) sources you found but could not open, with why; (b) collections that
probably hold relevant material but need an in-person or account-based search; (c) people or families
who appear repeatedly and could be descendants worth contacting, citing only published sources.
Don't invent quotes, people, dates or URLs. An honest "nothing found for X" is more useful than a
guess.
