# Layouts, safe zones and shot presets

Pixel geometry lives in `clipcore.LAYOUTS`; this file says why it is what it is.

## 9:16 (1080×1920): YouTube Short

| Band | y range | What |
|---|---|---|
| Source line | 46 | Body, date, channel, in the brand's muted colour |
| Video | 110–718 | The shot, 1080×608 (16:9) |
| Caption band | 718–990 | pycaps word-focus, one line, centred at y 854 |
| Panel | 1010–1600 | Panel label and image; text-only panels are centred here at hook size |
| Image overflow | to 1800 | Images may run under the platform UI; text may not |

- Platform UI covers roughly the **bottom 340 px** and the **right 140 px** (title, channel, like
  and comment buttons). This is a rule of thumb from looking at Shorts; YouTube publishes no exact
  safe zone. Text is laid out within `x 60 … 940` and above `y 1580`.
- The speaker label sits at the bottom-left of the video.

## 4:5 (1080×1350): Nextdoor and Facebook feeds

| Band | y range | What |
|---|---|---|
| Source line | 20 | |
| Video | 72–680 | |
| Captions | 530–665 | Over the bottom of the video, usually the backs of the audience |
| Panel | 700–1320 | |

- There is no room for a separate caption band. An earlier banded 4:5 was "cramped".
- The speaker label moves to the top-left of the video, out of the captions' way.
- Feed posts have no overlay, so the margins are an even 60 px.
- Nextdoor's video limits were not confirmed from Nextdoor itself (2026-12-06). Third-party
  schedulers list a 500 MB file limit and no length limit. A 30–60 s 1080×1350 render is 5–15 MB.

## Overlays

- Overlays may cover part of the video. Panels don't need to be full-frame.
- The hook (first 1.5–2.5 s) states the point in under ten words.
- The end card holds the next decision and the ask, and the site URL on one line. The URL shrinks
  to fit; it can't wrap, and once ran off-screen.
- No burned-in future dates.

## Shots and venue presets

A shot is a crop of the source frame, `[x, y, width]` in source pixels, with the height following
at 16:9. Shots switch with hard cuts on the output timeline. Start wide and cut to the speaker,
or switch between the two. Use wide when the speaker's position is unknown (staff at a front
table); use the podium crop for public speakers.

Named crops come from a `venues.json` beside the clip specs or up to three folders above them:

```json
{"venues": {"council-chamber": {"name": "…", "camera": "where the camera is and who stands where",
  "presets": {"wide": [240, 150, 1440], "podium": [382, 330, 996]}}}}
```

A spec picks one with `"venue": "council-chamber"`. If the file has a single venue, it is used
without naming. A spec can add or override crops in its own `presets` block.

To make presets for a new room:
1. Grab stills from the recording: `ffmpeg -ss T -i meeting.mp4 -frames:v 1 still.png`. Take
   one with a public speaker at the podium and one with staff presenting.
2. Choose the crops that frame the room and the podium.
3. Render one clip with `--frames` to check them.

Venue files are public facts about a chamber camera, so they belong with the place. St. Charles
Parish's chamber is in `scp-civics:scp-meeting-record` (`references/venues.json`); copy it into
the campaign's clip folder.
