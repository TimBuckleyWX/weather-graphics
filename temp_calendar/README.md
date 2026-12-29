# Monthly temperature calendar

GitHub redraws the current month's calendar of highs each afternoon and posts `temp_calendar.jpg` on the `temp-calendar` branch.

- **When:** same as the rain calendar (it shares `rain_calendar/due.py`): tries from 4 PM Eastern until the NWS afternoon report is in.
- **Data:** official Greensboro (PTI) highs only. Today stays blank until the NWS report is out. Past days are corrected each time.
- **Colors:** above that day's normal high is coral, below is light blue, the same is white.
- **Photos:** `photo_winter.jpg` (Dec-Feb), `photo_spring.jpg` (Mar-May), `photo_summer.jpg` (Jun-Aug), `photo_fall.jpg` (Sep-Nov),
  705 x 1080. Without one, the left side is plain blue.
- **Update on demand:** Actions > Temperature calendar > Run workflow.
