# Stories in a comment: oral histories, place histories, earlier testimony

`bayou:story-atlas` builds the index (`STORIES-public.md`, `NARRATIVE.md`). This file covers whether
and how a story goes into a letter. The test is the same as for any finding: does it change a
question the decision-maker has to answer? A story that only shows the place matters to people is
Tier 4 colour, however moving it is, and gets cut.

## When a story earns a place

A story goes in only when all three hold:

1. **A factor the agency has to weigh.** For example:
   - Coastal use permit: LAC 43:I.701.F.11 ("extent of impacts on existing and traditional uses
     of the area"), F.16 and F.18 (historic and cultural setting), G.6 ("adverse disruption of
     existing social patterns").
   - Corps permit: the 33 C.F.R. 320.4 public-interest factors.
   - Section 106: historic properties.
   - Land use: the code's own criteria.
2. **A record hook.** Something the applicant's documents say or leave out that the story
   contradicts or fills in. Check the applicant's narrative for the factor's citation and for the
   use itself. "Never mentions grazing, never cites 701.F.11, and cites 701.G.6 only for
   environmental justice" is a hook. "The marsh is important" is not.
3. **A draftable request.** A written finding on the named factor, a disclosure (who holds the
   surface lease, who the "land manager" is), or a condition (access kept open).

Drop rows whose factor the record already answers, and rows tied to a different place. For
example, drop a canal-salinity story when the narrative already makes a salinity finding and the
canal is 30 km away. Drop rows that can't be quoted without a pairing or an audio check you
haven't done.

**The strongest rows touch a document.** Look for a story that names something a record or land
document also names: a canal, a bridge, a land sale, a company, a family. In the Starbase CUP
comment, an oral history said a 1958 sale to Humble Oil was made subject to a 99-year surface
lease. The PILOT lease's legal description names that same 1958 instrument. Together they turned
the narrative's unnamed "third-party land manager" into a question OPC has to answer.

## Verify against the source, not the index

- **Re-read the full transcript around each quote.** Index rows are excerpts. The best line is
  often a page away. In the Starbase comment that line was "all the traditional uses of the
  property", which the index had missed.
- **Recompute distances for the place the story names.** An index point can be a regional
  placeholder: the Starbase index put Mulberry at 11 km, and GNIS puts Mulberry Island 1.9 km
  from a plat point. State the distance as the commenter's measurement.
- **Quote only the narrator.** Interviewers' questions and summaries ("Trappers were a
  fundamental part of the land use…") are not the narrator's words.
- **Brackets and highlighting belong to the transcriber or publisher.** Never build a fact on a
  bracketed word. Label any link between the story and a record feature (a bridge, a section) as
  the commenter's reading.
- **Cite the transcript's page.** Check whether the PDF has a cover page that shifts the pages.
- **Respect the index's scope and consent.** Use only `scope: public` rows, and treat a row
  marked campaign-only as off limits.

## How to write it

- **Placement.** Give it its own Part or subsection, placed by tier (usually after the Tier 1
  and 2 parts), ending in a numbered comment. Don't spread stories through the letter, and don't
  make the letter as a whole a narrative.
- **Shape:**
  - what the applicant's document says;
  - what else the record shows;
  - one or two short chronological paragraphs headed "(outside the record; Exhibit X)", each
    sentence cited;
  - how it bears on the footprint (the commenter's distances, and the documents the story
    touches);
  - the comment.
- **Say what the narrators didn't say.** Add one sentence: "None of these speakers addressed this
  project. I cite them for the uses they describe, not for any view of the permit." Never present
  a narrator as an opponent.
- **Disclose a narrator's interest** when the narrator has one; for example, "who gave his
  interview as president of Vermilion Corporation".
- **Add a candor bullet.** Say when the accounts were recorded, that some are second-hand, and
  which parts were checked against land records.

## Exhibits and rights

- Attach only the cited pages, as one exhibit with a separator page.
- The separator page gives:
  - the source URLs;
  - the pages attached;
  - that brackets or highlighting are the source's;
  - where the comment relies on the pages.
- Archive transcripts are usually the publisher's copyright: keep quotes short and attach no
  more than the cited pages.
- Copy the source PDFs into the project's exhibit folder before building, not into a scratch
  folder.
- An unpublished story (told to the campaign, a family recording) needs the teller's permission
  before it goes in. Follow `story-atlas` and `references/community-information.md` at the plugin
  root.
