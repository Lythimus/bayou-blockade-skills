---
metadata:
  freshness-cadence: "evergreen"
---

# Translating outreach pieces

Read this before translating a flyer, door hanger, church-bulletin notice, radio spot, event post or
Nextdoor post. It is the shared procedure behind `bayou:press-kit --translate` and
`bayou:nextdoor-campaign --translate`. Agency letters and comments are not translated; see "What stays
in English".

Skills that link here: `commitment-map`, `press-kit`, `nextdoor-campaign`, `hearing-turnout`, `campaign-site`,
`kit-dissemination`. Shared references that link here: `lay-comment.md`.

## The rule

**A translation Claude drafts is a draft until a fluent reader has checked it.** The reader's name goes
in the piece's `reviewed_by:` front matter only after they have read the whole piece, aloud if it is
radio. Until then:
- `render.py` prints a red DRAFT TRANSLATION band across the proof;
- `kit_lint.py` warns on every unreviewed piece;
- nothing in that language is printed, posted, aired or handed out.

If no fluent reader can be found, don't distribute that language. Say so to the user instead of
shipping an unchecked translation. A wrong date or a mistranslated ask does more harm than no
translation at all, and it costs the group trust with the people it was meant to reach.

A good reviewer lives in or near the community the piece is for, and speaks the language as it is
spoken there:
- **Vietnamese:** the southern speech of the Gulf Coast fishing families who came after 1975, not a
  textbook or northern register.
- **Spanish:** the Mexican and Central American Spanish of the parish's workers and families.
- **Louisiana French:** a Louisiana French speaker, not a France-trained one. The vocabulary for
  land, water and government differs.

A church, a fishing association or a community group that already serves the language is the usual
route to a reviewer. Ask before naming anyone in public material. `reviewed_by:` is a working note,
and `render.py` doesn't print it.

## Which languages

Use `bayou:hearing-turnout`'s check:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/hearing-turnout/turnout.py languages --parish "<parish>"
```

It flags a language group when enough people in the parish or a tract speak it at home and speak
English less than "very well". The thresholds are this plugin's planning heuristic, not a legal
threshold. Read its limits before deciding:
- **"French, Haitian Creole and Cajun"** is one Census group, and most Louisiana French speakers
  report speaking English "very well". A French piece is a choice about reach and respect for older
  fishers and elders, not something the count will flag.
- **"Other Asian and Pacific Island languages"** hides Khmer, Lao and others. Where it shows up near
  a fishing community, ask the community which language it means before translating.
- **Tract counts have large margins of error.** The command marks unreliable estimates. Don't print
  them as facts.
- **The counts are languages spoken at home.** They don't measure who reads that language. For an
  older audience that reads little, a radio spot or a person at the door can do more than a flyer.

## What gets translated

- **Translated:** flyers, door hangers, church-bulletin notices, radio spots and the community-
  calendar listing, the event post, and Nextdoor posts.
- **Not translated:** the press release and media advisory. Reporters get English unless the user
  knows an outlet in that language and asks for one.
- **Not the SAFE letters.** An acronym only works in the language it spells. A translated piece that
  tells people what to write carries the four parts as translated sentence starters, without the
  letters ([lay-comment.md](lay-comment.md)).
- **Also English:** the campaign site. It carries English only unless the user decides otherwise. A
  translated flyer can point to the English page, but say in the translation that the page is in
  English.

## What stays in English

- **Letters and comments to agencies.** Hearing requests, extension requests, notice-list requests and
  public comments go in English. They become part of the record, and their wording was chosen to match
  a rule. A hearing request may ask the agency to publish a translated notice and to provide an
  interpreter (`hearing-turnout` Step 2). It asks; it doesn't claim a duty.
- **Proper names, as written:** the parish name, agency and company names, ordinance and case
  numbers, statute citations, and the street address. Keep them exactly as they appear in English,
  so a map app finds the address and a reader can match the flyer to the notice. On first mention,
  add a short description in the translation: "St. Charles Parish (the local government)".
- **Web addresses and email addresses.**

`kit_lint.py` checks that a translated flyer, door hanger or event post gives the street address
exactly as the English one does.

## Pitfalls

### "Parish" is not the church

Dictionaries and machine translation render Louisiana's "Parish" as the church parish: Vietnamese
*giáo xứ*, Spanish *parroquia*. On a flyer that says "not from St. Charles Parish", this reads as
"not from the church". That is the wrong message, and worst of all in a church bulletin.

- Keep "St. Charles Parish" as the proper name.
- Add the reviewer's choice of local-government word once, such as Vietnamese *chính quyền địa
  phương* or Spanish *el gobierno local*.
- Louisiana French *paroisse* is the civil term, so it is fine there.

`kit_lint.py` warns when a Vietnamese, Spanish, Portuguese or Tagalog piece uses the church word.
Sometimes the church word is meant, as in a bulletin naming the church's own parish. The reviewer
decides.

### Dates, times and numbers

The linter compares each translation's numbers with the English piece's, so write them the same way:
- **Times** (print and posts): keep the English style ("6 p.m."), or the language's word for evening after the same
  numeral ("6 giờ chiều", "6 de la tarde"). Don't convert to 18:00: 18 is a number the English
  doesn't have.
- **Dates:** spell out the month ("3 de diciembre"). Never write 3/12 or 12/3. Day and month order
  differs by language, and an all-numeral date is a misread hearing night. Vietnamese numbers its
  months ("ngày 3 tháng 12"); the linter accepts the month number and checks it against the English
  month.
- **Thousands:** Spanish and Vietnamese write 1.088 where English writes 1,088, and the linter treats
  both as the same number. Use the reader's convention.
- **Radio:** English radio copy spells numbers out ("six p.m.", "December third") so the announcer
  reads them right. Spell them out in the translation too ("sáu giờ chiều", "seis de la tarde").
  A numeral in the translation is a number the English lacks, and the linter fails it.
- **Weekdays:** the linter checks English weekdays against the date. It can't check a translated
  weekday, so the reviewer does.

### "Hearing" is not a trial

The words for "hearing" in some languages suggest a courtroom. The translation should make clear that
it is a public meeting, that anyone may attend, and that speaking is optional. Spanish *audiencia
pública* and Vietnamese *buổi điều trần công khai* do this. The reviewer confirms the plain word people
there use.

### Status and immigration

Spanish and Vietnamese readers may hold back from a government meeting for fear of being asked for
papers. Don't promise anything about who will be at the meeting. Say what's true: it is a public
meeting, and no one has to sign in to listen. Confirm that sign-in rule with the agency before
printing it, and leave it out if unconfirmed.

### Tone and length

- Translations run longer, often 15–30% for Spanish and Vietnamese. The English budgets still apply
  to the English piece. For a translated flyer or door hanger, the proof decides: one page, date
  readable across a room, nothing under the knob hole.
- Radio copy is read by the reviewer at a natural pace and timed.
- The register is plain and neighbourly, the same as the English. No legal phrasing the English
  piece doesn't have.

### Fonts

`render.py` uses system fonts. Arial and Helvetica Neue cover Vietnamese and Spanish diacritics on
macOS and Windows. Khmer and Lao need a font installed. In Canva, pick a font that has the script, and
check the exported PDF by eye for missing or stacked diacritics.

## File layout

- **Press-kit pieces:** one file per piece, named `<piece>.<lang>.md` (`flyer.es.md`,
  `door-hanger.vi.md`), with front matter:

  ```
  ---
  piece: flyer
  lang: es
  reviewed_by:
  ---
  ```

  The `## Facts used` list stays in English, the same lines as the English piece.
- **Nextdoor posts:** one file per language beside the English series, named
  `<stem>.<lang>.md` (`esperanza-pz-nextdoor-posts.vi.md`). Optional front matter holds `lang:` and
  `reviewed_by:`. Keep the English post headings exactly (`**Post 3 — Friday, November 13**`) so each
  translated post pairs with its English post.
- **Language codes:** `es` Spanish, `vi` Vietnamese, `fr` French (write Louisiana French, and say so
  to the reviewer).

Lint English and translations together, so the number check has its pairs:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/skills/press-kit/scripts/kit_lint.py --campaign <campaign.json> \
  flyer.md flyer.es.md flyer.vi.md \
  --nextdoor posts.md --nextdoor posts.vi.md
```

## Not verified

- **Whether LDEQ, a parish or the Corps must translate a notice or provide an interpreter.** Federal
  language-access policy changed in 2025, and this plugin hasn't read what now binds a federal-funds
  recipient under Title VI. The hearing-request template asks without citing a duty. EPA's and DOJ's
  disparate-impact rules were vacated in September 2026 (`skills/public-comment/references/federal-hooks.md`,
  Title VI entry), so don't cite 40 C.F.R. 7.35(b) as the duty.
- **Station and platform rules for non-English content.**
