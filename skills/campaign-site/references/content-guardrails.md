# Pre-publish checklist

Run on every new or changed page before `deploy.sh --go`. Report each item as pass, or
name the line that fails.

## Facts
- [ ] Every factual claim traces to an item in the project's vetted public fact base,
      and carries a `source` sidenote naming the document (and page or section).
- [ ] Nothing comes from material the fact base marks internal, unconfirmed, or not for
      public use (index-only land records, unread acts, third-party claims without the
      document, leads).
- [ ] The project's "don't say" list was checked line by line against the page.
- [ ] Numbers, names and quotes match the source document, not an OCR text layer or
      auto-captions.
- [ ] Each figure a source frames a particular way (a loan, a match, a reimbursement) is
      quoted with that framing and the document named.
- [ ] Unknowns are stated as questions, not as accusations.

## Editorial
- [ ] The spine is one sentence and a neighbor could repeat it.
- [ ] Visible body text is within budget (about 800 words, 900 at most) and every visible
      section serves the ask.
- [ ] Any number from a document that may be superseded carries its date, and the spine
      doesn't depend on it.
- [ ] Read only the h2s and `<summary>` lines: the argument is intact, and no summary is a
      generic label.
- [ ] The date, place, ask and one point to make are visible with every block closed.

## Dates and action
- [ ] The action's date, time and place match the posted agenda or legal notice. If they
      don't exist yet, `date_confirmed` is `false` and the page says "expected".
- [ ] The ask is about the decision itself (deny, strike a part, defer for a study), and
      it's the same ask the posts and emails make.
- [ ] Comment recipients and subject lines are the agency's current ones.
- [ ] The deciding body is named correctly (for example, the Planning & Zoning
      Commission is not "the zoning board").

## Privacy and identity
- [ ] No home addresses, health information, family details, or private contact
      information about the site's authors or anyone else. Use only what the authors
      have already made public or have approved for this page.
- [ ] Private individuals aren't named. Name companies and public officials by role.
      Name a third party who raised an issue only with their permission, unless they said it
      in an intentionally public place (a published book or archive, a public hearing, a filed
      comment); `bayou:story-atlas` records which.
- [ ] No images or copies from portals whose terms bar redistribution (some clerk of
      court portals). Cite instrument numbers instead.
- [ ] If the campaign is not a registered organization, the page doesn't present it as
      one, and nothing invites donations to it as one.

## Build
- [ ] `python3 build.py` exits 0 with no unexplained warnings.
- [ ] `rg -i` over `dist/` for the authors' street, phone, health terms, `.csv`, `.xlsx`:
      no hits.
- [ ] At phone width, the action panel is reachable without scrolling past background.
