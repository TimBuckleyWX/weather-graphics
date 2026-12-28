# Lake levels and water supply

GitHub redraws all six images (lake levels, water supply, Lake Townsend; full and standing room) once a day, any time after 7 AM Eastern, with tries every half hour until late morning in case GitHub skips one or the city posts late, from the City of Greensboro's water table and posts them on the `water` branch.

- **Old data:** if the city's newest reading is more than two days old, the workflow fails once as a warning. The images stay up.
- **Graph start:** `settings.json` holds the graph's first day. Set `graph_start` to `""` for a moving 60-day window. `lakes_compare` is the earlier day shown on the lake levels map. `townsend_start` does the same for the Lake Townsend graph.
- The city's restriction stage is not in this table, so it is not on the graphics.
- Map data: © OpenStreetMap contributors.
