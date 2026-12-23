"""Draws the WFMY rainfall totals (full and standing room).

Usage: python render.py OUTPUT_FOLDER
Totals run from midnight and come from airport stations and automated gauges by way of the
Iowa Environmental Mesonet. A town with old or suspect data is left off. If too few towns are good, or
Greensboro is missing, nothing is drawn, so the last image stays up.
Needs the WI_FONTS environment variable (a GitHub secret, never in this repo).
"""
import base64, io, json, os, statistics, sys, time, urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
ET = ZoneInfo('America/New_York')
API = 'https://mesonet.agron.iastate.edu/api/1/'
TOWNS = {'GREENSBORO': ('NC_ASOS', 'GSO'), 'WINSTON-SALEM': ('NC_ASOS', 'INT'), 'BURLINGTON': ('NC_ASOS', 'BUY'),
         'LEXINGTON': ('NC_ASOS', 'EXX'), 'ASHEBORO': ('NC_ASOS', 'HBI'), 'REIDSVILLE': ('NC_ASOS', 'SIF'),
         'SILER CITY': ('NC_ASOS', 'SCR'), 'MOUNT AIRY': ('NC_ASOS', 'MWK'), 'WILKESBORO': ('NC_ASOS', 'UKF'),
         'DANVILLE': ('VA_ASOS', 'DAN'), 'PILOT MOUNTAIN': ('NC_DCP', 'PLTN7'), 'SPARTA': ('NC_DCP', 'SPAN7')}
# left off standing room first when there are more than 14 towns
EXTRAS = ['MEBANE', 'SILER CITY', 'DANVILLE', 'THOMASVILLE']
NAVY, LINE = '#022E67', '#5BA4E6'


def get(path):
    for i in range(4):
        try:
            req = urllib.request.Request(API + path, headers={'User-Agent': 'WFMY-rain-totals'})
            with urllib.request.urlopen(req, timeout=45) as r:
                return {x['station']: x for x in json.load(r)['data']}
        except Exception:
            if i == 3:
                raise
            time.sleep(8 * (i + 1))


def load(name):
    f = HERE / name
    return json.loads(f.read_text()) if f.exists() else {}


def totals(now):
    """-> ({town: inches}, first day, last day, observation time)"""
    # stay on yesterday until every station has reported after midnight
    last = (now - timedelta(minutes=75)).date()
    first, s = last, load('settings.json')
    if s.get('storm_start') and date.fromisoformat(s['storm_start']) <= last <= date.fromisoformat(s['storm_end']):
        first = date.fromisoformat(s['storm_start'])
    nets = {n for n, _ in TOWNS.values()}
    current = {n: get(f'currents.json?network={n}') for n in nets}
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    daily = {(n, d): get(f'daily.json?network={n}&date={d}') for n in nets for d in days}
    got, seen = {}, []
    for town, (net, sid) in TOWNS.items():
        ob = current[net].get(sid, {}).get('utc_valid')
        if not ob:
            print('left off, no report:', town); continue
        t = datetime.fromisoformat(ob.replace('Z', '+00:00')).astimezone(ET)
        # small airports send a blank, not a zero, on a dry day; a station missing altogether is left off
        amounts = [(daily[net, d][sid]['precip'] or 0) if sid in daily[net, d] else None for d in days]
        if now - t > timedelta(minutes=100) or None in amounts:
            print('left off, old or missing data:', town, t, amounts); continue
        got[town] = sum(amounts); seen.append(t)
    mid = statistics.median(got.values()) if got else 0
    for town, v in list(got.items()):
        if (mid >= .25 and v < .01) or v > 3 * mid + 2.5:
            print('left off, does not fit its neighbors:', town, v); del got[town]
    if len(got) < 8 or 'GREENSBORO' not in got:
        raise RuntimeError(f'only {len(got)} good towns; keeping the last image')
    m = load('manual.json')   # hand-checked extra towns, for a short time only
    if m.get('towns') and now < datetime.fromisoformat(m['use_until']):
        got.update({k.upper(): float(v) for k, v in m['towns'].items()})
    return got, first, last, sorted(seen)[len(seen) // 2]


def subtitle(first, last, seen):
    day = lambda d: d.strftime('%b. ').upper().replace('MAY.', 'MAY') + str(d.day)
    if first == last:
        s = last.strftime('%A, ').upper() + day(last)
    else:
        s = day(first) + '–' + (str(last.day) if first.month == last.month else day(last))
    return s + (' – AS OF ' + seen.strftime('%I:%M %p').lstrip('0') if seen.date() == last else '')


def page_html(kind, rows, sub, fonts, plate):
    if kind == 'sr':
        over = max(0, len(rows) - 14)
        rows = [r for r in rows if r[0] not in [t for t in EXTRAS if t in dict(rows)][:over]][:14]
    n, g = len(rows), []
    cols = 2 if kind == 'sr' or n <= 12 else 3
    x0, gap = (728 if kind == 'sr' else 88), 26
    w = (1832 - x0 - gap * (cols - 1)) / cols
    per = -(-n // cols)
    h = min(97, (652 - 13 * (per - 1)) / per)
    big = kind == 'full' and cols == 2
    size, num, box = (56, 68, 230) if big else (37, 52, 170) if kind == 'sr' else (40, 56, 182)
    def txt(x, y, t, s, fill, a, weight=800, fit=None, inch=False):
        g.append(f'<text x="{x:.1f}" y="{y + s * .352:.1f}" font-size="{s}" font-weight="{weight}" fill="{fill}" text-anchor="{a}"'
                 + (f' data-fit="{fit:.0f}"' if fit else '') + (' data-inch="1"' if inch else '') + f'>{t}</text>')
    txt(1040, 144.7, sub, 49.5, NAVY, 'middle', 600, 960)
    for i, (town, v) in enumerate(rows):
        x, y = x0 + (i // per) * (w + gap), 202 + (i % per) * (h + 13)
        g.append(f'<rect x="{x}" y="{y}" width="{w - box - 10}" height="{h}" fill="#fff"/>')
        g.append(f'<rect x="{x + w - box + 2}" y="{y + 2}" width="{box - 4}" height="{h - 4}" fill="{NAVY}" stroke="{LINE}" stroke-width="4"/>')
        txt(x + 20, y + h / 2, town, size, NAVY, 'start', fit=w - box - 45)
        txt(x + w - box / 2, y + h / 2, 'TRACE' if 0 < v < .005 else f'{v:.2f}', num, '#fff', 'middle', fit=box - 24, inch=not 0 < v < .005)
    return f'''<style>@font-face{{font-family:P;font-weight:600;src:url(data:font/woff2;base64,{fonts[0]})}}
@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{fonts[1]})}}body{{margin:0}}svg{{display:block;font-family:P}}</style>
<svg width="1920" height="1080"><image href="data:image/png;base64,{plate}" width="1920" height="1080"/>{''.join(g)}</svg>'''


def check_letters(fonts, texts):
    from fontTools.ttLib import TTFont
    for f, t in zip(fonts, texts):
        missing = {c for c in t if c != ' ' and ord(c) not in TTFont(io.BytesIO(base64.b64decode(f))).getBestCmap()}
        if missing:
            raise RuntimeError(f'the WI_FONTS secret has no {sorted(missing)}')


def shoot(page, markup, out):
    page.set_content(markup)
    ok = page.evaluate("""async()=>{await Promise.all([document.fonts.load('600 30px P'),document.fonts.load('800 30px P')]);
      document.querySelectorAll('[data-fit]').forEach(t=>{const w=t.getComputedTextLength(),m=+t.dataset.fit;
        if(w>m){const s=+t.getAttribute('font-size'),n=s*m/w;t.setAttribute('font-size',n);t.setAttribute('y',+t.getAttribute('y')-(s-n)*.352)}});
      // inch marks are drawn, because the font secret has no quote mark
      document.querySelectorAll('[data-inch]').forEach(t=>{const s=+t.getAttribute('font-size'),m=.34*s,x=+t.getAttribute('x')-m/2,top=+t.getAttribute('y')-.705*s;
        t.setAttribute('x',x);let l=x+t.getComputedTextLength()/2+.035*s;
        for(let i=0;i<2;i++,l+=.175*s){const p=document.createElementNS('http://www.w3.org/2000/svg','polygon');
          p.setAttribute('points',`${l+.01*s},${top} ${l+.155*s},${top} ${l+.105*s},${top+.27*s} ${l+.02*s},${top+.27*s}`);p.setAttribute('fill',t.getAttribute('fill'));t.after(p)}});
      return [...document.fonts].every(f=>f.status==='loaded')}""")
    if not ok:
        raise RuntimeError('fonts did not load; check the WI_FONTS secret')
    page.wait_for_timeout(200)
    page.screenshot(path=str(out), type='jpeg', quality=92)


def main():
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    got, first, last, seen = totals(datetime.now(ET))
    rows = sorted(got.items(), key=lambda r: (-round(r[1], 2), r[0]))
    sub = subtitle(first, last, seen)
    fonts = os.environ['WI_FONTS'].strip().split('.')
    check_letters(fonts, (sub, ''.join(got) + '0123456789.TRACE'))
    plate = base64.b64encode((HERE / 'plate.png').read_bytes()).decode()
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        for kind, name in (('full', 'rain_totals'), ('sr', 'rain_totals_standing_room')):
            shoot(page, page_html(kind, rows, sub, fonts, plate), out / f'{name}.jpg')
    (out / 'status.json').write_text(json.dumps({'title': sub, 'observed': seen.isoformat(), 'totals': dict(rows)}))
    print(sub, rows)


if __name__ == '__main__':
    main()
