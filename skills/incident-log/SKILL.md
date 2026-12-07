---
name: incident-log
description: Log what residents near an industrial site see, smell, hear or photograph, and turn each entry into DRAFT complaints routed to the right body (LDEQ phone line or online form, National Response Center, Corps of Engineers, Coastal Management, Conservation and Energy, EPA, parish). Keeps the observer's sharing scope, SHA-256 hashes of original photos with GPS-stripped copies, and the wind, satellite fire detections and AirNow/PurpleAir readings for the hour. Later finds LDEQ's own record in EDMS by incident number (T-NNNNNN) and NRC reports in the parish. Use when someone reports a flare, odor, smoke, spill, sheen, fish kill, wetland fill or noise, asks where to complain, or wants to know what LDEQ did with a complaint. Never files or sends anything.
allowed-tools: Bash, Read
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "routing.json contacts and filing URLs (LDEQ, NRC, Corps, OCM, DCE, EPA, parish); IEM and PurpleAir enrichment APIs"
---

# Incident log

A complaint that names the time, the place, the wind and a photograph with a hash gets investigated;
one sent the next day without them usually doesn't. This skill records the observation once, attaches
the public records for the same hour, drafts the complaint for each body that has jurisdiction, and
later pulls the agency's own report back out of EDMS.

Script: `skills/incident-log/incident_log.py` (stdlib only, Python 3.9+). Routing:
`references/complaint-routing.md` (read it before drafting) and its machine copy `routing.json`.

## Rules

- **Danger first.** If anyone is hurt, a release is spreading, or people may need to shelter or leave,
  tell the user to call 911 before anything else. `new --emergency` puts 911 at the top of the route.
- **Draft only.** The script writes drafts to `<log>/drafts/`. It never submits a form, sends an email,
  or places a call. Filing is the user's act; record it afterwards with `filed`.
- **The log never goes in this repository.** It holds names, home locations and photos. Use a campaign
  dossier directory; the script refuses a path inside the plugin.
- **Sharing scope belongs to the observer.** `--scope` is one of `private`, `campaign`, `agency`,
  `public-anon` or `public-named`. Left out, it is *unresolved*: drafts carry the flag
  `[Sharing scope unresolved: confirm use of this account in the … complaint.]` and exports leave the entry
  out. `draft` refuses `private` and `campaign`. Same rules as `references/community-information.md`.
- **Anonymous means the phone.** LDEQ's online form refuses anonymous complaints; the draft says so and
  points to SPOC, 225-219-3640.
- **Low-cost sensor numbers carry the CAMRA disclosure.** Any draft or export that includes a PurpleAir
  reading prints the disclosure from `skills/public-air-monitors/references/louisiana-camra-guidelines.md`.
  Never phrase it as a violation.
- **Originals are never changed.** `photos` hashes the original; `--share-copy` makes a JPEG with all
  metadata removed (exiftool) and confirms no GPS remains; `verify` re-hashes.
- **Times are Central.** `--start` is read as America/Chicago unless it ends in `Z` or an offset. Photo
  EXIF without an offset is assumed Central, and the record says so.
- **Observe from public ground.** Photos, video and odor notes are taken from a public road, a public
  sidewalk or the observer's own property, never from a plant, a right-of-way, a levee or a
  construction site, and never by drone. Read [organizer-legal-risk](../../references/organizer-legal-risk.md) before asking residents to document.
- **Synthetic entries** (`--synthetic`, for tests and backtests) are bannered in every draft and never
  exported beyond the campaign. Keep them in a scratch log.

## Commands

```bash
IL="python3 skills/incident-log/incident_log.py"     # put --json before the command for JSON
LOG=~/campaigns/norco/incident-log

$IL init $LOG
$IL new --log $LOG --type odor --start "2026-11-18 21:40" --end "2026-11-18 22:30" \
    --address "123 Example St, Norco, LA" --home \
    --what "Rotten-egg smell, worse near the levee; headache." \
    --observer "Name as they want it" --scope agency \
    --facility "Shell Norco" --ai 1406 --ai 26336 --source-lat 30.005 --source-lon -90.401
$IL photos   --log $LOG ID --add IMG_0412.HEIC IMG_0413.HEIC --copy --share-copy --max-mb 3
$IL enrich   --log $LOG ID                     # wind, FIRMS, AirNow, PurpleAir
$IL route    --log $LOG ID [--coastal yes|no]  # or: $IL route --type fill --coastal unknown
$IL draft    --log $LOG ID --body ldeq-phone   # bodies: ldeq-phone ldeq-form ldeq-radiation nrc usace ocm dce epa parish
$IL filed    --log $LOG ID --body ldeq-phone --date 2026-11-18 --method phone --ref T-231004
$IL followup --log $LOG ID [--incident T-231004] [--days 60] [--nrc] [--nrc-yes]
$IL export   --log $LOG --audience public [--format csv]
$IL coc      --log $LOG ID --samples 4
$IL verify   --log $LOG
$IL list     --log $LOG
```

Types: `odor smoke flare dust noise spill sheen release fish-kill water fill clearing coastal oil-gas
pipeline radiological other`.

## What each step does

**new.** Geocodes an address (Nominatim) and finds the parish (Census geocoder) unless `--offline`. The ID
is `YYYYMMDD-HHMM-type-N`.

**photos.** Reads capture time and GPS (exiftool, else Spotlight `mdls`) and flags a photo taken more than
half a mile from the logged location. `--copy` keeps a read-only copy of each original inside the log.
`--share-copy --max-mb 3` fits the LDEQ form's five 3 MB attachments.

**enrich.** The window is the observation from an hour before to an hour after.
- *Wind:* the nearest of the three closest Louisiana ASOS stations with data, from the Iowa Environmental
  Mesonet. The reading nearest the start time is reported; a calm is reported as calm. With a source
  location it computes the bearing from source to location and whether the window's mean wind carried
  air that way (within 45°). The reading is a single airport station, often several miles away. Say so.
- *FIRMS:* VIIRS hot pixels within 0.05° of the source (or location), ±12 hours. NRT for recent events,
  standard processing for older ones. No detection is not proof of no flare.
- *AirNow:* reference monitors within 0.25° from the monitoring-site service (`/aq/data/`). The lat/long
  services were retired on 2026-10-01. These are preliminary real-time values.
- *PurpleAir:* the two nearest outdoor sensors at 10-minute averages, EPA-corrected (Barkjohn), with the
  CAMRA block. PM only: they do not detect H₂S, SO₂, ammonia or VOCs.
A missing key (`FIRMS_MAP_KEY`, `AIRNOW_API_KEY`, `PURPLEAIR_API_KEY`) skips that source and says so.

**route / draft.** Routing comes from `routing.json`. `--coastal no` drops OCM; unknown adds a note to
confirm the coastal zone. The draft has the filing method, phones and URLs, the complaint text (first
person only when the observer is named and the scope allows the agency to see the name; **before a
draft names the observer, say that LDEQ can post a named complaint in EDMS with the filer's name, phone,
mailing address and email unredacted (seen 2026-11-03), and that an anonymous SPOC call avoids it**), a Method 41
sample request for odor, a follow-up request for the LDEQ form and OCM, and a form-field table for
`ldeq-form`, `ocm` (latitude and longitude in DMS), `epa` and `usace`. When the station wind was not blowing
from the source toward the location, a note above the text says so. The user decides whether to keep that sentence.

**followup.** With an incident number (from `filed --ref` or `--incident`) it searches EDMS **statewide**
across the functions *Incidents - Non-Emergency*, *Incidents - Emergency* and *Single Point of Contact
(SPOC)* from the incident date to 60 days on (or today), and matches the number in any spelling
(`T-227093`, `T 227093`, `T227093`, "Spill or Complaint #", "INC#"). A match on the bare six digits is
labelled `bare`; check it by eye. It also sweeps the facility's AIs, lists the incident numbers each
document names, and reports what is new since the last run. `--nrc` lists National Response Center
reports in the parish within two days through `csb-nrc-hazmat`. That needs the year's workbook, so a
first run says `needs_download`; ask the user, then pass `--nrc-yes` (10–18 MB).

**export.** `campaign`, `agency` or `public`. Each entry appears only if its scope allows the audience;
names only where the scope allows them. Public exports drop the address and round coordinates (two
decimals at a home, three elsewhere).

**coc.** A chain-of-custody sheet for samples: incident header, sample rows (`ID-S01`…), four transfer
rows, and the photo hashes. Pick an accredited laboratory with `bayou:ldeq-lelap-labs` first. The
laboratory's own custody form takes over at hand-off.

## Reading the result

- What LDEQ does with a complaint becomes visible in EDMS only once its report is final. A complaint
  found by number before then is the intake record, not the finding.
- The LDEQ online form returned an `OC####` confirmation, not the T-number, in the one filing checked
  (V41). Every finished complaint file seen so far was filed under the source facility's AIs (V42).
  Statewide search by number works either way.
- In St. Charles Parish, `scp-civics:scp-facilities` adds the parish's 24/7 Emergency Operations Center
  line (it takes odor reports when LDEQ's phone line is closed) and the parish roster of registered sites.
- The Corps' New Orleans District covers southern Louisiana; northern parishes are in the Vicksburg
  District (V43).
- Documenting from public places is safest. Don't trespass or fly a drone over a plant (see the Open
  list in `references/complaint-routing.md`).

## Related skills

`wind-history` (longer wind records, other stations), `public-air-monitors` (sensor time series),
`firms-active-fire` (wider fire searches), `ldeq-edms-search` and `ldeq-edms-download` (reading the
documents `followup` finds), `csb-nrc-hazmat` (NRC history), `ldeq-lelap-labs` (laboratories),
`la-public-records-request` (records a body doesn't publish), `campaign-watch` (standing watches).

## Backtest (2026-11-19)

A synthetic entry for a flare seen near Shell Norco at 9:45 PM on December 21, 2025:
- **Wind:** MSY (9.8 mi) recorded wind from 150° at 5 kt at 9:53 PM CST, alongside the self-reported "SE @ 3 MPH".
- **AirNow:** returned the Kenner monitor (8.9 mi).
- **FIRMS:** standard processing had no detection.
- **followup:** `followup --incident T-227093` searched 1,486 statewide documents and found the four
  T-227093 records. They were the preliminary release report and letter (December 21), the written
  notification (December 22) and the final follow-up report (February 10, 2026). All four were under
  AI 26336, in both the `T-227093` and `T 227093` spellings.
