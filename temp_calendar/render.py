"""Draws the monthly calendar of official Greensboro (PTI) high temperatures, for the current month through today.

Usage: python render.py OUTPUT_FOLDER [YYYY-MM-DD | --wait]
--wait holds until today's high is in (5:30 PM at the latest).
Each high is compared with that day's 1991-2020 normal high: above is coral, below is light blue, the same is white.
Past days come from ACIS (the data behind xMACIS), with gaps filled from the NWS climate reports. Today comes only from the
NWS afternoon climate report; until it is out, today stays blank. If a past day is missing, nothing is drawn.
Photo: photo_winter.jpg (Dec-Feb), photo_spring.jpg, photo_summer.jpg, photo_fall.jpg; plain blue without one.
Needs the WI_FONTS environment variable (a GitHub secret, never in this repo).
"""
import base64, calendar, io, json, os, re, sys, time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
RAIN = HERE.parent / 'rain_calendar'
sys.path.insert(0, str(RAIN))
from render import IEM, NWS, get   # shared with the rain calendar

NAVY, WARM, COOL = '#022E67', '#FF605C', '#8FD7EE'


def num(v):
    m = re.match(r'-?\d+', str(v).strip())
    return int(m[0]) if m else None


def report(day):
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
            m = re.search(r'TEMPERATURE \(F\)\s+TODAY\s+MAXIMUM\s+(-?\d+)', t, re.I)
            if m:
                return int(m[1])


def load(day, now):
    """-> ({day of month: high}, {day of month: normal high}, last day drawn, where today came from)"""
    elems = [{'name': 'maxt'}, {'name': 'maxt', 'normal': '1'}]
    rows = json.loads(get('https://data.rcc-acis.org/StnData', {'sid': 'GSOthr', 'sdate': str(day.replace(day=1)), 'edate': str(day), 'elems': elems}))['data']
    high, normal = {int(r[0][8:]): num(r[1]) for r in rows}, {int(r[0][8:]): num(r[2]) for r in rows}
    last, source = day.day, 'official'
    if day == now.date():
        high[last], source = report(day), 'NWS report'
        if high[last] is None:
            last, source = last - 1, 'none yet'
    if any(high.get(d) is None for d in range(1, last + 1)):
        for r in json.loads(get(f'{IEM}json/cli.py?station=KGSO&year={day.year}'))['results']:
            d = date.fromisoformat(r['valid'])
            if (d.year, d.month) == (day.year, day.month) and high.get(d.day) is None and d.day <= last:
                high[d.day] = num(r['high'])
    missing = [d for d in range(1, last + 1) if high.get(d) is None or normal.get(d) is None]
    if missing:
        raise RuntimeError(f'no official high for {day:%B} {missing}; keeping the last image')
    return high, normal, last, source


def b64(path):
    return base64.b64encode(path.read_bytes()).decode()


def page_html(day, high, normal, last, fonts):
    season = ('winter', 'spring', 'summer', 'fall')[day.month % 12 // 3]
    photo = HERE / f'photo_{season}.jpg'
    count = {'w': 0, 'k': 0, 'e': 0}
    days = calendar.monthrange(day.year, day.month)[1]
    first = (day.replace(day=1).weekday() + 1) % 7
    weeks = (first + days + 6) // 7
    pitch = 575 / weeks
    k = min(1, pitch / 115)
    cells = ''
    for i in range(weeks * 7):
        d = i - first + 1
        kind = 'g' if 1 <= d <= days else 'n'   # a day still to come, or a square with no date
        if 1 <= d <= last:
            kind = 'w' if high[d] > normal[d] else 'k' if high[d] < normal[d] else 'e'
            count[kind] += 1
        cells += (f'<div class="c {kind}" style="left:{481 + i % 7 * 149}px;top:{288 + i // 7 * pitch:.2f}px">'
                  + (f'<span><i style="-webkit-mask-position:-{(d - 1) * 40 * k:.3f}px 0"></i></span>' if 1 <= d <= days else '')
                  + (f'<b>{high[d]}</b>' if 1 <= d <= last else '') + '</div>')
    stats = ''.join(f'<div class=s style="top:{y}px">{count[c]}</div>' for y, c in ((303, 'w'), (532, 'k'), (761, 'e')))
    left = f'<img src="data:image/jpeg;base64,{b64(photo)}" style="width:705px;height:1080px;object-fit:cover">' if photo.exists() else ''
    html = f'''<!doctype html><style>@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{fonts[1]})}}
*{{margin:0;box-sizing:border-box}}body{{width:1920px;height:1080px;overflow:hidden;font:800 20px/1 P;color:{NAVY};background:url(data:image/jpeg;base64,{b64(HERE / 'background.jpg')}) 0 0/1920px 1080px}}
div,img{{position:absolute;left:0;top:0;white-space:nowrap}}
.c{{width:145px;height:{pitch - 4:.2f}px}}.w{{background:{WARM}}}.k{{background:{COOL}}}.e{{background:#fff;box-shadow:inset 0 0 0 2px #C9D6E6}}.g{{background:#6484A9;color:#fff}}.n{{background:#C6D2E0}}
/* white numbers with a shadow on every day */
.w,.k,.e{{color:#fff}}.w b,.k b,.e b{{text-shadow:4px 4px 4px rgba(0,0,0,.85)}}.w span,.k span,.e span{{position:absolute;left:0;top:0;width:60px;height:50px;filter:drop-shadow(2px 2px 1.5px rgba(0,0,0,.8))}}
/* white on white needs an edge all the way around */
.e b{{text-shadow:4px 4px 4px rgba(0,0,0,.85),0 0 3px rgba(0,0,0,.9),0 0 5px rgba(0,0,0,.6)}}.e span{{filter:drop-shadow(0 0 1px rgba(0,0,0,.9)) drop-shadow(2px 2px 1.5px rgba(0,0,0,.7))}}
.c i{{position:absolute;left:8px;top:{6 * k:.1f}px;width:{38 * k:.1f}px;height:{32 * k:.1f}px;background:currentColor;-webkit-mask:url(data:image/png;base64,{b64(RAIN / 'days.png')}) 0 0/{1240 * k:.2f}px {32.5 * k:.2f}px no-repeat}}
.c b{{position:absolute;left:0;right:0;bottom:{5 * k:.1f}px;text-align:center;font-size:{70 * k:.1f}px}}
.s{{left:1563px;width:269px;text-align:center;font-size:96px;color:#fff}}</style>{left}
<img src="data:image/png;base64,{b64(HERE / 'plate.png')}"><div style="left:1040px;transform:translateX(-50%);top:42px;font-size:80.7px">{f'{day:%B} TEMPS'.upper()}</div>{cells}{stats}'''
    return html, {'above': count['w'], 'below': count['k'], 'average': count['e']}


def main():
    from fontTools.ttLib import TTFont
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    clock = lambda: datetime.now(ZoneInfo('America/New_York'))
    now, wait = clock(), '--wait' in sys.argv
    day = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 and not wait else now.date()
    high, normal, last, source = load(day, now)
    while wait and source == 'none yet' and (now.hour, now.minute) < (17, 30):
        print(f'{now:%H:%M} waiting for the NWS report', flush=True)
        time.sleep(180)
        now = clock()
        high, normal, last, source = load(day, now)
    if not last:
        print('nothing to draw yet for the new month'); return
    fonts = os.environ['WI_FONTS'].strip().split('.')
    missing = {c for c in f'{day:%B}TEMPS0123456789'.upper() if ord(c) not in TTFont(io.BytesIO(base64.b64decode(fonts[1]))).getBestCmap()}
    if missing:
        raise RuntimeError(f'the WI_FONTS secret has no {sorted(missing)}')
    html, numbers = page_html(day, high, normal, last, fonts)
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        page.set_content(html)
        if not page.evaluate("document.fonts.load('800 30px P').then(()=>[...document.fonts].every(f=>f.status==='loaded'))"):
            raise RuntimeError('fonts did not load; check the WI_FONTS secret')
        page.wait_for_timeout(400)
        page.screenshot(path=str(out / 'temp_calendar.jpg'), type='jpeg', quality=95)
        if os.environ.get('PNG'):
            page.screenshot(path=os.environ['PNG'])
    status = {'drawn': now.isoformat(timespec='seconds'), 'day': str(day), 'through': str(day.replace(day=last)), 'today_from': source, **numbers}
    (out / 'status.json').write_text(json.dumps(status))
    print(status, {d: high[d] for d in range(1, last + 1)})


if __name__ == '__main__':
    main()
