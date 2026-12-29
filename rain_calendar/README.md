# Monthly rain calendar

GitHub redraws the current month's calendar each afternoon and posts `rain_calendar.jpg` on the `rain-calendar` branch.

- **When:** tries start at 4 PM Eastern, every 10 minutes, and stop once the NWS afternoon climate report is in (usually 4:35 to 5 PM).
  GitHub skips or delays some runs, so a run that starts early waits for the report. If the report is late, the PTI gauge fills in from 5:15 PM on.
- **Data:** official Greensboro (PTI) rainfall. Past days are corrected each time it draws. A new month starts on the 1st.
- **Trace days** show TR, stay white and count as dry.
- **Update on demand:** Actions > Rain calendar > Run workflow.
