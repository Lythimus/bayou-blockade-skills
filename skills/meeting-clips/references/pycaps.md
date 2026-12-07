# pycaps as the caption renderer

pycaps (https://github.com/francozanardi/pycaps, MIT, alpha) lays out each caption line first. It
renders every word state as an image in headless Chromium from CSS, then animates the images.
Nothing reflows, and the style is plain CSS.

The style chosen for clips is the short-video kind: one to three words on a line, all caps, and a
coloured box that jumps to each word as it is spoken. Three renders of the same clip were
compared: the built-in libass captions, pycaps `hype` and pycaps `word-focus`. **word-focus** won.
`hype` was rejected because its italic comic font is hard to read and its fade between lines
leaves the band briefly empty.

The libass renderer stays as a fallback (`--captioner ass`). It needs no browser and no extra
install, and it is the only option where Chromium can't be installed.

## Install

pycaps is not on PyPI (checked 2026-12-06: the README says "not yet available on PyPI"). Install
it as a uv tool pinned to the tested commit, with Playwright alongside. The `[base]` extra would
pull in openai-whisper and torch, which aren't needed because pycaps never transcribes here.

```
uv tool install --python 3.12 \
  "pycaps @ git+https://github.com/francozanardi/pycaps.git@e2d36edfa08e3307d65b15bb20f17399dc2c9b40" \
  --with playwright
~/.local/share/uv/tools/pycaps/bin/playwright install chromium
export PYCAPS="$HOME/.local/bin/pycaps"
```

- That commit is tag v0.3.0, dated 2026-09-30, and was still the head of `main` on 2026-12-06.
  The README lists Python 3.10, 3.11 and 3.12 as tested.
- **Ask before installing.** It is a third-party alpha tool, and the Chromium download is about
  150 MB.
- `~/.local/bin` is often not on PATH in non-interactive shells, so the renderer reads `$PYCAPS`
  and then falls back to `shutil.which("pycaps")`. Never hardcode the path.
- Behind TLS inspection, the Chromium download fails until `NODE_EXTRA_CA_CERTS` points to a CA
  bundle that trusts the inspecting certificate.
- pycaps needs an ffmpeg on PATH. Any build works; libass isn't needed for this step.
- The template's font (`resources/black.ttf`) is not copied into this plugin. The renderer reads
  it from the installed pycaps package (`pycaps/template/preset/word-focus/resources`), found
  through the interpreter named in the `pycaps` launcher's first line.

## Pipeline

pycaps only burns captions onto a finished video, so it runs as a second pass:

1. **Render the edit without captions.** Cuts, crops, background stills, panels, speaker labels
   and the end card are all in this render. The audio is muted, high-passed and
   loudness-normalised. `make_clip.py render --captioner pycaps` writes it as
   `work/<fmt>-base.mp4`.
2. **Write the transcript from the corrected words on the output timeline**, in Whisper JSON:
   ```json
   {"language": "en", "segments": [
     {"id": 0, "text": "…", "start": 0.0, "end": 4.2,
      "words": [{"word": "Heavy", "start": 0.12, "end": 0.40}, …]}]}
   ```
   Pass `--transcript-format whisper_json`. Under `auto`, pycaps guesses from the keys.
   - **Privacy:** muted words (residents' names and addresses) are already gone from this list.
     pycaps must never transcribe the audio itself, because muted spans would come back as
     captions. Always pass `--transcript`.
   - A new segment starts at any pause over 0.6 s. pycaps then applies its own splitters.
3. **Write a per-format config** in the work folder from the template JSON. `css` and
   `resources` are made absolute: the loader joins them to the config's folder, and an absolute
   path passes through unchanged. The layout keys come from the caption band (below). A brand
   `caption_highlight` writes a copy of the CSS with that colour.
4. **Run:**
   ```
   pycaps render --input base.mp4 --output burned.mp4 --config fmt-pycaps.json \
     --transcript fmt-transcript.json --transcript-format whisper_json --video-quality high
   ```
   It takes about 10–25 s for a 35 s 1080×1920 clip.
5. **Mux:** the video comes from pycaps, and the audio comes untouched from the base render
   (`-map 0:v -map 1:a -c copy -shortest -movflags +faststart`). pycaps re-encodes audio, so
   this avoids a second AAC generation and any loudness drift.

## Template: word-focus, tuned

`pycaps/word-focus/` in this skill holds the tuned `pycaps.template.json` and `styles.css`, with
pycaps's LICENSE. Differences from the stock preset:

- **Layout:** `max_number_of_lines` and `min_number_of_lines` are both 1;
  `on_text_overflow_strategy` is `exceed_width`; `vertical_align` is `center`.
- **Splitters:** `split_into_sentences`, then `limit_by_words` 3, then `limit_by_chars` 1–15.
- **Effect:** `remove_punctuation_marks` drops periods only, except `...`.
- **CSS:** `.word { font-size: 22px; }` (stock is 24px). The orange `#f76f00` box in
  `.word-being-narrated` is kept unless the brand sets `caption_highlight`.

What each change fixes:
- Stock word-focus splits at 15–20 characters over two lines, which gives four to six words on two
  or three lines.
- `limit_by_words` 3 alone was not enough. A three-word line of long words ("ENGINEERING HAS PUT")
  ran from edge to edge. Under the default `exceed_lines`, "ROSS, DORAND, AND" wrapped onto two
  lines even with `max_number_of_lines` set to 1. The 15-character splitter, `exceed_width` and
  22px fixed both.
- `max_width_ratio` stops being a hard limit once a line can't be split further. The character
  limit is what keeps text inside the margins.
- Text size follows frame height: the device scale factor is set from video height, so the same
  CSS draws smaller at 1080×1350 than at 1080×1920. That suits 4:5, but look at it.

## Placement

pycaps has no pixel placement. It centres each line across the full width and places it vertically
by `vertical_align` (`top`, `center` or `bottom`) plus an `offset` from −1 to 1. For `center`,
`top = (H − h) × (offset + 0.5)`. So for a band centred at `cy`:

```
h      ≈ 0.052 × H          # one word-focus line is about 5% of frame height
offset = (cy − h/2) / (H − h) − 0.5
max_width_ratio = (W − 2 × side_margin) / W
```

`clipcore.pycaps_layout()` computes this, and the tests pin it:
- **9:16:** band y 718–990 gives offset ≈ −0.058; the 140 px right UI margin gives ratio 0.74.
- **4:5:** captions over the bottom of the video at y 530–665 give offset ≈ −0.06 and ratio 0.89.

The CLI also has `--layout-align` and `--layout-align-offset`, but no width flag, so a per-format
config is written instead.

## Gotchas

- **pycaps refuses to overwrite its output** (`ValueError: Output video path already exists`). The
  renderer deletes it first and prints pycaps's own stderr on failure.
- **`--config` and `--template` are alternatives.** A custom template is a folder holding
  `pycaps.template.json`; pass that JSON as `--config`.
- **Splitters run on the supplied transcript too.** `--transcript` skips only transcription.
  `--subtitle-data` skips splitting and tagging as well, which helps once a pycaps document has
  been edited by hand.
- **Words come out in capitals** (`text-transform: uppercase`). Check that names read well in caps.
  The corrected text is still what's shown, so "M-2" and proper names survive.
- **Commas stay** ("ROSS, DORAND,"), because only periods are removed.
- **pycaps writes temporary files beside its working directory**, so it runs with `cwd=work`.
- **The sidecar `.srt` comes from the corrected words**, through stable-ts, not from pycaps. It
  uses ordinary subtitle lines of up to 42 characters, because it is read on its own as the
  platform caption track.
