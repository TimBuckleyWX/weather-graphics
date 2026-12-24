# Power outage maps

GitHub redraws both maps on a 10-minute schedule (GitHub skips some runs) from ReadyNC and posts them on the `outages` branch.

## Using hand-entered numbers (for example, PowerOutage.us)

Look the numbers up only when asked, never on a schedule. Then replace `outages/manual.json` on `main`:

    {"counts": {"Alamance": 0, "Caswell": 0, "Chatham": 0, "Davidson": 0, "Davie": 0, "Forsyth": 0,
                "Guilford": 0, "Montgomery": 0, "Randolph": 0, "Rockingham": 0, "Stokes": 0,
                "Surry": 0, "Wilkes": 0, "Yadkin": 0},
     "as_of": "2026-12-24T18:05:00-05:00", "use_until": "2026-12-24T20:05:00-05:00",
     "source": "PowerOutage.us"}

- All 14 counties are required. Add "Alleghany" only with a real number; otherwise it stays ghosted.
- `use_until` is when ReadyNC takes over again (normally 2 hours after `as_of`).
- Optional `"alert": true` or `false` forces the red alert look on or off.
- Pushing the file redraws the maps right away. To go back to ReadyNC early, set the file to `{}`.
