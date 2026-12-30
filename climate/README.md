# Greensboro climate data

Daily weather history for Greensboro, NC, from ACIS (the data behind xMACIS). `status.json` says which day the data runs through.

| File | What's in it |
|---|---|
| `daily_all.csv` | Every day since Jan 1, 1903: high, low, precipitation, snow, snow depth |
| `daily_current_year.csv` | The same, this year only (small, quick to open) |
| `daily_records.csv` | Record high, record low, coolest high, warmest low, wettest and snowiest for each calendar day, with years (newest first) |
| `normals_daily.csv`, `normals_monthly.csv` | 1991-2020 normals |
| `monthly.csv`, `yearly.csv` | Averages, extremes, totals, and counts of 90s, 100s, freezing lows, wet days, snow days |
| `snow_seasons.csv` | Snow by season (July-June), with the biggest day |

## Before using it on air
- **Two sites.** This is the "Greensboro Area" threaded record (`GSOthr`). From Nov 1, 1928 on it is the PTI airport. Earlier years are
  from before the airport record. For "PTI airport" rankings, use only complete years from 1929 on, and say "since 1929".
  It changes answers: 1921 ranks among the warmest years in the full record but is not in the airport record.
- **`T` is a trace, `M` is missing.** In the summaries a trace counts as 0. A blank means nothing was reported.
- **Check the `missing_` columns before ranking.** Snow was mostly not reported before the 1920s, so early snow totals are too low.
- **The current month, year and snow season are partial.** Don't rank them as if they were finished.
- The latest few days are preliminary. Confirm a new record with the NWS.
- Units are Fahrenheit and inches. Feb 29 has no precipitation or snow normal.

## Updating
GitHub rebuilds every file each morning (`.github/workflows/climate.yml`): tries from about 5 AM Eastern until yesterday is in, and
late corrections to past days are picked up too. On demand: Actions > Climate data > Run workflow.

`python climate/fetch.py` rebuilds every file through yesterday. It needs no packages or keys, only access to data.rcc-acis.org.

Direct links: `https://raw.githubusercontent.com/TimBuckleyWX/weather-graphics/main/climate/<file>`
