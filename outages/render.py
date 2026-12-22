"""Draws the WFMY power outage maps (full and standing room).

Usage: python render.py OUTPUT_FOLDER
Numbers come from ReadyNC (NC Emergency Management). If outages/manual.json holds numbers
entered by hand (for example from PowerOutage.us) that are still fresh, those are used instead.
Nothing is drawn unless the state table passes its own totals, so the last good map stays up.
Needs the WI_FONTS environment variable (a GitHub secret, never in this repo).
"""
import base64, html, io, json, os, re, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
ET = ZoneInfo('America/New_York')
FEED = 'https://fusion.ncsparta.gov/ReadyNC_PowerOutageAPI/html'
AREA = ['Alamance', 'Caswell', 'Chatham', 'Davidson', 'Davie', 'Forsyth', 'Guilford', 'Montgomery',
        'Randolph', 'Rockingham', 'Stokes', 'Surry', 'Wilkes', 'Yadkin']  # Alleghany only when it has a number
STEPS = [1, 500, 2500, 5000, 10000]
RED_ON, RED_OFF = 50000, 25000
NAVY, SKY = '#162A5C', '#78C8F9'
FIT = {'Alamance': 84, 'Davie': 88, 'Davidson': 92, 'Forsyth': 118, 'Yadkin': 102, 'Montgomery': 104,
       'Caswell': 112, 'Stokes': 124, 'Alleghany': 80}
L = json.loads((HERE / 'layout.json').read_text())


def download():
    for i in range(4):
        try:
            req = urllib.request.Request(FEED, headers={'User-Agent': 'WFMY-outage-map'})
            with urllib.request.urlopen(req, timeout=45) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception:
            if i == 3:
                raise
            time.sleep(8 * (i + 1))


def parse(page):
    """County table -> {name: customers out}; refuses anything that doesn't add up."""
    rows, inside = {}, False
    total = None
    for tr in re.findall(r'(?is)<tr\b.*?</tr>', page):
        cells = [html.unescape(re.sub(r'<[^>]+>', ' ', c)).strip() for c in re.findall(r'(?is)<t[hd]\b[^>]*>(.*?)</t[hd]>', tr)]
        if len(cells) != 2:
            continue
        name, n = cells
        if name.lower() == 'county':
            inside = True
        elif inside and re.fullmatch(r'[\d,]+', n):
            if name.lower().startswith('statewide'):
                total = int(n.replace(',', ''))
                break
            rows[name.title()] = int(n.replace(',', ''))
    if total is None:
        raise RuntimeError('ReadyNC table not found')
    if sum(rows.values()) != total:
        raise RuntimeError(f'ReadyNC counties add to {sum(rows.values())}, but its total says {total}')
    return rows


def numbers(now):
    f = HERE / 'manual.json'
    if f.exists():
        m = json.loads(f.read_text())
        if m.get('counts') and now < datetime.fromisoformat(m['use_until']):
            missing = [n for n in AREA if n not in m['counts']]
            if missing:
                raise RuntimeError('manual numbers are missing ' + ', '.join(missing))
            return m['counts'], datetime.fromisoformat(m['as_of']), m['source'], m.get('alert')
    rows = parse(download())
    d = {n: rows.get(n, 0) for n in AREA}
    if 'Alleghany' in rows:
        d['Alleghany'] = rows['Alleghany']
    return d, now, 'READYNC.GOV', None


def shade(v):
    return sum(v >= s for s in STEPS)


def ink(v):
    return '#FFFFFF' if shade(v) in (3, 5) else NAVY


def base(kind, d, alert):
    im = Image.open(HERE / f"plate_{kind}{'_alert' if alert else ''}.png").convert('RGB')
    a = np.asarray(im).astype(np.float32)
    relief = np.asarray(Image.open(HERE / f'relief_{kind}.png')).astype(np.float32) / 160
    K, size = 3, im.size
    polys = L['polygons'][kind]
    def mask(draw):
        m = Image.new('L', (size[0] * K, size[1] * K)); draw(ImageDraw.Draw(m))
        return np.asarray(m.resize(size, Image.LANCZOS)).astype(np.float32)[..., None] / 255
    up = lambda n: [((x + .5) * K, (y + .5) * K) for x, y in polys[n]]
    for v in range(6):
        group = [n for n in d if shade(d[n]) == v]
        if group:
            m = mask(lambda g: [g.polygon(up(n), fill=255) for n in group])
            a = a * (1 - m) + np.clip(np.array(L['colors'][v]) * relief[..., None], 0, 255) * m
    lines = mask(lambda g: [g.line(up(n) + up(n)[:2], fill=255, width=4 * K, joint='curve') for n in d])
    a = a * (1 - lines) + 255 * lines
    out = Image.fromarray(a.round().clip(0, 255).astype(np.uint8))
    # county names, white on the darkest shades
    for color in ('navy', 'white'):
        names = Image.open(HERE / f'names_{kind}_{color}.png').convert('RGBA')
        keep = Image.new('L', size)
        g = ImageDraw.Draw(keep)
        for n in d:
            if (ink(d[n]) == '#FFFFFF') == (color == 'white'):
                j = 0 if kind == 'full' else 1
                x, y = L['numbers'][n][j]
                if n == 'Alleghany':
                    g.rectangle((x - 75, y - 38, x + 65, y - 12), fill=255)
                    continue
                # stop halfway to the neighbors so a name never picks up two colors
                near = [q[j][0] for m, q in L['numbers'].items() if m not in (n, 'Alleghany') and abs(q[j][1] - y) < 40]
                x0 = max([x - 85] + [(x + q) // 2 for q in near if q < x])
                x1 = min([x + 85] + [(x + q) // 2 for q in near if q > x])
                g.rectangle((x0, y - 52, x1, y - 14), fill=255)
        alpha = Image.fromarray(np.minimum(np.asarray(names)[..., 3], np.asarray(keep)))
        out.paste(names.convert('RGB'), (0, 0), alpha)
    b = io.BytesIO(); out.save(b, 'PNG', compress_level=1)
    return base64.b64encode(b.getvalue()).decode()


def page_html(kind, d, when, source, alert, fonts):
    g, k = [], 0 if kind == 'full' else 1
    def txt(x, y, t, size, fill=NAVY, a='middle', w=800, fit=None):
        f = f' data-fit="{fit}"' if fit else ''
        g.append(f'<text x="{x}" y="{y + size * .352:.1f}" font-size="{size}" font-weight="{w}" fill="{fill}" text-anchor="{a}"{f}>{t}</text>')
    rect = lambda x0, y0, x1, y1, fill: g.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" fill="{fill}"/>')
    for n, v in d.items():
        x, y = L['numbers'][n][k]
        txt(x, y, f'{v:,}', (24 if n == 'Alleghany' else 43) - 3 * k, ink(v), fit=FIT.get(n, 150) - 8 * k)
    total = sum(d.values())
    stamp = 'AS OF ' + when.astimezone(ET).strftime('%I:%M %p %a.').lstrip('0').upper()
    source = 'SOURCE: ' + html.escape(source.upper())
    rgb = lambda v: 'rgb(%d,%d,%d)' % tuple(L['colors'][shade(v)])
    if kind == 'full':
        rect(1112, 204, 1828, 868, '#FFFFFF'); rect(1128, 220, 1812, 328, NAVY)
        txt(1308, 273.5, f'{total:,}', 82, '#FFFFFF', fit=330)
        txt(1642, 256.5, 'WITHOUT POWER', 34, '#FFFFFF'); txt(1642, 295.5, 'IN OUR AREA', 34, SKY)
        rows = sorted([n for n in d if d[n]], key=lambda n: (-d[n], n))
        txt(1470, 358.5, 'HARDEST HIT COUNTIES' if len(rows) >= 5 else 'COUNTIES WITH OUTAGES' if rows else 'NO OUTAGES REPORTED', 36)
        y = 386
        for n in rows[:5]:
            rect(1128, y, 1196, y + 78, NAVY); rect(1196, y, 1588, y + 78, 'rgb(226,235,244)'); rect(1588, y, 1812, y + 78, rgb(d[n]))
            txt(1162, y + 39, 1 + sum(v > d[n] for v in d.values()), 42, '#FFFFFF')
            txt(1219, y + 39, n.upper(), 45, a='start', fit=355); txt(1700, y + 39, f'{d[n]:,}', 50, ink(d[n]), fit=205)
            y += 87
        if len(rows) < 5:
            left = len(d) - len(rows)
            rect(1128, y, 1812, y + 78, 'rgb(232,241,248)')
            txt(1470, y + 39, f"NONE REPORTED IN {'ALL ' if not rows else ''}{left} {'OTHER ' if rows else ''}{'COUNTIES' if left > 1 else 'COUNTY'}", 34, fit=640)
        txt(1128, 843, stamp, 27, a='start'); txt(1812, 843, source, 22, a='end', fit=330)
    else:
        rect(784, 204, 1828, 296, NAVY)
        g.append(f'<text x="1306" y="277" font-weight="800" text-anchor="middle" fill="#fff"><tspan font-size="77">{total:,}</tspan>'
                 f'<tspan font-size="42" dx="28" dy="-11.5">WITHOUT POWER</tspan><tspan font-size="42" dx="14" fill="{SKY}">IN OUR AREA</tspan></text>')
        rect(1536, 778, 1814, 854, NAVY); txt(1675, 800, stamp, 26, '#FFFFFF', fit=262); txt(1675, 833, source, 18.5, SKY, fit=258)
    return f'''<style>@font-face{{font-family:P;font-weight:600;src:url(data:font/woff2;base64,{fonts[0]})}}
@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{fonts[1]})}}body{{margin:0}}svg{{display:block;font-family:P}}</style>
<svg width="1920" height="1080"><image href="data:image/png;base64,{base(kind, d, alert)}" width="1920" height="1080"/>{''.join(g)}</svg>'''


def shoot(page, markup, out):
    page.set_content(markup)
    ok = page.evaluate("""async()=>{await Promise.all([document.fonts.load('600 30px P'),document.fonts.load('800 30px P')]);
      document.querySelectorAll('[data-fit]').forEach(t=>{const w=t.getComputedTextLength(),m=+t.dataset.fit;
        if(w>m){const s=+t.getAttribute('font-size'),n=s*m/w;t.setAttribute('font-size',n);t.setAttribute('y',+t.getAttribute('y')-(s-n)*.352)}});
      return [...document.fonts].every(f=>f.status==='loaded')}""")
    if not ok:
        raise RuntimeError('fonts did not load; check the WI_FONTS secret')
    page.wait_for_timeout(200)
    page.screenshot(path=str(out), type='jpeg', quality=92)


def main():
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    d, when, source, forced = numbers(now)
    total, status = sum(d.values()), out / 'status.json'
    was = json.loads(status.read_text()).get('alert', False) if status.exists() else False
    alert = forced if forced is not None else total > RED_ON or (was and total >= RED_OFF)
    fonts = os.environ['WI_FONTS'].strip().split('.')
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        for kind, name in (('full', 'power_outages'), ('sr', 'power_outages_standing_room')):
            shoot(page, page_html(kind, d, when, source, alert, fonts), out / f'{name}.jpg')
    status.write_text(json.dumps({'alert': alert, 'total': total, 'as_of': when.isoformat(), 'source': source, 'counts': d}))
    print(source, 'total', total, 'ALERT' if alert else 'normal', d)


if __name__ == '__main__':
    main()
