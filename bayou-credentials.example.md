# Bayou Skills — Service Credentials (TEMPLATE)

Copy this file to `~/.claude/bayou-credentials.md` and fill in real values, or keep them
in the OS keyring instead (see "Keyring" below).

Skills and scripts look every name up through `scripts/bayou_creds.py` (bayou-lab and scp-civics
carry identical copies). The first hit wins: an environment variable of the same name, then the OS
keyring (service `bayou`), then a `NAME: value` line in the real file. A skill fetches a key inside
the command that uses it, as `$(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bayou_creds.py" get NAME)`,
so the value never enters the conversation; skills never `Read` the real file.

**The real file lives outside this repo, at `~/.claude/bayou-credentials.md`** (or wherever
`BAYOU_CREDENTIALS` points). Do not move it into the repo — keeping it outside the working tree
means a stray `git add -A` cannot commit it. This template is the only credential file that
belongs under version control.

### Keyring (optional)

The keyring keeps values encrypted and out of any file Claude could read whole. It needs the
`keyring` command: `uv tool install keyring` or `pipx install keyring`.

- macOS: the login Keychain, no setup. The first read from a new `keyring` install may ask to
  allow access; choose Always Allow.
- Windows: Credential Manager, no setup.
- Linux with a desktop: GNOME Keyring or KWallet, through Secret Service. Headless Linux, WSL and
  containers usually have no keyring; keep using the file there, or set `BAYOU_KEYRING=0`.

```bash
H="${CLAUDE_PLUGIN_ROOT:-$HOME/.claude/plugins/bayou}/scripts/bayou_creds.py"
python3 "$H" list                 # each name and where it is stored; never prints a value
python3 "$H" migrate --dry-run    # what would be copied into the keyring
python3 "$H" migrate              # copy, then read each one back
python3 "$H" migrate --strip      # also replace the copied values here with "(in keyring)"
printf '%s\n' '<key>' | python3 "$H" set CAMPD_API_KEY   # store one value
```

Every `NAME: value` line moves, including hosts, paths, URLs and account emails; scripts look those
up the same way as keys. Account notes without a `NAME:` (a portal login you use by hand) stay in
the file. A campaign site's `deploy.sh` is a copy of bayou's template: if yours reads
`bayou-credentials.md` directly, copy the current template over it before using `--strip`.

Every entry below is optional. Skills that need a key say so and fail with a clear message
if the entry is missing; the rest work with no credentials at all.

---

## NRC ADAMS Public Search API

Used by `bayou:nrc-adams-search`. Free account.

1. Go to the NRC API portal and sign in
2. Products → "ADAMS Public Search API (ADAMS APS API)" → view subscription key

Registration email: <email>
Password: <password>

NRC_ADAMS_KEY: <subscription-key>

---

## SONRIS (sonlite.dnr.state.la.us) — registered account login

Used by `bayou:sonris-session`'s `sonris_login.js` to log into a registered SONRIS
account — separate from the anonymous CAPTCHA-passed session every other `sonris-*`
skill shares (that one never authenticates as anyone). Some SONRIS pages redirect an
anonymous-but-CAPTCHA-passed session to this login form, e.g. a CUP application's
"View Comments" / interagency-review-log view at `f?p=129:560`. Register at
https://sonlite.dnr.state.la.us (free).

SONRIS_USERNAME: <username>
SONRIS_PASSWORD: <password>

---

## PACER (Public Access to Court Electronic Records)

Used by `bayou:pacer-case-search` **only as a paid fallback** — free CourtListener/RECAP
search runs first. Billable at $0.10/page (waived under $30/quarter). The skill confirms
cost with the user before any billable call.

Auth endpoint: https://pacer.login.uscourts.gov/services/cso-auth
PCL API base: https://pcl.uscourts.gov

PACER_USERNAME: <username>
PACER_PASSWORD: <password>

---

## OSHA / DOL Data Portal API Key

Used by `bayou:osha-inspections`. Free. Register at https://dataportal.dol.gov/

Base URL pattern: https://apiprod.dol.gov/v4/get/{agency}/{endpoint}/json?X-API-KEY=KEY&PARAMS

DOL_API_KEY: <key>

---

## EPA CAMPD (api.data.gov)

Used by `bayou:epa-campd-search`. Register at https://api.data.gov/signup/ (free, instant).
`DEMO_KEY` works for up to 30 req/hour without registration.

CAMPD_API_KEY: <key>

---

## EPA ATTAINS (api.data.gov)

Used by `bayou:cwa-watershed-context` for 303(d) assessments, TMDLs and wasteload allocations.
Register at https://api.data.gov/signup/ (free, instant). `DEMO_KEY` throttles after a few
calls. Any api.data.gov key works, so the `CAMPD_API_KEY` value can be reused here.

ATTAINS_API_KEY: <key>

---

## Regulations.gov (api.data.gov)

Used by `bayou:federal-register-search` to pull regulations.gov dockets, documents, attachments
and public comments (including MARAD deepwater port and USCG waterway suitability dockets).
Register at https://api.data.gov/signup/ (free, instant). A registered key allows 1,000
requests/hour; `DEMO_KEY` allows 10. Any api.data.gov key works, and the skill falls back to
`CAMPD_API_KEY` or `ATTAINS_API_KEY` when this entry is missing.

REGULATIONS_GOV_API_KEY: <key>

---

## EPA RCRAInfo HWIP (rcrapublic.epa.gov/rcra-hwip)

Used by `bayou:epa-rcra-waste` (`emanifest.py site`) for a site's yearly e-Manifest totals as
JSON. Register at https://rcrapublic.epa.gov/rcra-hwip/data-access/public-apis. It is sent as the
`x-api-key` header. Optional: the shipment-level e-Manifest bulk export needs no key.

HWIP_API_KEY: <key>

---

## EPA CompTox (comptox.epa.gov/ctx-api)

Used by `bayou:chemical-hazard-profile` for EPA cancer calls and IRIS reference values. Optional:
the skill's PubChem lookups (GHS hazard statements, IARC group) need no key. Free, but issued by
hand: email ccte_api@epa.gov and ask for a CTX API key. Sent as the `x-api-key` header.

CTX_API_KEY: <key>

---

## OpenSky Network API

Used by `bayou:adsb-flight-search` and `bayou:exec-travel-monitor`. Free account.
OAuth2 client-credentials grant (HTTP Basic auth is deprecated).

Token endpoint:
https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token

Rate limit: 4,000 credits/day (daily allowance, not remaining balance). Live remaining
count comes back in the rate-limit response header.

OPENSKY_CLIENT_ID: <client-id>
OPENSKY_CLIENT_SECRET: <client-secret>

---

## ADSB Exchange (RapidAPI) — paid fallback

Used by `bayou:adsb-flight-search` when OpenSky has gaps or the aircraft is owner-blocked.
Billable per call — confirm with the user before use, same as PACER.
Subscribe at https://rapidapi.com/ (ADSB Exchange, paid tiers), then copy the
`X-RapidAPI-Key` value.

RAPIDAPI_KEY: <key>

---

## Copernicus Data Space (dataspace.copernicus.eu)

Used by `bayou:satellite-imagery` for true 10 m date-specific Sentinel-2/Sentinel-1 crops
via the Sentinel Hub Process API. Free account, OAuth2 client-credentials grant.

Token endpoint:
https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token
Process API: https://sh.dataspace.copernicus.eu/api/v1/process

CDSE_CLIENT_ID: <client-id>
CDSE_CLIENT_SECRET: <client-secret>

The OData download service (`download.dataspace.copernicus.eu`) does not accept the OAuth
client's token ("Token audience not allowed"). Downloads of products such as S5P `AUX_CTMANA`,
used by `bayou-lab:satellite-nox`, need the account login instead:

CDSE_USERNAME: <login email>
CDSE_PASSWORD: <login password>

---

## ECMWF Climate Data Store (cds.climate.copernicus.eu)

Used by `bayou-lab:satellite-nox` for ERA5 winds. Free account.

1. Register at https://cds.climate.copernicus.eu
2. Accept the licence on the Download tab of `reanalysis-era5-single-levels` and
   `reanalysis-era5-pressure-levels`
3. Copy the personal access token from your profile page. The API uses the token, not the
   password.

Account email: <email>
Password: <password>

ECMWF_CDS_URL: https://cds.climate.copernicus.eu/api
ECMWF_CDS_API_KEY: <personal-access-token>

---

## NASA Earthdata Login (urs.earthdata.nasa.gov)

Free account. Needed to download TEMPO NO₂ from NASA; planned for `bayou-lab`, no skill uses it
yet. Not the same as the FIRMS map key.

Register at https://urs.earthdata.nasa.gov (user type: Public User).

EARTHDATA_USERNAME: <username>
EARTHDATA_PASSWORD: <password>

---

## NASA FIRMS (firms.modaps.eosdis.nasa.gov)

Used by `bayou:firms-active-fire` for satellite active-fire / thermal-anomaly detections
(VIIRS 375 m / MODIS 1 km) with fire radiative power. Free instant map key.

Request at https://firms.modaps.eosdis.nasa.gov/api/map_key/ (enter email; key issued on
the page and by email). Limit 5,000 transactions / 10 min.
Check status: https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY=<key>

FIRMS_MAP_KEY: <key>

---

## PurpleAir (api.purpleair.com)

Used by `bayou:public-air-monitors` for community PM1/2.5/10 sensor readings. Free
self-serve key. **Forensic/investigative use only** — see
`skills/public-air-monitors/references/louisiana-camra-guidelines.md` before citing this
data as evidence of anything (Louisiana CAMRA restricts non-FRM/FEM monitor data).

Issued at https://develop.purpleair.com/

PURPLEAIR_API_KEY: <key>

---

## OpenAQ (api.openaq.org, v3)

Used by `bayou:public-air-monitors` as a secondary/cross-check network aggregating
low-cost + reference monitor PM/gas data. Free self-serve key.
v1/v2 retired 2025-01-31 — v3 only.

Register at https://explore.openaq.org/register

OPENAQ_API_KEY: <key>

---

## AirNow (airnowapi.org)

Used by `bayou:public-air-monitors` for EPA regulatory-grade FRM/FEM reference-monitor
data — the Louisiana-CAMRA-permitted data class. Free self-serve key.

Register at https://docs.airnowapi.org/account/request/

AIRNOW_API_KEY: <key>

---

## EPA AQS Data Mart (aqs.epa.gov)

Used by `bayou:public-air-monitors` (`aqs.py datamart`) for sample-level reference-monitor records newer
than the yearly AirData files. Free. The skill can request the key for you: EPA emails a confirmation
link to the address, then the key. Without it the skill uses the AirData files.

AQS_EMAIL: <email>
AQS_KEY: <key>

---

## Campaign site (SSH)

Used by `bayou:campaign-site` to find the local site source and deploy its `dist/` folder
with rsync. `CAMPAIGN_SITE_SSH_HOST` is an `~/.ssh/config` `Host` alias that carries the
hostname, port (shared hosts often use a non-standard one) and key, so no key material
lives here. See `skills/campaign-site/references/hosting.md`.

CAMPAIGN_SITE_ROOT: /absolute/path/to/site
CAMPAIGN_SITE_SSH_HOST: <ssh-config-host-alias>
CAMPAIGN_SITE_REMOTE_ROOT: public_html

---

## OCR Server (SSH)

Used by `bayou:document-ocr` as the default backend (`OCR_BACKEND=remote`, or `auto` falling
through to it) — Surya geometry runs locally, but the olmOCR 2 / Chandra 2 readers run on a
separate GPU box over SSH so the pipeline never needs local model weights for that tier. Provision
the box per `skills/document-ocr/references/remote-setup.md`; `lib/probe.sh` checks it's ready
before each run.

`OCR_SSH_HOST` is an `~/.ssh/config` `Host` alias, not a raw hostname/user/key path — that lets
`~/.ssh/config` carry the identity file and any jump host, and keeps key material out of this
markdown file.

OCR_SSH_HOST: <ssh-config-host-alias>
OCR_REMOTE_ROOT: /home/<user>/ocr

---

## Azure Document Intelligence

Used by `bayou:document-ocr`, as the opt-in `--azure` escalation and by `OCR_BACKEND=azure` — `prebuilt-layout` is the only real
per-word-confidence and checkbox-state source in the whole OCR stack. Billable (~$10/1000 pages);
the skill confirms page count and estimated cost with the user before submitting anything.

Create the resource (`az cognitiveservices account create ... --kind FormRecognizer --sku S0`),
then list its keys — see `skills/document-ocr/SKILL.md`'s `--azure` section for the exact `az`
commands.

AZURE_DOCINTEL_ENDPOINT: https://<name>.cognitiveservices.azure.com/
AZURE_DOCINTEL_KEY: <key>

---

## Kit.com (api.kit.com/v4)

Used by `bayou:kit-dissemination` to draft (and, only on separate explicit
confirmation, send) email broadcasts to an existing subscriber list. Free plan works
for direct API calls. Get a key from the Kit dashboard: Settings → Developer →
API Keys.

KIT_API_KEY: <key>

---

## Imgflip (api.imgflip.com) and memegen.link

Used by `bayou:ej-meme`'s `render.py`. memegen.link is the default backend and needs no
account. Imgflip is needed only for templates memegen doesn't have (Boardroom Meeting,
Buff Doge vs. Cheems, and others marked "imgflip only" in
`skills/ej-meme/references/templates.md`). Free account at https://imgflip.com/signup. The
caption API takes the account username and password directly, so use a password unique
to imgflip.

IMGFLIP_USERNAME: <username>
IMGFLIP_PASSWORD: <password>

Optional: a memegen.link API key, sent as the `X-API-KEY` header (see
https://memegen.link/ for what a key unlocks). Rendering works without one.

MEMEGEN_API_KEY: <key>

---

## eClerks LA (www.eclerksla.com)

Used by `bayou:eclerks-land-index` (and `bayou:la-power-map` through it) for parish Clerk of Court land records: conveyances, options,
leases, servitudes and mortgages that name a buyer, tenant or utility. eClerks LA is run by
the Louisiana Clerks' Remote Access Authority, and most parishes are on it. The statewide
index is free but needs an account; viewing and printing document images needs a paid
per-parish subscription. Register at https://www.eclerksla.com (Log in → Register as a new
user).

The user signs in themselves in the browser. Claude reads pages from that signed-in session
and never types this password into the site.

ECLERKS_USERNAME: <email>
ECLERKS_PASSWORD: <password>

---

## CourtListener (courtlistener.com)

Used by `bayou:la-court-opinions`. Free account. Search and citation lookups return a 401 without a
token (found 2026-11-03). The API token is on the account's profile page,
https://www.courtlistener.com/profile/api/ . The skill reads `COURTLISTENER_TOKEN` (an older
`CourtListener token:` line still works). It does not use the login. The default limit is 5 requests
a minute, 50 an hour and 125 a day.

Registration email: <email>
Password: <password>

COURTLISTENER_TOKEN: <token>

---

## Native Land Digital (native-land.ca)

Used by `bayou:tribal-context` for the territories and languages Native Land maps at a point. Free account;
sign up at https://native-land.ca/auth/signup, open the API tab, and accept the Data Sovereignty Treaty to
see the key. Keys have been required since late 2024. The treaty allows non-commercial educational and research
use, and bars storing or redistributing the data, so the skill prints names and links only and caches nothing.
The skill reads the line below, or the `NATIVE_LAND_API_KEY` environment variable. Without a key, the check is
reported as not run.

Registration email: <email>

NATIVE_LAND_API_KEY: <key>

---

## Census Data API (api.census.gov), optional

Used by `bayou:tribal-context` for ACS counts and `bayou:ejscreen-report` (`eji.py --intervals`) for ACS
margins of error. Free key at https://api.census.gov/data/key_signup.html. api.census.gov has refused keyless
requests since at least 2026-11-19, so without a key the skills fall back to data.census.gov's table endpoint.
That endpoint is undocumented and may change. The skills read the line below, or the `CENSUS_API_KEY` environment variable.

CENSUS_API_KEY: <key>

---

## YouTube Data API (console.cloud.google.com), optional

Used by `bayou:meeting-clips` to upload a rendered clip to the user's own channel as **private or
unlisted**. Without it the skill drafts the title and description and the user uploads in YouTube
Studio. Free; uploads cost no money, only a daily quota (see `skills/meeting-clips/references/youtube.md`).

The OAuth client file and the saved sign-in token are secrets, so they stay in their own folder
outside the repo and this entry holds only their paths. Never paste their contents here.

One-time setup (the full steps are in `skills/meeting-clips/references/youtube.md`):
1. Google Cloud project with **YouTube Data API v3** enabled
2. OAuth consent screen: External, with the channel owner's Google account as a test user. Leave it
   in Testing only if a weekly re-sign-in is fine (Testing-mode refresh tokens expire after 7 days).
   To stop that, set Branding's home page, a public privacy-policy URL on a domain you control
   (the page can be unlinked) and that authorized domain, then Audience → Publish app. Unverified is
   fine for one account: the consent screen shows an "unverified app" warning, and the cap is
   100 users. Sign in once more after publishing, because a token issued in Testing keeps its
   7-day expiry.
3. OAuth client ID of type **Web application**, redirect URI `http://localhost:8080/oauth2callback`
4. Download its JSON to the `YOUTUBE_CLIENT_SECRETS` path below

Google account (channel owner): <email>
Channel: <@handle or channel URL>
Cloud project ID: <project-id>

YOUTUBE_CLIENT_SECRETS: ~/.claude/bayou-youtube/client_secrets.json
YOUTUBE_TOKEN_CACHE: ~/.claude/bayou-youtube/request.token

---

## Notes

- Keep the real file private and outside version control.
- Rotate any key that has been pasted into a shared transcript, issue, or chat log.
- PACER, ADSB Exchange, and Azure Document Intelligence are the only billable services here; all
  three require explicit user confirmation before a call is made.
- Kit broadcasts are not billable but are the one credential here that can send
  externally-visible communication — `bayou:kit-dissemination` gates sending behind a
  separate explicit confirmation, same discipline as the billable ones.
