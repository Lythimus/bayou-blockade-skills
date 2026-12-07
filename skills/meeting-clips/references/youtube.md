# YouTube: description and upload

The user posts clips to their own channel. The skill drafts the text and, if the user has set it
up, uploads through the YouTube Data API as **private or unlisted**. The user watches the
upload in Studio and publishes it there. Each upload is an outward-facing action, so ask before
each one, even when an earlier upload in the session was approved.

## What counts as a Short

YouTube Help (checked 2026-12-06): uploads "with a square or vertical aspect ratio up to three
minutes in length will be categorized as Shorts". 16:9 or longer than three minutes is
long-form. The 9:16 render is the Short. The 4:5 render also counts as a Short if uploaded, but
it is made for Nextdoor and Facebook feeds.

## Description: `make_clip.py describe`

`describe SPEC` prints a draft from the spec and the corrected words:
- the hook;
- each cut's show time (official recording time, through `show_offset`), its speaker label and
  the words spoken;
- the end card's call to action and URL;
- the source line and the official recording link.

If `official_url` contains `{t}`, each line gets its own link at that second. Cablecast has no
time parameter, so for it give the bare URL and the times are listed as text.

Then edit by hand:
- **Title:** 100 characters at most. Name the place and the decision, not the date.
- **Dates:** a date in the description can be corrected later; a date burned into the video can't.
  Leave out an unconfirmed meeting date ("an upcoming meeting").
- **Every line against the campaign fact base:** its public wording, and its wording to avoid.
- **Residents:** labelled by town in the description too. No names.
- **Hashtags:** two to four, place and topic.

Upload the `.srt` as English captions. The captions are already burned in; the track is for
search and for viewers who use CC.

## Upload through the Data API

As of 2026-12-06, from Google's revision history and quota page:
- **2026-11-02:** uploads from unverified API projects are **no longer locked to private** (this
  reverses the 2020-07-28 policy). If `privacyStatus` is omitted, an upload defaults to
  **public**. Always set it.
- **Quota (2026-06-01 and the quota page):** `videos.insert` has its own bucket, 1 unit per call,
  100 uploads a day per project. `captions.insert` costs 400 of the 10,000 daily units shared by
  the other endpoints.
- **2025-12-04:** an upload's cost fell from about 1,600 units to about 100. Older guides still
  quote the old figure.

### Route: porjo/youtubeuploader

A maintained Go command-line uploader (Apache-2.0; v1.25.5 was the latest release on
2026-12-06). Install from its releases page or `brew install youtubeuploader`. Ask first; it is
third-party.

**One-time setup, done by the user** (an agent cannot create the Google Cloud project or consent
for them):
1. Create a Google Cloud project and enable **YouTube Data API v3**.
2. Configure the OAuth consent screen as **External**, leave it in **Testing**, and add the
   channel owner's Google account under Audience → Test users.
3. Create an OAuth client ID of type **Web application**, with authorised redirect URI
   `http://localhost:8080/oauth2callback` (the tool's default `-oAuthPort` is 8080).
4. Save the downloaded JSON as `~/.claude/bayou-youtube/client_secrets.json`. Keep the token
   there too (`-cache ~/.claude/bayou-youtube/request.token`). Both stay outside the repo and
   outside the campaign folder, like `bayou-credentials.md`.

A consent screen left in Testing gets refresh tokens that **expire after 7 days** (Google OAuth
docs). Expect a browser sign-in again after a week. Publishing the consent screen (Audience →
Publish app, after Branding has a home page, a public privacy-policy URL and its authorized domain)
avoids this. The YouTube upload scope is sensitive, so Google says to submit for verification; for
a single owner account it works unverified, with an "unverified app" warning at sign-in and a
100-user cap. Published unverified on 2026-12-06 and not re-tested for token lifetime yet. A token
issued while in Testing keeps its 7-day expiry, so sign in again once after publishing.

**Each upload:**
1. Write `NAME-youtube.json` beside the render:
   ```json
   {"title": "…", "description": "…", "tags": ["…"], "privacyStatus": "private",
    "madeForKids": false, "containsSyntheticMedia": false, "categoryId": "25", "language": "en",
    "embeddable": true}
   ```
   - `privacyStatus` is `private` or `unlisted`, never `public`.
   - `madeForKids` is always set explicitly.
   - `containsSyntheticMedia` is false: the footage is a real recording. The captions and panels
     don't change that.
   - Category 25 is News & Politics.
2. Show the user the title, description and file, and ask.
3. Run:
   ```
   youtubeuploader -secrets ~/.claude/bayou-youtube/client_secrets.json \
     -cache ~/.claude/bayou-youtube/request.token \
     -filename out/NAME-916.mp4 -caption out/NAME.srt -metaJSON out/NAME-youtube.json
   ```
   Values in `-metaJSON` override flags. The tool's own `-privacy` default is `private`; don't
   rely on that, and set it in the JSON.
4. Report the video ID and the Studio link. The user checks the captions and the Shorts
   classification in Studio, then publishes.

The ID goes into the campaign site's clip facade (`data-youtube`) only after the user has made the
video public or unlisted.

## Without the API

Upload in YouTube Studio by hand: file, title, description, captions (Subtitles → Upload file →
"With timing"), audience "No, it's not made for kids", visibility.
