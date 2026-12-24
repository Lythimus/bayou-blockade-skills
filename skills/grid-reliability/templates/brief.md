# Grid reliability: <neighborhood> and <project>

Parish: <name> (FIPS <22xxx>) · Utility: <name> · Updated: <YYYY-MM-DD>

Every line is labeled **measured**, **inferred**, **reported** or **unknown**. Nothing here predicts
outages on a given street.

## How often the power goes out here (measured)

- Utility, EIA-861 <year>: SAIDI <n> minutes with major events (state median <n>), <n> without
  (state median <n>). SAIFI <n> (state median <n>).
- Parish, EAGLE-I <years>: <n> hours without power per customer in <worst year>. Worst events:

| Start | Hours | Peak share out | Customer-hours |
|---|---|---|---|
| | | | |

Coverage caveat: EAGLE-I is scraped from outage maps; a missing interval can mean no outage or no data.

## What the project would share with the neighborhood (inferred)

- Nearest substation to the neighborhood: <name, km>. To the site: <name, km>. Shared: <yes/no>.
- Transmission lines within <k> km of both: <list or none>.

## What the filings say (reported)

| Question | Answer | Source (docket, date, page) |
|---|---|---|
| MISO queue position and upgrades | | |
| Who pays for new lines and substations | | |
| Firm or interruptible service; emergency priority | | |
| Utility's load forecast and reserve position | | |
| Backup generators: number, hours, permit | | |
| Past load shedding in this parish | | |

## What isn't public (unknown)

| Question | Request that would answer it | OPEN.md id |
|---|---|---|
| Which circuit serves the neighborhood, and its reliability | LPSC records request (templates/lpsc-reliability-request.md) | |
| Feeder and substation loading with and without the project | Discovery in the LPSC docket (counsel) | |
| ZIP-level outage history | Saved outage-map snapshots (not yet built) | |
