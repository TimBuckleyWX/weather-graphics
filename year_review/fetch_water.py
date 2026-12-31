import json, sys, urllib.request
from pathlib import Path
URL = ('https://gis.greensboro-nc.gov/arcgis/rest/services/WaterResources/DroughtWaterStatus_MS/FeatureServer/0/query'
       '?where=1%3D1&outFields=*&orderByFields=Date+ASC&returnGeometry=false&f=json')
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
req = urllib.request.Request(URL, headers={'User-Agent': 'WFMY-water-history'})
with urllib.request.urlopen(req, timeout=120) as r:
    data = json.load(r)
rows = [x['attributes'] for x in data.get('features', [])]
(out / 'water_history.json').write_text(json.dumps(rows))
print(len(rows), 'rows;', rows[0] if rows else None, rows[-1] if rows else None)
