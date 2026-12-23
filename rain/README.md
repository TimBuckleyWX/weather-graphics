# Rainfall totals

Both graphics are redrawn on demand, not on a schedule, and posted on the `rain` branch.
Use Actions > Rain totals > Run workflow for airports and automated gauges alone, or push new numbers in `manual.json`.

- **Totals** run from midnight, from airport stations and automated gauges (via the Iowa Environmental Mesonet).
- **Storm totals:** `settings.json` holds a first and last day (`{"storm_start": "2026-12-23", "storm_end": "2026-12-24"}`).
  Between those days the graphic adds up the whole storm. Afterward it goes back to one day at a time. Use `{}` for none.
- **Extra towns checked by hand:** put them in `manual.json` for up to 45 minutes, then they drop off:
  `{"towns": {"High Point": 1.53}, "use_until": "2026-12-23T18:45:00-05:00"}`.
  Look up Weather Underground stations only when asked, never on a schedule.
- Pushing any of these files redraws the graphics right away.
