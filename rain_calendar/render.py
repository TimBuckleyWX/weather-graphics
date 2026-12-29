"""Draws the monthly rain calendar for Greensboro (PTI), for the current month through today.

Usage: python render.py OUTPUT_FOLDER [YYYY-MM-DD | --wait]
--wait holds until today's rain is in (5:30 PM at the latest), so one run that starts early is enough.
Past days come from ACIS (the data behind xMACIS), with gaps filled from the NWS climate reports. Today comes from the NWS
afternoon climate report, out about 4:35 to 5 PM; from 5:15 PM on, the PTI gauge's running total stands in if it is late.
A trace shows as TR and counts as dry. If a past day is missing, nothing is drawn, so the last image stays up.
Needs the WI_FONTS environment variable (a GitHub secret, never in this repo).
"""
import base64, calendar, io, json, os, re, sys, time, urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
NAVY, GREEN, BLUE = '#022E67', '#A9E8A0', '#A5DDF5'
IEM = 'https://mesonet.agron.iastate.edu/'
NWS = 'https://api.weather.gov/products/types/CLI/locations/GSO'
# small pictures stand in for characters the font secret does not have: width per point of type size, and picture size
SIGNS = {'"': ('inch', .438), '+': ('plus', .5068), '-': ('minus', .5068)}


def get(url, data=None):
    headers = {'User-Agent': 'WFMY-rain-calendar'}
    if data is not None:
        data, headers['Content-Type'] = json.dumps(data).encode(), 'application/json'
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=45) as r:
                return r.read().decode()
        except Exception:
            if i == 2:
                raise
            time.sleep(8 * (i + 1))


def num(v):
    """Inches; .001 for a trace, None if missing."""
    v = str(v).strip().rstrip('RAS')
    if v == 'T':
        return .001
    try:
        return max(0., float(v))
    except ValueError:
        return None


def report(day):
    """Today's rain from the NWS afternoon report, or None if it is not out."""
    want, texts = f'CLIMATE SUMMARY FOR {day:%B} {day.day} {day.year}'.upper(), []
    try:
        texts += [json.loads(get(x['@id']))['productText'] for x in json.loads(get(NWS))['@graph'][:4]]
    except Exception as e:
        print('NWS API:', e)
    try:
        texts += get(IEM + 'cgi-bin/afos/retrieve.py?pil=CLIGSO&limit=4&fmt=text').split('\x03')
    except Exception as e:
        print('IEM text:', e)
    for t in texts:
        if want in re.sub(r'\s+', ' ', t.upper()):
            m = re.search(r'PRECIPITATION \(IN\).*?\n\s*TODAY\s+(T|[\d.]+)', t, re.S | re.I)
            if m and num(m[1]) is not None:
                return num(m[1])


def gauge(day):
    for r in json.loads(get(f'{IEM}api/1/daily.json?station=GSO&network=NC_ASOS&year={day.year}&month={day.month}'))['data']:
        if r['date'] == str(day) and r.get('precip') is not None:
            return num(r['precip'])


def load(day, now):
    """-> ({day of month: inches}, last day drawn, normal to date, where today came from)"""
    elems = [{'name': 'pcpn'}, {'name': 'pcpn', 'interval': 'dly', 'duration': 'mtd', 'reduce': 'sum', 'normal': '1'}]
    rows = json.loads(get('https://data.rcc-acis.org/StnData', {'sid': 'GSOthr', 'sdate': str(day.replace(day=1)), 'edate': str(day), 'elems': elems}))['data']
    rain, last, source = {int(r[0][8:]): num(r[1]) for r in rows}, day.day, 'official'
    if day == now.date():
        rain[last], source = report(day), 'NWS report'
        if rain[last] is None and (now.hour, now.minute) >= (17, 15):
            rain[last], source = gauge(day), 'PTI gauge'
        if rain[last] is None:
            last, source = last - 1, 'none yet'
    if any(rain.get(d) is None for d in range(1, last + 1)):
        for r in json.loads(get(f'{IEM}json/cli.py?station=KGSO&year={day.year}'))['results']:
            d = date.fromisoformat(r['valid'])
            if (d.year, d.month) == (day.year, day.month) and rain.get(d.day) is None and d.day <= last:
                rain[d.day] = num(r['precip'])
    missing = [d for d in range(1, last + 1) if rain.get(d) is None]
    if missing:
        raise RuntimeError(f'no official rainfall for {day:%B} {missing}; keeping the last image')
    return rain, last, float(rows[last - 1][2]) if last else 0., source


def b64(name):
    return base64.b64encode((HERE / name).read_bytes()).decode()


def page_html(day, rain, last, normal, fonts):
    wet = {d: round(rain[d], 2) for d in range(1, last + 1) if rain[d] >= .005}
    total = round(sum(wet.values()), 2)
    diff = round(total - normal, 2)
    word, color = ('above', GREEN) if diff > 0 else ('below', BLUE) if diff < 0 else ('average', BLUE)
    days = calendar.monthrange(day.year, day.month)[1]
    first = (day.replace(day=1).weekday() + 1) % 7   # blank squares before the 1st
    weeks = (first + days + 6) // 7
    pitch = 575 / weeks
    k = min(1, pitch / 115)   # type shrinks a little in a six-week month
    pic = lambda t: ''.join(f'<u class="{SIGNS[c][0]}"></u>' if c in SIGNS else c for c in t)
    cells = ''
    for i in range(weeks * 7):
        d = i - first + 1
        kind = 'n' if d < 1 or d > days else 'g' if d > last else 'w' if d in wet else 'd'
        amount = pic(f'{wet[d]:.2f}"') if d in wet else 'TR' if 0 < d <= last and rain[d] > 0 else ''
        cells += (f'<div class="c {kind}" style="left:{481 + i % 7 * 149}px;top:{288 + i // 7 * pitch:.2f}px">'
                  + (f'<i style="-webkit-mask-position:-{(d - 1) * 160 * .25 * k:.3f}px 0"></i>' if 1 <= d <= days else '') + f'<b>{amount}</b></div>')
    size = 94 if total < 10 else 80
    stat = lambda top, s, t, c='#fff': f'<div class=s style="top:{top}px;font-size:{s}px;color:{c}">{t}</div>'
    signs = ''.join(f'.{n}{{width:{w}em;-webkit-mask-image:url(data:image/png;base64,{b64(n + ".png")})}}' for n, w in SIGNS.values())
    html = f'''<!doctype html><style>@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{fonts[1]})}}
*{{margin:0;box-sizing:border-box}}body{{width:1920px;height:1080px;overflow:hidden;font:800 20px/1 P;color:{NAVY};background:url(data:image/png;base64,{b64('plate.png')}) 0 0/1920px 1080px}}
div{{position:absolute;white-space:nowrap}}u{{display:inline-block;height:1em;vertical-align:top;background:currentColor;-webkit-mask-repeat:no-repeat;-webkit-mask-size:{400 / 240:.4f}em 1em;-webkit-mask-position:-{20 / 240:.4f}em 0}}{signs}
.c{{width:145px;height:{pitch - 4:.2f}px}}.w{{background:{GREEN}}}.d{{background:#fff;box-shadow:inset 0 0 0 2px #C9D6E6}}.g{{background:#6484A9;color:#fff}}.n{{background:#C6D2E0}}
.c i{{position:absolute;left:8px;top:{6 * k:.1f}px;width:{38 * k:.1f}px;height:{32 * k:.1f}px;background:currentColor;-webkit-mask:url(data:image/png;base64,{b64('days.png')}) 0 0/{4960 * .25 * k:.2f}px {130 * .25 * k:.2f}px no-repeat}}
.c b{{position:absolute;left:0;right:0;bottom:{10 * k:.1f}px;text-align:center;font-size:{52 * k:.1f}px;letter-spacing:-1px}}.c u{{margin-right:-1px}}
.s{{left:1563px;width:269px;text-align:center}}.word{{left:1568px;top:503px;width:259px;height:40px;background:{color};-webkit-mask:url(data:image/png;base64,{b64(word + '.png')}) 0 0/259px 40px}}</style>
<div style="left:1040px;transform:translateX(-50%);top:42px;font-size:80.7px">{day:%B} RAIN</div>{cells}
{stat(314, size, f'<span style="line-height:94px">' + pic(f'{total:.2f}"') + '</span>')}{stat(438, 62, pic(f'{diff:+.2f}"' if diff else '0.00"'), color)}<div class=word></div>
{stat(627, 76, len(wet))}{stat(784, 76, last - len(wet))}'''.replace(f'{day:%B} RAIN', f'{day:%B} RAIN'.upper())
    return html, {'total': f'{total:.2f}', 'departure': f'{diff:+.2f}', 'wet': len(wet), 'dry': last - len(wet)}


def main():
    from fontTools.ttLib import TTFont
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(ZoneInfo('America/New_York'))
    wait = '--wait' in sys.argv
    day = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 and not wait else now.date()
    rain, last, normal, source = load(day, now)
    while wait and source == 'none yet' and (now.hour, now.minute) < (17, 30):
        print(f'{now:%H:%M} waiting for the NWS report', flush=True)
        time.sleep(180)
        now = datetime.now(ZoneInfo('America/New_York'))
        rain, last, normal, source = load(day, now)
    if not last:
        print('nothing to draw yet for the new month'); return
    fonts = os.environ['WI_FONTS'].strip().split('.')
    missing = {c for c in f'{day:%B} RAIN TR 0123456789.'.upper() if c != ' ' and ord(c) not in TTFont(io.BytesIO(base64.b64decode(fonts[1]))).getBestCmap()}
    if missing:
        raise RuntimeError(f'the WI_FONTS secret has no {sorted(missing)}')
    html, numbers = page_html(day, rain, last, normal, fonts)
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        page.set_content(html)
        if not page.evaluate("document.fonts.load('800 30px P').then(()=>[...document.fonts].every(f=>f.status==='loaded'))"):
            raise RuntimeError('fonts did not load; check the WI_FONTS secret')
        page.wait_for_timeout(400)
        page.screenshot(path=str(out / 'rain_calendar.jpg'), type='jpeg', quality=95)
    status = {'drawn': now.isoformat(timespec='seconds'), 'day': str(day), 'through': str(day.replace(day=last)), 'today_from': source, **numbers}
    (out / 'status.json').write_text(json.dumps(status))
    print(status)


if __name__ == '__main__':
    main()
