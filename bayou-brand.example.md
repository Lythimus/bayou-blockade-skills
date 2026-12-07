# Brand (TEMPLATE)

Copy this file to `~/.claude/bayou-brand.md` and replace the values. The real file lives outside
this repo, like `bayou-credentials.md` and `bayou-profile.md`, because it names who runs the
campaign. It holds no secrets and no personal narrative, so scripts may parse it.

Skills that read it:
- `campaign-site` writes the palette and font families into a new site's `src/assets/site.css`,
  and its build warns when `site.css` and this file disagree.
- `meeting-clips` takes the `video` block for clip backgrounds, panel text, the end card and the
  caption highlight.

Only the first ```` ```json ```` block below is read. Write notes anywhere else in the file. Every
key is optional: a missing key falls back to the campaign-site template's value, which is what's
shown here.

```json
{
  "name": "Campaign or group name",
  "site": "example.org",
  "palette": {
    "survey": "#EDF0EC",
    "paper": "#FFFFFF",
    "bayou": "#12343B",
    "bayou-soft": "#4A6268",
    "industrial": "#6B3FA0",
    "residential": "#F2C230",
    "deadline": "#C3202F",
    "cane": "#5E7F3A",
    "rule": "#C9D1CC"
  },
  "fonts": {
    "sans": "overpass",
    "serif": "source-serif-4"
  },
  "video": {
    "background": "bayou",
    "accent": "residential",
    "muted": "rule",
    "text": "paper",
    "caption_highlight": null,
    "bold": "overpass:800",
    "regular": "overpass:600"
  }
}
```

## Keys

- **`palette`**: the site's colour tokens, named as the `site.css` custom properties without the
  `--`. What each colour means (violet for what is proposed, red for dates only, and so on) is set
  in `skills/campaign-site/references/design.md`. Keep the meanings when changing the hexes.
- **`fonts`**: Fontsource family slugs (as in `https://fontsource.org/fonts/<slug>`), so that
  `fetch_fonts.sh` and `meeting-clips fonts` download the same files. Both must be open-licensed
  (OFL or similar) to self-host.
- **`video`**: each colour is a palette name or a `#RRGGBB` hex.
  - `background` fills the clip.
  - `accent` is used for panel labels, the hook rule and the end-card URL. It is drawn as text on
    `background`, so check the contrast.
  - `muted` is used for the source line and end-card lines; `text` for the hook and end-card title.
  - `caption_highlight` is the box behind the spoken word. `null` keeps the pycaps word-focus
    orange.
  - `bold` and `regular` are `slug:weight`, instanced from the variable font into the font cache
    by `make_clip.py fonts`, or a path to a static TTF.
