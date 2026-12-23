"""Draws the WFMY river level graphics from NOAA's public river gauge feed.

Usage: python render.py OUTPUT_FOLDER
Needs the WI_FONTS environment variable (kept as a GitHub secret, never in this repo).
A gauge that can't be read keeps its previous image, and the run is marked failed.
"""
import base64, json, os, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
ET = ZoneInfo('America/New_York')
API = 'https://api.water.noaa.gov/nwps/v1/gauges/'
GAUGES = {'HAWN7': 'haw_river', 'YADN7': 'yadkin_river',
          'DVLV2': 'dan_river_danville', 'WENN7': 'dan_river_wentworth',
          'NBUN7': 'north_buffalo_creek', 'STFN7': 'fisher_river'}
# gauges NOAA measures but doesn't forecast: these show the trend instead of a crest
TREND_ONLY = {'north_buffalo_creek', 'fisher_river'}
CATS = ['action', 'minor', 'moderate', 'major']
# station colors by choice (NOAA's own key is yellow, orange, red, purple)
COLOR = {'action': '#1B78D0', 'minor': '#FFD43B', 'moderate': '#F58A1F', 'major': '#C81E2B'}
INK = {'action': '#FFFFFF', 'minor': '#022E67', 'moderate': '#022E67', 'major': '#FFFFFF'}
NAVY, SKY, PALE = '#022E67', '#5AA5E6', '#BEDEFA'
FCST = '#1B78D0'  # forecast line on the white graph
# chart area inside the left box
BX, BY, BW, BH = 88, 200, 1204, 670
X0, X1, Y0, Y1 = 176, 1272, 262, 756


def get(url):
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'WFMY-river-graphics'})
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.load(r)
        except Exception:
            if i == 3:
                raise
            time.sleep(5 * (i + 1))


def points(series):
    out = []
    for p in (series or {}).get('data') or []:
        if p.get('primary') is not None and p['primary'] > -900:
            out.append((datetime.fromisoformat(p['validTime'].replace('Z', '+00:00')), float(p['primary'])))
    return sorted(out)


def category(v, stages):
    hit = None
    for c in CATS:
        if c in stages and v >= stages[c]:
            hit = c
    return hit


def show(v, stages):
    """One decimal, but never rounded up across a flood threshold."""
    r = int(v * 10 + 0.5 + 1e-6) / 10 if v >= 0 else round(v, 1)
    if category(r, stages) != category(v, stages):
        r = int(v * 10) / 10
    return f'{r:.1f}'


def clock(t, minutes=True):
    t = t.astimezone(ET)
    h = t.strftime('%I').lstrip('0')
    m = f':{t:%M}' if minutes or t.minute else ''
    return f'{h}{m} {t:%p} {t:%a}.'.upper()


def summarize(obs, fcst, issued, stages, now):
    now_t, now_v = obs[-1]
    fut = [p for p in fcst if p[0] > now_t]
    if issued and now - issued > timedelta(hours=36):
        fut = []
    s = {'now': show(now_v, stages), 'now_cat': category(now_v, stages), 'fut': fut, 'fc_cat': None}
    if not fut:
        s.update(label='FORECAST', value='--', when='NOT AVAILABLE')
    else:
        hi = max(fut, key=lambda p: p[1])
        if hi[1] > now_v + 0.2:
            s['label'] = 'RISING TO' if hi == fut[-1] else 'FORECAST CREST'
            pick = hi
        else:
            pick = min(fut, key=lambda p: p[1])
            s['label'] = 'FALLING TO' if pick[1] < now_v - 0.2 else 'HOLDING NEAR'
        s.update(value=show(pick[1], stages), when=clock(pick[0], False))
        s['fc_cat'] = category(hi[1], stages)
        s['pick'] = pick if s['label'] == 'FORECAST CREST' else None
    order = lambda c: CATS.index(c) if c else -1
    phrase = lambda c: 'NEAR FLOOD STAGE' if c == 'action' else f'{c.upper()} FLOODING'
    if s['now_cat']:
        c = s['now_cat']
        if order(s['fc_cat']) > order(c):
            c = s['fc_cat']; s['status'] = (phrase(c), 'IN THE FORECAST')
        else:
            s['status'] = (phrase(c), 'RIGHT NOW' if c == 'action' else 'HAPPENING NOW')
    elif s['fc_cat']:
        c = s['fc_cat']; s['status'] = (phrase(c), 'IN THE FORECAST')
    else:
        c = None
        s['status'] = ('NO FLOODING', 'IN THE FORECAST') if fut else ('BELOW FLOOD', 'STAGE NOW')
    s['cat'] = c
    return s


def record_of(meta):
    """Highest crest NOAA has on file, as (stage, year)."""
    c = [(h['stage'], h['occurredTime'][:4]) for h in ((meta['flood'].get('crests') or {}).get('historic') or [])
         if (h.get('stage') or -9999) > 0 and not h.get('olddatum')]
    return max(c) if c else None


def is_alert(s, record, peak):
    """Weather Impact Alert look: major flooding now or forecast, or a level above the record."""
    return s['cat'] == 'major' or bool(record and peak > record[0])


def trend(obs):
    """Change over the past hour, or None if there is no reading from about an hour ago."""
    t, v = obs[-1]
    then = [p for p in obs if timedelta(minutes=50) <= t - p[0] <= timedelta(minutes=75)]
    return round(v - min(then, key=lambda p: abs((t - p[0]) - timedelta(hours=1)))[1], 1) if then else None


def build_html(name, obs, fcst, issued, stages, now, plates, fonts, record=None):
    s = summarize(obs, fcst, issued, stages, now)
    alert = is_alert(s, record, max([obs[-1][1]] + [v for _, v in s['fut']]))
    plate, edge = plates[alert], '#FFFFFF' if alert else SKY
    creek = 'CREEK' if name.endswith('creek') else 'RIVER'
    watch = name in TREND_ONLY and not s['fut']
    if watch and not s['cat']:
        s['status'] = ('NO FLOODING', 'RIGHT NOW')
    now_t, now_v = obs[-1]
    day0 = (now_t.astimezone(ET) - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    last = (s['fut'][-1][0] if s['fut'] else now_t).astimezone(ET)
    end = (last + timedelta(hours=1)) if s['fut'] else now_t + timedelta(hours=6)
    past = [p for p in obs if p[0] >= day0]
    vals = [v for _, v in past + s['fut']]
    peak = max([now_v] + [v for _, v in s['fut']])
    if watch:  # a creek can crest and fall within hours, so keep the stages up while that shows on the graph
        peak = max(vals)
    # quiet days show one flood line; every stage appears once the river is within 2 ft of flooding
    quiet = 'minor' in stages and peak < stages['minor'] - 2
    have = [c for c in CATS if c in stages and (not quiet or c in ('action', 'minor'))]
    top = max([stages[c] for c in have] + [0]) + 4
    top = max(top, max(vals) + 3)
    low = min(0, min(vals) - 1)
    x = lambda t: X0 + (t - day0) / (end - day0) * (X1 - X0)
    y = lambda v: Y1 - (v - low) / (top - low) * (Y1 - Y0)
    g = []
    txt = lambda X, Y, t, size, fill=NAVY, w=800, a='middle': g.append(
        f'<text x="{X:.1f}" y="{Y:.1f}" font-size="{size}" font-weight="{w}" fill="{fill}" text-anchor="{a}">{t}</text>')
    g.append(f'<rect x="{BX+2}" y="{BY+2}" width="{BW-4}" height="{BH-4}" fill="#FFFFFF" stroke="{edge}" stroke-width="4"/>')
    txt(X0, Y0 - 18, f'{creek} LEVEL IN FEET', 28, NAVY, 600, 'start')
    txt(X1, Y0 - 18, 'SOURCE: NOAA', 28, NAVY, 600, 'end')
    # flood zones
    for i, c in enumerate(have):
        hi = stages[have[i + 1]] if i + 1 < len(have) else top
        g.append(f'<rect x="{X0}" y="{y(hi):.1f}" width="{X1-X0}" height="{y(stages[c])-y(hi):.1f}" fill="{COLOR[c]}" opacity=".22"/>')
    for v in range(0, int(top) + 1, 5):
        g.append(f'<path d="M{X0} {y(v):.1f}H{X1}" stroke="#022E67" stroke-opacity=".18" stroke-width="2"/>')
        if v % 10 == 0:
            txt(X0 - 20, y(v) + 12, v, 34, a='end')
    # days
    d = day0
    while d < end:
        n = (d + timedelta(days=1, hours=3)).replace(hour=0)
        if d > day0:
            g.append(f'<path d="M{x(d):.1f} {Y0}V{Y1}" stroke="#022E67" stroke-opacity=".18" stroke-width="2"/>')
        a, b = x(d), min(x(n), X1)
        if b - a > 80:
            txt((a + b) / 2, Y1 + 92, f'{d:%a}'.upper(), 38)
        d = n
    # water: observed then forecast
    path = lambda P: 'M' + 'L'.join(f'{x(t):.1f} {y(v):.1f}' for t, v in P)
    g.append(f'<path d="{path(past)}L{x(now_t):.1f} {Y1}L{x(past[0][0]):.1f} {Y1}Z" fill="{SKY}" opacity=".45"/>')
    if s['fut']:
        W = [obs[-1]] + s['fut']
        g.append(f'<path d="{path(W)}L{x(W[-1][0]):.1f} {Y1}L{x(now_t):.1f} {Y1}Z" fill="{SKY}" opacity=".22"/>')
    for c in have:
        if c == 'action':  # label hangs under its line, clear of the flood stage label
            g.append(f'<path d="M{X0} {y(stages[c]):.1f}H{X1}" stroke="{COLOR[c]}" stroke-width="4"/>')
            g.append(f'<rect x="{X0}" y="{y(stages[c]):.1f}" width="228" height="38" fill="{COLOR[c]}"/>')
            txt(X0 + 114, y(stages[c]) + 30, f'ACTION {stages[c]:g} FT', 32, INK[c])
            continue
        g.append(f'<path d="M{X0} {y(stages[c]):.1f}H{X1}" stroke="{COLOR[c]}" stroke-width="{8 if quiet else 4}"/>')
        w = 370 if quiet else 218 if c == 'minor' else 286 if c == 'moderate' else 222
        g.append(f'<rect x="{X0}" y="{y(stages[c])-38:.1f}" width="{w}" height="38" fill="{COLOR[c]}"/>')
        txt(X0 + w / 2, y(stages[c]) - 8, f"{'FLOOD STAGE' if quiet else c.upper()} {stages[c]:g} FT", 32, INK[c])
    g.append(f'<path d="{path(past)}" fill="none" stroke="{NAVY}" stroke-width="8" stroke-linejoin="round"/>')
    if s['fut']:
        F = [obs[-1]] + s['fut']
        g.append(f'<path d="{path(F)}" fill="none" stroke="{FCST}" stroke-width="8" stroke-dasharray="18 10" stroke-linejoin="round"/>')
        if s.get('pick'):
            t, v = s['pick']
            tx = min(max(x(t), X0 + 90), X1 - 90)
            g.append(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="13" fill="{FCST}" stroke="#fff" stroke-width="4"/>')
            g.append(f'<rect x="{tx-62:.1f}" y="{y(v)-72:.1f}" width="124" height="48" fill="{NAVY}"/>')
            txt(tx, y(v) - 35, f"{s['value']}'", 38, '#FFFFFF')
    g.append(f'<circle cx="{x(now_t):.1f}" cy="{y(now_v):.1f}" r="14" fill="{NAVY}" stroke="#fff" stroke-width="4"/>')
    if y(now_v) - 28 > Y0 + 30:
        falling = watch and (trend(obs) or 0) <= -.2
        rising = s['fut'] and s['fut'][0][1] > now_v + 1
        txt(x(now_t) + (56 if falling else -46 if rising else 0), y(now_v) + (11 if falling else -28), 'NOW', 32)
    # observed / forecast bar under the graph, split at the latest reading
    split = x(now_t) if s['fut'] else X1
    g.append(f'<rect x="{X0}" y="{Y1}" width="{split-X0:.1f}" height="44" fill="{NAVY}"/>')
    txt((X0 + split) / 2, Y1 + 33, 'OBSERVED', 32, '#FFFFFF')
    if s['fut']:
        g.append(f'<rect x="{split:.1f}" y="{Y1}" width="{X1-split:.1f}" height="44" fill="{FCST}"/>')
        txt((split + X1) / 2, Y1 + 33, 'FORECAST', 32, '#FFFFFF')
        g.append(f'<path d="M{split:.1f} {y(now_v)+16:.1f}V{Y1+44}" stroke="#fff" stroke-width="4"/>')
    # right column
    RX, RW = 1308, 524
    cx = RX + RW / 2
    def box(Y, H, fill, stroke=None):
        g.append(f'<rect x="{RX+2}" y="{Y+2}" width="{RW-4}" height="{H-4}" fill="{fill}" stroke="{stroke or fill}" stroke-width="4"/>')
    def value(Y, v, fill):
        unit = '' if v == '--' else '<tspan font-size="50" dx="12">FT</tspan>'
        txt(cx, Y, v + unit, 104, fill)
    c = s['cat']
    box(200, 176, COLOR[c] if c else PALE, edge)
    txt(cx, 284, s['status'][0], 44 if len(s['status'][0]) > 15 else 54, INK[c] if c else NAVY)
    txt(cx, 342, s['status'][1], 40, INK[c] if c else NAVY)
    if watch:
        change = trend(obs)
        word = '--' if change is None else 'RISING' if change >= .2 else 'FALLING' if change <= -.2 else 'STEADY'
        note = {'--': 'NO TREND AVAILABLE', 'STEADY': 'OVER THE PAST HOUR'}.get(word) or f"{'UP' if change > 0 else 'DOWN'} {abs(change):.1f} FT IN 1 HOUR"
        box(390, 284, NAVY, edge)
        txt(cx, 440, f'{creek} LEVEL IS', 36, '#7CC8FF')
        txt(cx, 536, word, 100, '#FFFFFF')
        txt(cx, 588, note, 36, '#FFFFFF')
        if 'minor' in stages:
            gap = round(float(s['now']) - stages['minor'], 1)
            words = 'AT FLOOD STAGE' if gap == 0 else f"{abs(gap):.1f} FT {'ABOVE' if gap > 0 else 'BELOW'} FLOOD STAGE"
            pc = s['now_cat']
            g.append(f'<rect x="{RX+4}" y="610" width="{RW-8}" height="60" fill="{COLOR[pc] if pc else PALE}"/>')
            txt(cx, 652, words, 34, INK[pc] if pc else NAVY)
    else:
        box(390, 284, NAVY, edge)
        txt(cx, 440, s['label'], 36, '#7CC8FF')
        value(536, s['value'], '#FFFFFF')
        txt(cx, 588, s['when'], 40, '#FFFFFF')
        if s['value'] != '--' and 'minor' in stages:
            gap = round(float(s['value']) - stages['minor'], 1)
            words = 'AT FLOOD STAGE' if gap == 0 else f"{abs(gap):.1f} FT {'ABOVE' if gap > 0 else 'BELOW'} FLOOD STAGE"
            if record and s['label'] in ('FORECAST CREST', 'RISING TO') and float(s['value']) > record[0]:
                words = f'WOULD BREAK {record[1]} RECORD'
            pc = category(float(s['value']), stages)
            g.append(f'<rect x="{RX+4}" y="610" width="{RW-8}" height="60" fill="{COLOR[pc] if pc else PALE}"/>')
            txt(cx, 652, words, 34, INK[pc] if pc else NAVY)
    box(688, 182, '#FFFFFF', edge)
    stale = now - now_t > timedelta(hours=3)
    txt(cx, 732, f'{creek} LEVEL NOW', 34, NAVY)
    g.append(f'<text x="{cx}" y="806" font-size="80" font-weight="800" fill="{NAVY}" text-anchor="middle">{s["now"]}<tspan font-size="42" dx="10">FT</tspan></text>')
    txt(cx, 848, ('LAST REPORT ' if stale else 'AS OF ') + clock(now_t), 30, '#C81E2B' if stale else NAVY, 800 if stale else 600)
    f6, f8 = fonts
    return f'''<style>@font-face{{font-family:P;font-weight:600;src:url(data:font/woff2;base64,{f6})}}
@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{f8})}}body{{margin:0}}svg{{display:block;font-family:P}}</style>
<svg width="1920" height="1080"><image href="data:image/png;base64,{plate}" width="1920" height="1080"/>{''.join(g)}</svg>'''


def shoot(page, html, out):
    page.set_content(html)
    ok = page.evaluate("""async()=>{await document.fonts.ready;await Promise.all([document.fonts.load('600 30px P'),document.fonts.load('800 30px P')]);
      return [...document.fonts].every(f=>f.status==='loaded')}""")
    if not ok:
        raise RuntimeError('fonts did not load; check the WI_FONTS secret')
    page.wait_for_timeout(200)
    page.screenshot(path=str(out), type='jpeg', quality=92)


def main():
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    fonts = os.environ['WI_FONTS'].strip().split('.')
    bad = []
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        for lid, name in GAUGES.items():
            try:
                meta, flow = get(API + lid), get(API + lid + '/stageflow')
                cats = meta['flood']['categories']
                stages = {c: cats[c]['stage'] for c in CATS if cats.get(c, {}).get('stage', -9999) > -900}
                obs, fc = points(flow['observed']), flow.get('forecast') or {}
                iss = fc.get('issuedTime') or ''
                issued = datetime.fromisoformat(iss.replace('Z', '+00:00')) if iss[:2] == '20' else None
                plates = {a: base64.b64encode((HERE / f'plate_{name}{x}.png').read_bytes()).decode() for a, x in ((False, ''), (True, '_alert'))}
                shoot(page, build_html(name, obs, points(fc), issued, stages, datetime.now(timezone.utc), plates, fonts, record_of(meta)), out / f'{name}.jpg')
                print(name, 'level', obs[-1][1], 'at', obs[-1][0])
            except Exception as e:
                bad.append(name); print('FAILED', name, repr(e))
    if bad:
        sys.exit('Not updated: ' + ', '.join(bad))


if __name__ == '__main__':
    main()
