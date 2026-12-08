# Where Louisiana place stories are kept

SKILL.md Step 1 lists the core sources, which are searched for every site. This file adds the rest
and says which to try for a given place and kind of story. Pick the region row for the site and the
theme rows for the stories wanted, then search the named sources with Step 0's place list.

The skill indexes stories; it does not hold them. A row keeps a citation, a link and at most 50
words. The recording or text stays with its archive.

Probes ran from a script on 2026-12-07 unless a row says otherwise. "Browser" means scripts are
refused or the search runs in page code: use Claude in Chrome on the user's browser, or WebSearch
`site:<host> <place>`. A browser check page is the user's to pass. Never log in anywhere.

## Sources beyond the core

| Source | What it holds | How to search it | Place field | `rights` to record |
|---|---|---|---|---|
| **Louisiana Digital Media Archive** (ladigitalmedia.org: State Archives oral histories, LPB programs, WBRZ and WWL news film) | State Archives oral-history video (series `OH`, `EGRM`, `LVWOH`), LPB interview programs, decades of TV news clips | **Script** (checked 2026-12-07): `curl https://ladigitalmedia.org/search/<term>/ALLFIELDS` returns XML `<Asset>` rows (Identifier, Type, titles, Collection); `curl https://ladigitalmedia.org/assetDetailsApi/<Identifier>` returns the record. Permalink: `ladigitalmedia.org/video_v2/asset-detail/<Identifier>`. "Lafourche" gave 50 hits, "Cameron" 106, "Des Allemands" 4, "trapping" 6 | `<Coverage type="Spatial">` ("Tallulah, Madison Parish, Louisiana") and place subjects | `<Publisher role="Copyright Holder">` (Louisiana Department of State on State Archives items): `publisher-copyright` |
| **Center for Louisiana Studies archive catalog** (UL Lafayette; Archives of Cajun and Creole Folklore) | Folklorists' field recordings since the 1970s, many in French, with detailed content logs: life stories, trapping, fishing, music, local history | **Script** (checked 2026-12-07): `curl "https://louisianastudies.louisiana.edu/media?keys=<terms>&field_media_type_value=Audio"` (also `Video`, `Document`, `Image`). Each result shows Informants, Recording date, the content log and a "Link to Media" MP3 on `clsshare.louisiana.edu`. "Pierre Part" gave 38 results, "trapping" (audio) 37 | `Coverage Spatial` ("Pierre Part, LA") | `Rights Usage: All Rights Reserved`: `publisher-copyright`. Quote the recording, not the content log; give a translation in `note` and keep the French verbatim in `quote` |
| **HydroRise Acadiana History Harvest transcripts** (UL Lafayette DataHub dataset `39x3myb48c`, 2025) | De-identified interview transcripts from Lafayette, New Iberia and Abbeville events, April–November 2025, about water, flooding and change | Dataset page `datahub.louisiana.edu/datasets/39x3myb48c` (checked 2026-12-07); one file, organised by site, with parish and interview ranges | Section per site and parish; interview IDs `L1`… | CC BY-NC 3.0: `publisher-copyright`, license in `note`. Leave `narrator` empty, `narrator_status: unknown`, `published: yes`; cite the interview ID as `locator` |
| **United Houma Nation Culture Bearers in Coastal Communities of Louisiana** (Library of Congress AFC 2022/006, made by United Houma Nation citizens) | About 30 video interviews with transcripts (Dulac, Houma, Terrebonne bayous): trapping, palmetto houses, shrimping, boatbuilding, Indian schools, land loss | `libofcongress` connector: `libofcongress_search_items` with `collection_slug: "united-houma-nation-culture-bearers-in-coastal-communities-of-louisiana"` and a query ("interview", a place); `get_item` gives the venue, keywords and a transcript PDF (checked 2026-12-07) | `imprint` and `locations` ("Dulac, Louisiana") | The record's statement asks users to treat the material with respect and, beyond legal duty, to consider permission from "an appropriate cultural authority or tribal government leader". Record `narrator-retains`, set `scope: campaign`, and go public only after asking the tribe through `bayou:tribal-context`; record that in `note` |
| **Hurricane Digital Memory Bank** (hurricanearchive.org; RRCHNM and UNO) | Over 25,000 items on Katrina and Rita. For Louisiana places the useful part is contributors' own written stories: "Chalmette" gave 37 stories, 315 images and 0 oral histories (the oral histories found so far are Mississippi collections) | **Browser** for search: the site is an archived static copy whose search runs in page code (checked in Chrome 2026-12-07): `hurricanearchive.org/search/?q=<terms>&type=story` (or `oral-history`, `image`). Item pages `hurricanearchive.org/items/<id>/` are script-readable, story text included | Each item page carries a map marker, readable by script from `L.marker([lat,lon])` in the page. It is where the contributor placed the story: record `precision: place` | Site: "Copyrights for materials in the archive are retained by the original creators": `narrator-retains`. Contributors are mostly anonymous: leave `narrator` empty, `published: yes`. Stories can name other people (a neighbour who died); keep those names out of `quote` unless needed |
| **ScholarWorks@LSU New Orleans** (the former UNO repository; `scholarworks.uno.edu` redirects there) | Theses and dissertations with interviews, and the Economic Justice Research Lab Oral History Project (`ejrloh`: New Orleans organizers, Katrina, labor) | OAI-PMH (checked 2026-12-07): `scholarworks.lsuneworleans.edu/do/oai/?verb=ListRecords&metadataPrefix=dcq&set=publication:ejrloh`. Full text: WebSearch `site:scholarworks.lsuneworleans.edu <place> interview` | `Geographic Coverage` on oral-history items | `ejrloh` items are CC BY 4.0: `publisher-copyright`, license in `note`. Their otter.ai transcripts say "do not quote": quote the video at a timestamp `locator` |
| **LSU Scholarly Repository** (repository.lsu.edu) | Dissertations and faculty work with interview excerpts, such as the Bayou Lafourche Oral History Project (Lockport, Larose, Hurricane Betsy) | OAI-PMH at `repository.lsu.edu/do/oai/` (checked 2026-12-07); full text by WebSearch `site:repository.lsu.edu <place> "oral history"` | Titles and abstracts | The PDF's own statement; otherwise `publisher-copyright` |
| **Baylor University Institute for Oral History** (Quartex) | Gulf Coast interviews, including Deepwater Horizon accounts (an oysterman interviewed in Golden Meadow, 2015) | Item pages are script-readable (`digitalcollections-baylor.quartexcollections.com/documents/detail/<id>`, checked 2026-12-07); search in the browser or by WebSearch `site:digitalcollections-baylor.quartexcollections.com Louisiana` | Description ("Interviewed … in Golden Meadow, LA") | Baylor invites fair-use scholarly use and asks to be told of it (BUIOH@baylor.edu): `publisher-copyright` |
| **CPRA public hearing transcripts** (coastal.la.gov) | Court-reporter transcripts of Coastal Master Plan and Annual Plan hearings, with residents and fishers speaking | PDFs fetch by script with a text layer (checked 2026-12-07 on the 2017 Master Plan Attachment G1: Lake Charles and other hearings). Find others by WebSearch `site:coastal.la.gov "public hearing" transcript` | Hearing venue; speakers often give their town | `public-record`; speakers are mostly `living-private` |
| **US Army Corps of Engineers, New Orleans District** EIS meeting transcripts | Verbatim testimony at EIS public meetings (Mid-Barataria Sediment Diversion, April 2021: 147 pages for April 6) | The district site refuses scripts (Access Denied) but opens in the browser with no check (Chrome, 2026-12-07). Scripts: the Wayback copy, found with `archive.org/wayback/available?url=<pdf url>` (a 2025 capture exists for the April 6 transcript). See also `bayou:usace-408-permits` | Hearing venue; project area; speakers give their towns | `public-record` |
| **Parish library newspaper archives** (Advantage Archives, `<name>.advantage-preservation.com`) | OCR-searchable local papers that Chronicling America lacks. The directory lists 14 Louisiana libraries (checked 2026-12-07): Acadia, Bienville, Caldwell, Concordia, East Baton Rouge, Jennings, Lafayette, LaSalle, Livingston, Rapides, Union, Vermilion, Vernon, Webster | **Browser**: the search is a posted form. Directory: `communityhistoryarchives.com/places/united-states/louisiana/` | The library's parish | Pre-1931 issues `public-domain`; later `publisher-copyright` |
| **Internet Archive society journals** | Local historical society journals with first-person reminiscences, such as the *Attakapas Gazette* 1966–1994 | `archive.org/advancedsearch.php?q=<title>&fl[]=identifier&output=json`; full text at `archive.org/stream/<id>/<file>_djvu.txt` (checked 2026-12-07 on `AttakapasGazette`) | Article text | The volume's own statement; post-1930 issues `publisher-copyright` |
| **American Archive of Public Broadcasting** (LPB programs) | Louisiana Public Broadcasting programs and raw interview footage ("Lafourche": 20 online, 48 in all), mostly public affairs and cooking shows. Many records have a machine transcript that reads online even when the video is viewable only at GBH and the Library of Congress | **Browser**: scripts get a challenge page; Chrome passed it with no CAPTCHA (2026-12-07). Search `americanarchive.org/catalog?q=<terms>&f[access_types][]=online` (drop the filter to include on-site-only records, whose transcripts still show under "Transcript: Show"). Playing media needs the user to accept the Online Reading Room Rules of Use once per browser (`americanarchive.org/legal/orr-rules`). LPB records often say "View online at ladigitalmedia.org": search the Digital Media Archive first, by script | Description and transcript text | Rules of Use (read 2026-12-07): research, educational and informational use; streaming only; link with the credit line "[Title], [Date], [contributing organization], American Archive of Public Broadcasting (GBH and the Library of Congress), Boston, MA and Washington, DC" plus the record's AAPB address; only users who accepted the rules can follow the link. Record `publisher-copyright`. The transcripts are unverified machine text: quote only what you heard in the video, else index the row as a lead with no `quote`. The rules bar collecting or storing personal data about anyone, so AAPB interviewees never go on `invite` |
| **NOLA Resistance** (The Historic New Orleans Collection) | 1960s civil-rights oral histories, New Orleans and Baton Rouge; transcript excerpts as PDFs | PDFs fetch by script (`nolaresistance.hnoc.org/pdfs/...`, checked 2026-12-07); WebSearch `site:nolaresistance.hnoc.org` | Interview place in the header; streets named in text | No statement seen: `publisher-copyright` |
| **Environmental Justice Oral History Project** (ejohp.com) | Gulf South collection of environmental-justice advocates' interviews, transcripts as PDFs | Page `ejohp.com/oral-histories/` lists transcript PDFs under `wp-content/uploads/` (checked 2026-12-07) | In the transcript | No statement seen: `unknown` until one is found |

## By region

Search the core sources (EDMS, NOAA Voices, LOC AFC, LDL and the Williams Center, Folklife,
Southern Foodways, newspapers) for every site; add these:

| Region (parishes) | Add |
|---|---|
| River parishes and the industrial corridor (St. Charles, St. John, St. James, Ascension, Iberville, West Baton Rouge, East Baton Rouge) | Digital Media Archive (place names, plantation names), LSU Scholarly Repository, East Baton Rouge library newspapers, CPRA only for river diversions. Earlier hearings in EDMS matter most here |
| Terrebonne, Lafourche, Barataria (Terrebonne, Lafourche, Jefferson, Plaquemines, St. Charles's southern marsh) | United Houma Nation collection, Baylor, LSU Scholarly Repository (Bayou Lafourche project), Corps EIS transcripts (Barataria), CPRA, Digital Media Archive |
| New Orleans and the eastern parishes (Orleans, St. Bernard, St. Tammany) | Hurricane Digital Memory Bank, ScholarWorks@LSU New Orleans, NOLA Resistance, Environmental Justice Oral History Project, Corps |
| Acadiana and the Atchafalaya (Lafayette, Iberia, Vermilion, St. Martin, St. Mary, St. Landry, Acadia, Assumption, Iberville's basin side) | Center for Louisiana Studies catalog, Louisiana Sea Grant oral histories (Vermilion marsh: cattle, fur, Chenier au Tigre, Pecan Island), HydroRise transcripts, Lafayette, Vermilion and Acadia library newspapers, *Attakapas Gazette*, Digital Media Archive |
| Southwest (Calcasieu, Cameron, Jefferson Davis) | Louisiana Sea Grant oral histories (Chenier Plain cattle, Rockefeller Refuge, Audrey), CPRA hearing transcripts (Lake Charles), Hurricane Digital Memory Bank (Rita), Jennings library newspapers, Digital Media Archive |
| Central and north | Digital Media Archive, the parish library newspapers listed above |

## By theme

| Stories about | Look first in |
|---|---|
| `fishing`: shrimping, oystering, crabbing, crawfishing | NOAA Voices, Southern Foodways, Baylor, United Houma Nation collection, Center for Louisiana Studies catalog, Corps and CPRA hearing transcripts |
| `hunting`: trapping, hunting camps, gathering moss, palmetto and cane | United Houma Nation collection (muskrat and nutria trapping, palmetto), Center for Louisiana Studies catalog ("trapping", "trappeur") and its Wildlife and Waterfowl Heritage initiative, Louisiana Sea Grant oral histories (fur trade, trappers' camps, leases), Digital Media Archive |
| `farming`: sugar, rice, sharecropping, gardens, marsh cattle | Louisiana Sea Grant oral histories (marsh cattle drives and barging), LOC Federal Writers' Project slave narratives (no Louisiana volume: see By voice), LDL and the Williams Center, Digital Media Archive, LSU Scholarly Repository |
| `food` | Southern Foodways, NOAA Voices, Center for Louisiana Studies catalog |
| `flood` and `land-loss` | NOAA Voices (Coastal Changes), Hurricane Digital Memory Bank, HydroRise, CPRA and Corps transcripts, United Houma Nation collection, LSU Scholarly Repository |
| `industry`, `health`, `labor` | EDMS, Environmental Justice Oral History Project, ScholarWorks@LSU New Orleans, Digital Media Archive (labor leaders, news film) |
| `faith`, `community` | Newspapers, society journals, Digital Media Archive, NOLA Resistance |

"Living off the land" stories are usually fishing, hunting and farming at once: search all three
rows and split the passage into one row per theme.

## By voice

For SKILL.md's second pass. Search these with the place list and the terms given there.

| Voices | Look in | Checked |
|---|---|---|
| Women | Center for Louisiana Studies and the Digital Media Archive by trade term (traiteur, midwife) and by "Mrs."; joint interviews catalogued under a husband's name; the same terms in NOAA Voices, LOC AFC and Southern Foodways | CLS and Digital Media Archive term counts, 2026-12-07 |
| Black and Creole: field recordings | Center for Louisiana Studies (zydeco, trail ride, "Creole cowboy", juré), Digital Media Archive ("Creole", zydeco), Digital Media Archive records whose abstract states it (LFRAN-0509: Inez Catalon, "a Creole folk singer", Kaplan, 1984). A page's address is not a statement: Jane Vidrine's ranching essay sits at `.../creole_art_ranching_trad.html`, but its text never calls its ranchers Creole | 2026-12-07 |
| Formerly enslaved people | LOC "Slave Narratives from the Federal Writers' Project, 1936 to 1938" has no Louisiana volume. Searching it for "Louisiana" (connector, `collection_slug: "slave-narratives-from-the-federal-writers-project-1936-to-1938"`) finds narrators in the Texas, Arkansas and other volumes who mention Louisiana (28 volumes hit). Louisiana's own Writers' Project interviews are held in the state; where is not checked here. The narratives were taken down and edited by the project's interviewers: say so in `note` | LOC collection, 2026-12-07 |
| Black schools and communities | Fisk University's Rosenwald Fund collection (`rosenwald.fisk.edu`) and the Louisiana Trust for Historic Preservation's Rosenwald district pages (`lthp.org/rosenwald-district-<n>`) for Rosenwald school sites by parish, which become Step 0 place names; church anniversary booklets and family reunion histories, through the user (Step 0) | Fisk reachable 2026-12-07, parish search not tested. LTHP refused scripts (403); a search snippet says its District 4 page lists no Rosenwald school in Vermilion Parish, unconfirmed |
| Black life under Jim Crow | Duke University's *Behind the Veil* (`repository.duke.edu/dc/behindtheveil`, search `?q=<term>`): 1993–95 interviews, photographs and project files. Its Louisiana series are New Iberia and environs (1994–95) and New Orleans (1994); "Louisiana" returned 16 items, "Abbeville" and the Vermilion town names none. Search hits are mostly slides and contact sheets; interview recordings have their own pages | **Browser**: scripts get a bot challenge; searchable in the user's browser after they pass it (2026-12-07) |
| Black newspapers and archives | Amistad Research Center, New Orleans (`amistadresearchcenter.org`); Black newspapers in Chronicling America, through `bayou:historic-newspaper-search` | Amistad site reachable 2026-12-07; its catalog not tested |
| Civil rights and environmental justice | NOLA Resistance and the Environmental Justice Oral History Project (above) | 2026-12-07 |
| Tribal nations | `bayou:tribal-context`, not this index | — |

## Whose voices each collection holds

Starting profiles, from what each source states about its tellers and from interviews opened in
earlier runs. A run's own `stories/SOURCES.md` (SKILL.md, "Keep a source log") supersedes these
for its place. "Not stated" is never counted as men or as white.

| Collection | What it says it set out to record | Seen in interviews opened | As of |
|---|---|---|---|
| Louisiana Sea Grant oral histories (Davis and Brasseaux) | Interviewers' introductions name themes, not tellers: shrimp, cattle, the marsh (Sagrera); Vietnamese contributions to the seafood industry (Pierre Lee) | Chenier Plain run, 5 transcripts read (Sagrera, Edwards, Sellers, Ensminger, Lee): 2 tellers stated as men ("Mr. Red"; "Mr. Lee"), Ensminger speaks of "my wife", 2 not stated; 1 introduced as Vietnamese; no woman's interview opened. A first impression from one place, not the collection | 2026-12-07 |
| Louisiana Digital Media Archive | Varies by series. *En Français* (LFRAN) programs feature Cajun and Creole guests; State Archives oral histories (OH) carry subject headings for ethnicity and nation | Vermilion second pass, 96 records with Vermilion coverage: abstracts state few tellers' gender or race. They do state "a Creole folk singer" (Inez Catalon, LFRAN-0509) and "the mother of a six-year-old daughter" (Gay Hanks, LSWI-0906, 1985 hazardous-waste report from Kaplan). The 1983 documentary "La Cheniere Au Tigre" (LFRAN-0316 to -0318, -0322) lists one woman among five islanders, gender unstated in the abstract. First run, 8 records opened: one woman stated by honorific (LFRAN-0305, "Mrs. Tertule Bourque", interviewed with her husband); no Black or Creole teller from the place; one Atakapa-Ishak interview (OH-339, for `bayou:tribal-context`) | 2026-12-07 |
| Center for Louisiana Studies | Field recordings of Cajun and Creole Louisiana. MP3 host `clsshare.louisiana.edu` did not resolve on 2026-12-07 | Informants field and content logs state some genders ("Mrs.", pronouns). Second-pass terms return Creole and women's material (zydeco 64, "Creole cowboy" 12, traiteur 16, midwife 6 results) | 2026-12-07 |

## Held offline or only as finding aids

These hold relevant material, but none showed open recordings or transcripts. Name them to the user
as places to ask or visit; never index from a finding aid alone.

- Nicholls State University, **South Louisiana Oral History Collection** (MS-00076; residents of
  South Louisiana, about 1972–1998, food, local history): finding aid at
  `nichollsarchives.libraryhost.com/repositories/2/resources/287` (checked 2026-12-07).
- Nunez Community College Library, Chalmette, **Los Isleños Historical Archive** (St. Bernard
  Isleño community): announcement only (checked 2026-12-07).
- Reported by a deep-research sweep but not checked here: the Amistad Research Center's
  holdings (New Orleans; site reachable, catalog not tested); LSU Shreveport's Northwest Louisiana Archives (labor oral histories); Southeastern
  Louisiana University's Center for Southeast Louisiana Studies; the Louisiana State Museum's
  Louisiana Historical Center; LSU New Orleans' Midlo Center labor interviews; Tulane's Hogan
  Archive (jazz). Tulane's digital-library host did not resolve and its finding-aid site refused
  the script (2026-12-07).

## Gaps: ask people instead

The sweep found no open, place-searchable collection for: Vietnamese, Filipino, Croatian or Italian
fishing families; Isleños online; the German Coast as first-person accounts; tribes other than the
United Houma Nation; rural freedmen's towns; Black and French-language newspapers outside
Chronicling America; and storms after 2005 other than Deepwater Horizon. For a site in these
places, Step 0's question to the user (families, a church history, a book) matters most, along with
`scp-civics:scp-communities` in St. Charles and a parish library's local-history desk.
