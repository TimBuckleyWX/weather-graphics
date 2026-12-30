# Website
- Model Center: https://timbuckleywx.github.io/weather-graphics/model-center/
- River flood tracker: https://timbuckleywx.github.io/weather-graphics/river-tracker/ (reads NOAA live in the browser)

`model-center/build_data.py` pulls the model data straight from the agencies. `build.py` puts the site together and
`.github/workflows/site.yml` runs it about 4 AM, 11 AM and 5 PM Eastern. For a refresh on demand: Actions, "Model Center
and river tracker", Run workflow. A push to this folder republishes the pages with the data already up.

- Fonts and logos come from the `WI_SITE` secret. Never commit them; this repo is public.
- Google WeatherNext stays off this page: its terms allow internal use only and the page is public.
- Don't use Open-Meteo. Data comes from the agencies.
