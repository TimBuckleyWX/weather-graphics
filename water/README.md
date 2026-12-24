# Lake levels and water supply

GitHub redraws all four images once a day at 8:15 AM Eastern, with backup tries every half hour until about 10 AM in case it skips one, from the City of Greensboro's water table and posts them on the `water` branch.

- **Old data:** if the city's newest reading is more than two days old, the workflow fails once as a warning. The images stay up.
- **Graph start:** `settings.json` holds the graph's first day. Set `graph_start` to `""` for a moving 60-day window.
- The city's restriction stage is not in this table, so it is not on the graphics.
- Map data: © OpenStreetMap contributors.
