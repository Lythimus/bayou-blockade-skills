---
name: meeting-clips
description: Short captioned clips from a public meeting recording (parish council, planning and zoning, zoning board, industrial development board, a state agency hearing) for a YouTube Short, a campaign-site embed and native Nextdoor or Facebook upload. Two or three clips per meeting, chosen by bearing on the campaign goal (staff stating what a district allows, a criterion found not met, an applicant's admission, the vote, our own remarks, a resident's line that carries an argument), each rendered at 9:16 and 4:5 with word-focus captions, speaker labels, evidence panels, an end card and a sidecar .srt. Residents' spoken names and addresses are muted and never captioned. Includes locating a cut-out segment in the full recording by audio, word extraction and correction, spec checks, a YouTube description with timestamped official links, and upload through the YouTube Data API as private or unlisted. Use when the user wants to clip, caption or post part of a meeting recording, or to put a meeting moment on the campaign site.
argument-hint: "<recording or meeting> [campaign folder]"
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Skill
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "pycaps repo (github.com/francozanardi/pycaps): tags after v0.3.0, PyPI availability, render CLI flags, template JSON keys and preset/word-focus files; Playwright Chromium install; YouTube Data API revision history (videos.insert privacy default and the 2026-11-02 unverified-project change, quota buckets, captions.insert cost); YouTube Help 'three-minute Shorts' definition; Shorts UI safe zones (bottom ~340 px, right ~140 px, unofficial); Nextdoor video limits (unconfirmed); porjo/youtubeuploader flags and metaJSON keys; Google OAuth Testing-mode refresh-token expiry; Fontsource variable woff2 URL (cdn.jsdelivr.net/fontsource/fonts/<slug>:vf@latest/latin-wght-normal.woff2); conda-forge ffmpeg with libass"
  freshness-sources: "pycaps | irregular | v0.3.0 (commit e2d36ed, 2026-09-30) | -"
---

# Meeting clips

A public meeting recording holds the moments that make a campaign's case: staff reading what heavy
industry a district allows, a finding that a criterion isn't met, the vote. A two-to-four-minute
meeting excerpt reaches nobody; a 30-second captioned clip with the evidence on screen does.

This skill is a method plus one renderer. The input is a recording and a campaign folder. The
output is two or three clips, each as a 9:16 Short and a 4:5 feed video with a sidecar `.srt`,
plus the upload text and a site embed.

```bash
MC="${CLAUDE_PLUGIN_ROOT}/skills/meeting-clips/scripts"
uv run "$MC/make_clip.py" --help
```

Shell state may not carry between calls, so set `MC`, `FFMPEG` and `PYCAPS` in each call that uses
them. Work in the campaign folder (for example `<project>/campaign/video/` with `clips/`, `words/`
and `out/`), never in the plugin. Read [references/layouts.md](references/layouts.md) before
writing a spec, and [references/pycaps.md](references/pycaps.md) before installing or debugging
captions.

## Setup (once per machine)

Ask before each install or download, and give its size.

- **ffmpeg with libass** for `render`. Homebrew's ffmpeg has no `ass`, `subtitles` or `drawtext`
  filter. A conda-forge build does:
  `conda create -n video -c conda-forge ffmpeg`, then
  `export FFMPEG="$(conda run -n video which ffmpeg)"`. Check any build with
  `"$FFMPEG" -filters | grep -w ass`. Never hardcode an environment path in a file.
- **pycaps** for captions (about 150 MB with Chromium): the pinned install is in
  [references/pycaps.md](references/pycaps.md). Without it, `--captioner ass` renders the libass
  captions instead.
- **Brand:** `~/.claude/bayou-brand.md`, shared with `campaign-site`. If it doesn't exist, offer to
  copy `${CLAUDE_PLUGIN_ROOT}/bayou-brand.example.md` there. Without it the clips use the
  campaign-site template's palette. Then make the static fonts once:
  `uv run "$MC/make_clip.py" fonts --from <site>/src/assets/fonts/overpass-latin.woff2`, or with no
  `--from` to fetch the same file from Fontsource (about 40 KB). libass can't load a woff2.
- `uv` runs the scripts; their Python packages install on first run. `make_clip.py`'s environment
  is about 850 MB, mostly torch pulled in by stable-ts (measured 2026-12-06); say so before the
  first run.

## 1. Get the recording

Prefer the official host: Cablecast, Granicus, or the body's own YouTube channel, through
`yt-dlp`. For St. Charles Parish, `scp-civics:scp-meeting-record` `find` and `audio` locate and
stream the recording; use them rather than repeating their logic here. Without scp-civics, find the
body's video page and use yt-dlp.

- **Check the size first** (`yt-dlp --print filesize_approx URL`, or `curl -sI` for a direct file).
  A council meeting at 1080p runs to several GB (scp-meeting-record measured 740 MB for 19 minutes).
  Say the size and ask. For transcription alone, stream only the audio.
- Keep the full meeting local. Clips are rendered from it, never from a re-encoded copy.
- **If the user cut item segments themselves,** find each segment's offset in the full meeting:
  ```bash
  uv run "$MC/locate_segment.py" segment.mp4 full-meeting.mp4 [--near 1900]
  ```
  It cross-correlates the audio at 2 kHz and checks a second probe from the end of the segment.
  On the backtest it gave 1985.000 s against the hand-noted 33:05. Hand-read offsets have been off by
  minutes. Put the result in the spec's `show_offset`, so every official link and the speaker index
  use show time. Keep segment-time and show-time columns separate, and convert mm:ss with code:
  two hand conversions were wrong in the backtest (22:53 written as 412.9).

## 2. Transcribe with word timestamps

Run Whisper on each segment, or on the windows you'll clip, with **`condition_on_previous_text`
off and word timestamps on**:

```bash
uv run --no-project --python 3.12 --with mlx-whisper mlx_whisper segment.flac \
  --model mlx-community/whisper-large-v3-mlx --language en \
  --word-timestamps True --condition-on-previous-text False --output-format json --output-dir transcripts
```

The model is about 3 GB on first use; ask first. Off Apple silicon, use faster-whisper with
`word_timestamps=True, condition_on_previous_text=False`. scp-meeting-record's `transcribe --words`
does the same for St. Charles.

- With conditioning left on, repetition loops ("umeumeume…", "only only…") swallowed the plat vote,
  the end of one speaker's remarks and part of another's.
- Build a **timed speaker index** in show time, in the scp-meeting-record format: who speaks when,
  and the quotable lines with time ranges. Choose clips from the index, not from the raw transcript.
- A long transcription log can stall for minutes while still running. Check the process before
  killing it.

## 3. Confirm votes and names by ear

- A roll call can be inaudible to Whisper even after a level boost and a prompt with the roster.
  Have the user confirm it.
- Check names against a roster (scp-meeting-record `roster` and `names` in St. Charles; the body's
  member list elsewhere). Whisper writes near-misses ("Durant", "Duran") and invents names
  ("Comer").
- A motion "to consider" lets the mover vote no. Don't call that an error.

## 4. Choose two or three clips

Rank by bearing on the campaign goal (for a rezoning fight: stopping the heavy-industry district).
Make a few clips, not a montage. Categories that worked:

1. staff stating what a district or permit allows (the use list);
2. staff findings, especially a criterion found not met;
3. our own remarks, carried by evidence panels;
4. a resident's line that carries an argument ("they don't need 1,000 acres");
5. the vote and "forwarded to Council".

Applicant admissions and commitments come next. Show the user the candidate list with show times
and the line each one carries, and let them pick.

## 5. Extract and correct words

```bash
uv run "$MC/make_clip.py" words transcripts/segment.json START END > words/NAME.json
```

This writes one word per line and merges Whisper's split tokens ("1" ",000", "100" "-year"). Then
correct the text by hand:
- names, district codes ("M-2", not "M2"), road numbers ("LA 3127"), possessives;
- punctuation and capitals, so sentences split cleanly into caption lines;
- remove stutters.

Leave the times alone, with one exception: **Whisper word end times run early.** Before setting a
cut's end, look at the audio:

```bash
uv run "$MC/make_clip.py" envelope full-meeting.mp4 2494.8      # dBFS every 50 ms around that time
```

Put the cut where the level drops to the room's floor. One backtest clip clipped the end of
"everything" by 0.35 s.

## 6. Write the clip spec

Copy [templates/clip.example.json](templates/clip.example.json); every key is explained there. In
short:
- all times are source seconds, so trimming a cut never shifts words, mutes, labels or panels;
- `cuts` are kept stretches, in output order. A sub-second gap drops a stutter. Don't cut a pause
  you can't hear clearly; you might drop a word.
- `sources` joins two recordings in one clip (the rezoning item and the plat item, for example).
- `shots` switch between venue crops. Copy the venue's `venues.json` into the clip folder
  ([references/layouts.md](references/layouts.md)); St. Charles's chamber is in
  `scp-civics:scp-meeting-record` `references/venues.json`.
- `labels` give the speaker's role; `panels` hold the evidence; then the `hook`, `end` card and
  `source_line`.

Then check it:

```bash
uv run "$MC/make_clip.py" check clips/NAME.json
```

`check` reports missing files, panels out of order, labels and shots outside every cut, and cuts that
land inside a word. A word that straddles a mute span's edge is an error, and `render` refuses the
spec until the span covers the whole word: the caption would be dropped, but part of the name would
still be heard.

## 7. Render, look and listen

```bash
uv run "$MC/make_clip.py" render clips/NAME.json --frames 1,8,20     # both formats, pycaps captions
uv run "$MC/make_clip.py" sheet out/NAME-916.mp4 --band 916          # caption band at 6 fps
uv run "$MC/make_clip.py" probe out/NAME-916.mp4                     # 1080x1920, 30 fps, about -16 LUFS
```

- Look at the stills and the caption strip yourself. The user then watches every render whole before
  anything is posted.
- The silent end card pulls integrated loudness to about −17.7 LUFS on a short clip. That is
  expected.
- `--captioner ass` uses the libass fallback; `--captioner none` writes `NAME-FMT-nocap.mp4` for
  trying other caption tools. `--out-dir` writes somewhere other than the spec's `out`.

## 8. Check every on-screen line

Every hook, label, panel and end-card line is checked against the campaign's fact base: its public
wording and its wording to avoid ([project layout](../../references/project-layout.md)). Use plain
numbers. Burn in no future dates: a meeting can move, and the date can be corrected in the post
text but not in the video. Check names in capitals, since captions are uppercased.

## 9. Distribute

- **YouTube Short:** `make_clip.py describe clips/NAME.json` drafts the description with each
  line's show time and official link. Upload as private or unlisted, through the Data API if the
  user has set it up, with the `.srt` as captions. The user publishes. Setup, metadata and current
  policy are in [references/youtube.md](references/youtube.md). Ask which channel, and ask before
  every upload.
- **Campaign site:** one clip per page, with the click-to-load facade and a "What was said" evidence
  block (`bayou:campaign-site`, `references/components.md` "Meeting clip"). The poster image is a
  frame from the render. Deploy follows campaign-site's dry run and the user's yes.
- **Nextdoor and Facebook:** upload the 4:5 file natively; a YouTube link plays poorly in those
  feeds. Write the post text with `bayou:nextdoor-campaign`, with the same ask as the end card.
- **Never re-upload a whole meeting.** Every public speaker reads a home address, and auto-captions
  make it searchable. Link the official recording at the moment instead.

## Privacy rules

These rules were decided by the user, for any body and any campaign.

- Residents may be shown without consent only if they are not identified. Label them by town only
  ("Destrehan resident").
- **Mute and never caption** a resident's spoken name or address (`mute` spans). Any word that
  overlaps a span is dropped before a captioner sees it, and pycaps is always handed the transcript,
  never left to transcribe on its own. A span that cuts through a word is an error until it is widened.
- Prefer cutting around a name to muting it when the sentence allows; a clean cut is less jarring
  than silence.
- Trim self-identifying asides ("I've lived on Smith Lane for 40 years"). Faces stay.
- Officials, staff and the applicant are named.
- The same rules apply to the post text, the description and the site's evidence block.

## Gotchas

1. **ffmpeg needs libass** for `render` (Setup). `envelope`, `sheet` and `probe` work with any
   ffmpeg.
2. **Use existing tools, don't hand-roll:** stable-ts for grouping and the SRT, pysubs2 for ASS,
   pycaps for captions, and scp-meeting-record for St. Charles recordings, captions and rosters.
3. **libass fallback:**
   - libass re-centres a line when one word scales inline, which reads as jitter. The renderer pins
     each word with `\an5\pos` and scales a coloured copy about its own centre.
   - libass `\fs` is ascent+descent, not the em size, so words are measured with Pillow at
     `fs × upm/(ascent+descent)`.
   - stable-ts's own `\k` karaoke leaves earlier words highlighted.
4. **libass won't load woff2 or choose a variable weight.** `make_clip.py fonts` instances static
   TTFs with fontTools and renames each family ("Overpass ExtraBold").
5. **pycaps:** it refuses to overwrite its output, uppercases words, and keeps commas. See
   [references/pycaps.md](references/pycaps.md).
6. **Split tokens and early word ends** (step 5); **mis-converted mm:ss** (step 1).
7. **A text-only panel is drawn at hook size and centred**; a long one wraps to many lines, so
   keep it under about 20 words.
