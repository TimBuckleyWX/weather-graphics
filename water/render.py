"""Draws the Greensboro lake levels map and water supply graph (full and standing room).

Usage: python render.py OUTPUT_FOLDER
Data: City of Greensboro drought and water status table, one row a day. Days without a full reading are skipped.
If the data looks wrong, nothing is drawn, so the last images stay up.
Needs the WI_FONTS environment variable (a GitHub secret, never in this repo).
"""
import base64, io, json, math, os, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
URL = ('https://gis.greensboro-nc.gov/arcgis/rest/services/WaterResources/DroughtWaterStatus_MS/FeatureServer/0/query'
       '?where=TotalPercent+IS+NOT+NULL&outFields=Date,BrandtPercent,HigginsPercent,TownsendPercent,TotalPercent,TownsendInchesDown'
       '&orderByFields=Date+ASC&returnGeometry=false&f=json')
KEYS = ('HigginsPercent', 'BrandtPercent', 'TownsendPercent', 'TotalPercent')
NAVY, WHITE = '#022E67', '#FFFFFF'
MONTHS = ['JAN.', 'FEB.', 'MARCH', 'APRIL', 'MAY', 'JUNE', 'JULY', 'AUG.', 'SEPT.', 'OCT.', 'NOV.', 'DEC.']
PCT_W = json.loads((HERE / 'layout.json').read_text())['pct_width']   # width of the percent sign, per point of type size


def fetch():
    for i in range(4):
        try:
            req = urllib.request.Request(URL, headers={'User-Agent': 'WFMY-water-supply'})
            with urllib.request.urlopen(req, timeout=60) as r:
                rows = [x['attributes'] for x in json.load(r)['features']]
            break
        except Exception:
            if i == 3:
                raise
            time.sleep(10 * (i + 1))
    rows = [r for r in rows if all(r[k] is not None for k in KEYS)]
    for r in rows:   # the city stamps each day at midnight Eastern
        r['day'] = datetime.fromtimestamp(r['Date'] / 1000, timezone.utc).astimezone(ZoneInfo('America/New_York')).date()
    if len(rows) < 2 or any(not 0 <= rows[-1][k] <= 105 for k in KEYS) or abs(rows[-1][KEYS[3]] - rows[-2][KEYS[3]]) > 25:
        raise RuntimeError('the newest reading looks wrong; keeping the last images')
    return rows


def num(v):
    return min(100, int(v + .5))


class Art:
    def __init__(self):
        self.g = []

    def text(self, x, y, t, s, fill=NAVY, a='start', w=800, pct=False):
        self.g.append(f'<text x="{x:.1f}" y="{y + s * .352:.1f}" font-size="{s}" font-weight="{w}" fill="{fill}" text-anchor="{a}"'
                      + (' data-pct="1"' if pct else '') + f'>{t}</text>')


def lakes(sr, rows):
    art, now = Art(), rows[-1]
    day = json.loads((HERE / 'settings.json').read_text())['lakes_compare']
    then = next(r for r in rows if str(r['day']) == day)   # the earlier day shown under each lake
    for x, k in zip((728, 1104, 1480) if sr else (88, 860, 1497), KEYS):
        full = k == 'TownsendPercent' and now['TownsendInchesDown'] is not None and now['TownsendInchesDown'] >= -.5   # the city's inches say full, so the percent should too
        art.text(x + 28, 377, 100 if full else num(now[k]), 86, WHITE, pct=True)
        art.text(x + 28, 508, f"{MONTHS[then['day'].month - 1]} {then['day'].day}", 34, NAVY)
        art.text(x + (324 if sr else 307), 508, num(then[k]), 52, NAVY, 'end', pct=True)
    return art.g


def supply(sr, rows):
    art, now = Art(), rows[-1]
    start = date.fromisoformat(json.loads((HERE / 'settings.json').read_text()).get('graph_start') or str(now['day'] - timedelta(days=60)))
    rows = [r for r in rows if r['day'] >= start]
    span = (now['day'] - start).days
    if len(rows) < 10 or min(r['TotalPercent'] for r in rows) < 40:
        raise RuntimeError('the graph needs at least 10 days and storage of 40 percent or more')
    low = min(rows, key=lambda r: r['TotalPercent'])
    n = max(1, int(span / 30.4 + .5))
    art.text(1040, 144.7, f'GREENSBORO – LAST {n} MONTHS' if n > 1 else 'GREENSBORO – LAST MONTH', 49.5, NAVY, 'middle', 600)
    X, Y, W, H = (728, 392, 1104, 478) if sr else (88, 200, 1204, 670)
    L, R = X + (122 if sr else 140), X + W - (70 if sr else 84)
    T, B = Y + (78 if sr else 96), Y + H - (64 if sr else 78)
    xx = lambda d: L + (d - start).days / span * (R - L)
    yy = lambda v: B - (v - 40) / 60 * (B - T)
    line = ' '.join(f"{xx(r['day']):.1f},{yy(r['TotalPercent']):.1f}" for r in rows)
    art.g.append(f'<polygon points="{xx(rows[0]["day"])},{B} {line} {R},{B}" fill="#CFE3F7"/>'
                 f'<polyline points="{line}" fill="none" stroke="#1C6FCB" stroke-width="10" stroke-linejoin="round"/>')
    for i in range(5):
        d = start + timedelta(days=round(span * i / 4))
        art.text(xx(d), B + (38 if sr else 46), 'NOW' if i == 4 else d.strftime('%b ').upper() + str(d.day), 30 if sr else 36, NAVY, 'middle')
    s, marks = 50 if sr else 64, [(now, NAVY, -30, -44 if sr else -54)]
    if (now['day'] - low['day']).days > 8:
        marks.append((low, WHITE, 0, 46 if sr else 56))
    for r, fill, dx, dy in marks:
        x, y = xx(r['day']), yy(r['TotalPercent'])
        art.g.append(f'<circle cx="{x}" cy="{y}" r="14" fill="{fill}" stroke="{NAVY}" stroke-width="5"/>')
        if r is now and r['TotalPercent'] > 90:   # no room above, so the label goes under the line
            under = max(yy(q['TotalPercent']) for q in rows if xx(q['day']) > R - 2.5 * s)
            art.text(R - 14, under + 18 + s * .36, num(r['TotalPercent']), s, NAVY, 'end', pct=True)
        else:
            art.text(x + dx, y + dy, num(r['TotalPercent']), s, NAVY, 'middle', pct=True)
    a, b = num(now['TotalPercent']), num(now['TotalPercent']) - num(low['TotalPercent'])
    since = f"SINCE {MONTHS[low['day'].month - 1]} {low['day'].day}"
    if sr:
        art.text(1243, 289, a, 102, WHITE, 'end', pct=True)
        art.text(1804, 289, b, 102, NAVY, 'end', pct=True)
        art.text(1319, 316, since, 31, NAVY, 'start', 600)
    else:
        art.text(1570, 368, a, 150, WHITE, 'middle', pct=True)
        art.text(1570, 711, b, 150, NAVY, 'middle', pct=True)
        art.text(1570, 821, since, 42, NAVY, 'middle', 600)
    return art.g


def townsend(sr, rows):
    art = Art()
    rows = [r for r in rows if r['TownsendInchesDown'] is not None]
    end = rows[-1]['day']
    start = date.fromisoformat(json.loads((HERE / 'settings.json').read_text()).get('townsend_start') or str(end - timedelta(days=60)))
    rows = [r for r in rows if r['day'] >= start]
    span = (end - start).days
    v = [-r['TownsendInchesDown'] for r in rows]   # inches below full
    if len(rows) < 10 or not all(-12 < q < 100 for q in v) or abs(v[-1] - v[-2]) > 60:
        raise RuntimeError('the Townsend levels look wrong; keeping the last images')
    i = max(range(len(v)), key=lambda k: v[k])
    low, now = int(v[i] + .5), math.floor(v[-1] + .5)   # now is negative when the lake is above full
    over = -now if now < 0 else 0
    art.text(1040, 144.7, 'GREENSBORO WATER SUPPLY', 49.5, NAVY, 'middle', 600)
    X, Y, W, H = (728, 392, 1104, 478) if sr else (88, 200, 1204, 670)
    L, R = X + (122 if sr else 140), X + W - (70 if sr else 84)
    T, B = Y + (78 if sr else 96), Y + H - (64 if sr else 78)
    xx = lambda d: L + (d - start).days / span * (R - L)
    yy = lambda q: T + q / 100 * (B - T)
    line = ' '.join(f"{xx(r['day']):.1f},{yy(q):.1f}" for r, q in zip(rows, v))
    art.g.append(f'<polygon points="{xx(rows[0]["day"])},{B} {line} {R},{B}" fill="#CFE3F7"/>'
                 f'<line x1="{L}" x2="{X + W - 30}" y1="{T}" y2="{T}" stroke="{NAVY}" stroke-width="4"/>'
                 f'<polyline points="{line}" fill="none" stroke="#1C6FCB" stroke-width="10" stroke-linejoin="round"/>')
    for k in range(5):
        d = start + timedelta(days=round(span * k / 4))
        art.text(xx(d), B + (38 if sr else 46), 'NOW' if k == 4 else d.strftime('%b ').upper() + str(d.day), 30 if sr else 36, NAVY, 'middle')
    s, word = 50 if sr else 64, f'{over} OVER' if over else 'FULL' if now == 0 else f'{now} IN.'
    for d, q, fill in ((rows[i]['day'], v[i], WHITE), (end, v[-1], NAVY)):
        art.g.append(f'<circle cx="{xx(d)}" cy="{yy(q)}" r="14" fill="{fill}" stroke="{NAVY}" stroke-width="5"/>')
    if (end - rows[i]['day']).days > 8 and i < 14:   # near the left edge, so the label goes right of the dot
        art.text(xx(rows[i]['day']) + 66, min(yy(v[i]) + 8, B - s * .36 - 8), f'{low} IN.', s, NAVY)
    elif (end - rows[i]['day']).days > 8:
        art.text(xx(rows[i]['day']) + 8, yy(min(v[max(0, i - 14):i + 1])) - s * .36 - 20, f'{low} IN.', s, NAVY, 'end')
    under = max(yy(q) for r, q in zip(rows, v) if xx(r['day']) > R - 2.6 * s)
    art.text(R - 14, under + 18 + s * .36, word, s, NAVY, 'end')
    since, note = f"INCHES SINCE {MONTHS[rows[i]['day'].month - 1]} {rows[i]['day'].day}", 'INCHES ABOVE FULL' if over else 'LATEST UPDATE' if now == 0 else 'INCHES BELOW FULL'
    if sr:
        art.text(1243, 289, over or ('FULL' if now == 0 else now), 84 if now == 0 else 102, WHITE, 'end')
        art.text(758, 316, note, 31 if now == 0 else 29, WHITE, 'start', 600)
        art.text(1804, 289, low - now, 102, NAVY, 'end')
        art.text(1319, 316, since, 29, NAVY, 'start', 600)
    else:
        art.text(1570, 368, over or ('FULL' if now == 0 else now), 150, WHITE, 'middle')
        art.text(1570, 478, note, 42, WHITE, 'middle', 600)
        art.text(1570, 711, low - now, 150, NAVY, 'middle')
        art.text(1570, 821, since, 40, NAVY, 'middle', 600)
    return art.g


def shoot(page, g, plate, fonts, have, out):
    import re
    for w, chars in zip(('600', '800'), have):
        used = ''.join(re.findall(rf'<text[^>]*font-weight="{w}"[^>]*>([^<]*)<', ''.join(g)))
        missing = {c for c in used if c != ' ' and ord(c) not in chars}
        if missing:
            raise RuntimeError(f'the WI_FONTS secret has no {sorted(missing)}')
    b64 = lambda f: base64.b64encode((HERE / f).read_bytes()).decode()
    page.set_content(f'''<style>@font-face{{font-family:P;font-weight:600;src:url(data:font/woff2;base64,{fonts[0]})}}
@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{fonts[1]})}}body{{margin:0}}svg{{display:block;font-family:P}}</style>
<svg width="1920" height="1080"><image href="data:image/png;base64,{b64(plate)}" width="1920" height="1080"/>{''.join(g)}</svg>''')
    # percent signs are small pictures, because the font secret may not have one
    signs = {NAVY: b64('percent_navy.png'), WHITE: b64('percent_white.png')}
    ok = page.evaluate("""async([signs,pw])=>{await Promise.all([document.fonts.load('600 30px P'),document.fonts.load('800 30px P')]);
      for(const t of document.querySelectorAll('[data-pct]')){const s=+t.getAttribute('font-size'),n=t.getComputedTextLength(),w=n+pw*s,a=t.getAttribute('text-anchor');
        const x=+t.getAttribute('x')-(a==='middle'?w/2:a==='end'?w:0);t.setAttribute('text-anchor','start');t.setAttribute('x',x);
        const i=document.createElementNS('http://www.w3.org/2000/svg','image');i.setAttribute('x',x+n);i.setAttribute('y',+t.getAttribute('y')-.8*s);
        i.setAttribute('width',pw*s);i.setAttribute('height',s);i.setAttribute('preserveAspectRatio','none');
        i.setAttribute('href','data:image/png;base64,'+signs[t.getAttribute('fill')]);t.after(i)}
      return [...document.fonts].every(f=>f.status==='loaded')}""", [signs, PCT_W])
    if not ok:
        raise RuntimeError('fonts did not load; check the WI_FONTS secret')
    page.wait_for_timeout(300)
    page.screenshot(path=str(out), type='jpeg', quality=92)


def main():
    from fontTools.ttLib import TTFont
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    status = out / 'status.json'
    old = json.loads(status.read_text()) if status.exists() else {}
    rows = fetch()
    day = rows[-1]['day']
    fonts = os.environ['WI_FONTS'].strip().split('.')
    have = [set(TTFont(io.BytesIO(base64.b64decode(f))).getBestCmap()) for f in fonts]
    want = {ord(c) for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.–'}
    print('letters missing from the font secret:', [''.join(map(chr, sorted(want - h))) or 'none' for h in have])
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        done = []
        for draw, name in ((lakes, 'city_lake_levels'), (supply, 'water_supply'), (townsend, 'lake_townsend')):
            for sr, end in ((0, ''), (1, '_standing_room')):
                shoot(page, draw(sr, rows), f'plate_{name}{end}.png', fonts, have, out / f'{name}{end}.tmp.jpg')
                done.append((out / f'{name}{end}.tmp.jpg', out / f'{name}{end}.jpg'))
        for a, b in done:   # replace them all together, only once all are drawn
            a.replace(b)
    late = (datetime.now(ZoneInfo('America/New_York')).date() - day).days > 2
    # the workflow fails once for each stretch of old data, so there is one email and not one a day
    status.write_text(json.dumps({'drawn': datetime.now(ZoneInfo('America/New_York')).isoformat(timespec='seconds'), 'reading': str(day), **{k: round(rows[-1][k], 1) for k in KEYS}, 'warned': str(day) if late else ''}))
    if late and old.get('warned') != str(day):
        Path(os.environ.get('RUNNER_TEMP', '/tmp'), 'old_data').write_text(str(day))
    print(status.read_text())


if __name__ == '__main__':
    main()
