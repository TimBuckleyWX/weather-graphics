"""Draws "Near Flood Stage": the five gauges closest to (or above) flood stage, full and standing room.

Usage: python top.py OUTPUT_FOLDER
Runs after render.py on the same schedule. If too few gauges answer, nothing is drawn and the last images stay up.
"""
import base64, io, os, re, statistics, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from render import API, ET, get, points, trend

HERE = Path(__file__).parent
NAVY, LINE, SKY = '#022E67', '#5BA4E6', '#7CC8FF'
FILL = {'minor': ('#FFD43B', NAVY), 'moderate': ('#F58A1F', NAVY), 'major': ('#C81E2B', '#FFFFFF')}
# gauge: river, place, then NOAA's minor, moderate and major flood stages in feet (0 = none set)
GAUGES = {
    'ABBN7': ('ABBOTTS CREEK', 'LEXINGTON', 16, 23, 31), 'ARLN7': ('ARARAT RIVER', 'MOUNT AIRY', 20.5, 22, 27.5),
    'ARRN7': ('ARARAT RIVER', 'ARARAT', 13, 17, 21), 'BCMN7': ('NORTH BUFFALO CREEK', 'MCLEANSVILLE', 17, 20, 22),
    'BRSN7': ('BRUSH CREEK', 'GREENSBORO', 9, 11, 13), 'BUCN7': ('BUCKHORN CREEK', 'CHATHAM COUNTY', 15, 17, 0),
    'BWSN7': ('BRUSHY FORK', 'WINSTON-SALEM', 11, 14.5, 21), 'BYNN7': ('HAW RIVER', 'BYNUM', 11, 15, 17),
    'CCRN7': ('ROCKY RIVER', 'NORTHWEST CHATHAM COUNTY', 13, 17, 0), 'DVLV2': ('DAN RIVER', 'DANVILLE', 21, 26, 32),
    'EDSN7': ('SMITH RIVER', 'EDEN', 12, 15, 18), 'EKVN7': ('ELK CREEK', 'WILKES COUNTY', 12, 0, 0),
    'ELKN7': ('YADKIN RIVER', 'ELKIN', 18, 21, 25), 'ENNN7': ('YADKIN RIVER', 'ENON', 24, 32, 36),
    'FRNN7': ('DAN RIVER', 'FRANCISCO', 13, 16, 19), 'GIBN7': ('REEDY FORK', 'GIBSONVILLE', 12, 14, 0),
    'HAWN7': ('HAW RIVER', 'TOWN OF HAW RIVER', 18, 23, 27), 'HIPN7': ('EAST FORK DEEP RIVER', 'HIGH POINT', 10, 13, 16),
    'HPNN7': ('HORSEPEN CREEK', 'GREENSBORO', 11, 13, 15), 'HRMN7': ('HAW RIVER', 'MONCURE', 16, 18, 0),
    'HWBN7': ('HAW RIVER', 'NC-62, ALAMANCE COUNTY', 13, 16, 18), 'LACN7': ('LITTLE ALAMANCE CREEK', 'GRAHAM', 14, 15, 0),
    'LAON7': ('LITTLE ALAMANCE CREEK', 'BURLINGTON', 13, 15, 17), 'LBXN7': ('LITTLE RIVER', 'NC-18, ALLEGHANY COUNTY', 13, 28, 40),
    'LITN7': ('LITTLE RIVER', 'MONTGOMERY COUNTY', 14, 18, 20), 'MCFN7': ('MUDDY CREEK', 'CLEMMONS', 12, 17, 0),
    'MCKN7': ('SOUTH YADKIN RIVER', 'NEAR MOCKSVILLE', 19, 24, 28), 'MCWN7': ('MORAVIAN CREEK', 'WILKESBORO', 18, 20.5, 22.5),
    'MDRN7': ('MUDDY CREEK', 'ROBINHOOD ROAD', 21, 22, 0), 'MVSN7': ('TICK CREEK', 'WEST CHATHAM COUNTY', 12, 0, 0),
    'NBCN7': ('NORTH BUFFALO CREEK', 'NORTHEAST GREENSBORO', 13, 15, 17), 'NBUN7': ('NORTH BUFFALO CREEK', 'CHURCH STREET', 14, 16, 18),
    'NBWN7': ('NORTH BUFFALO CREEK', 'WESTOVER TERRACE', 10, 13, 16), 'OKRN7': ('REEDY FORK', 'OAK RIDGE', 10, 12, 14),
    'PNHN7': ('DAN RIVER', 'PINE HALL', 23, 0, 0), 'PRIN7': ('MAYO RIVER', 'PRICE', 8, 11, 13),
    'REFN7': ('REEDY FORK', 'NORTH ALAMANCE COUNTY', 9, 11, 12), 'RMSN7': ('DEEP RIVER', 'RAMSEUR', 20, 22, 25),
    'RYAN7': ('RYAN CREEK', 'GREENSBORO', 8, 10, 14), 'SBCN7': ('SOUTH BUFFALO CREEK', 'MCCONNELL ROAD', 17, 21, 25),
    'SBHN7': ('SOUTH BUFFALO CREEK', 'US-220, GREENSBORO', 18, 20, 22), 'SBPN7': ('SOUTH BUFFALO CREEK', 'POMONA', 11, 14, 16),
    'SLCN7': ('ROCKY RIVER', 'SILER CITY', 20, 32, 36), 'SPAN7': ('LITTLE RIVER', 'SPARTA', 8, 11, 14),
    'STFN7': ('FISHER RIVER', 'SURRY COUNTY', 9, 20, 27), 'WENN7': ('DAN RIVER', 'WENTWORTH', 19, 25, 29),
    'WERN7': ('EAST PRONG ROARING RIVER', 'WILKES COUNTY', 9.5, 12.5, 16.5), 'WKSN7': ('YADKIN RIVER', 'WILKESBORO', 14, 17, 22),
    'WRRN7': ('ROARING RIVER', 'WILKES COUNTY', 9, 15, 22), 'WWRN7': ('WEST PRONG ROARING RIVER', 'WILKES COUNTY', 24.5, 25.5, 29.5),
    'YADN7': ('YADKIN RIVER', 'YADKIN COLLEGE', 18, 25, 29)}


def ranked(now):
    """-> up to five rows, closest to flood stage (or furthest above it) first"""
    box = '?bbox.xmin=-81.7&bbox.ymin=35.0&bbox.xmax=-78.8&bbox.ymax=36.75&srid=EPSG_4326'
    live = {g['lid']: g['status']['observed'] for g in get(API.rstrip('/') + box)['gauges']}
    rows = []
    for lid, (river, place, minor, moderate, major) in GAUGES.items():
        o = live.get(lid)
        if not o or o['primary'] <= -900:
            continue
        t = datetime.fromisoformat(o['validTime'].replace('Z', '+00:00'))
        if now - t > timedelta(hours=3):
            print('left off, old reading:', lid, t); continue
        v = o['primary']
        cat = 'major' if major and v >= major else 'moderate' if moderate and v >= moderate else 'minor' if v >= minor else None
        rows.append({'lid': lid, 'river': river, 'place': place, 'gap': round(minor - v, 2), 'cat': cat, 't': t})
    if len(rows) < 25:
        raise RuntimeError(f'only {len(rows)} gauges answered; keeping the last images')
    rows = sorted(rows, key=lambda r: r['gap'])[:5]
    for r in rows:
        try:
            h = trend(points(get(API + r['lid'] + '/stageflow').get('observed')))
        except Exception as e:
            print('no trend:', r['lid'], e); h = None
        r['trend'] = None if h is None else 'RISING' if h >= .1 else 'FALLING' if h <= -.1 else 'STEADY'
    return rows


def gap_text(r):
    if r['cat']:
        return f"{-r['gap']:.1f} FT ABOVE" if r['gap'] <= -.05 else 'AT FLOOD STAGE'
    return f"{max(r['gap'], .1):.1f} FT BELOW"


def page_html(kind, rows, fonts, plate, amp):
    g = []
    def txt(x, y, t, s, fill, a='start', weight=800, fit=None):
        g.append(f'<text x="{x:.1f}" y="{y + s * .352:.1f}" font-size="{s}" font-weight="{weight}" fill="{fill}" text-anchor="{a}"'
                 + (f' data-fit="{fit:.0f}"' if fit else '') + f'>{t}</text>')
    def box(x, y, w, h, fill, line=LINE):
        g.append(f'<rect x="{x + 2}" y="{y + 2}" width="{w - 4}" height="{h - 4}" fill="{fill}" stroke="{line}" stroke-width="4"/>')
    sr = kind == 'sr'
    x0, w1, w2 = (728, 480, 380) if sr else (88, 830, 540)
    w3 = 1832 - x0 - w1 - w2 - 24
    g.append('<rect x="632" y="38" width="1190" height="134" fill="#fff"/>')   # clear the borrowed title
    seen = sorted(r['t'] for r in rows)[len(rows) // 2].astimezone(ET).strftime('%I:%M %p').lstrip('0')
    txt(1040, 81.5, 'RIVER FLOODING' if all(r['cat'] for r in rows) or any(r['cat'] == 'major' for r in rows) else 'NEAR FLOOD STAGE', 81, NAVY, 'middle')
    txt(1040, 144.7, f'RIVERS {amp} CREEKS – AS OF {seen}', 49.5, NAVY, 'middle', 600, 800)
    for i, r in enumerate(rows):
        y, h = 202 + i * 132, 118
        g.append(f'<rect x="{x0}" y="{y}" width="{w1}" height="{h}" fill="#fff"/>')
        river = re.sub(r'^(EAST|WEST) PRONG', lambda m: m[0][0] + '. PRONG', r['river']) if sr else r['river']
        txt(x0 + 26, y + 40, river, 44 if sr else 52, NAVY, fit=w1 - 48)
        txt(x0 + 26, y + 87, r['place'], 31 if sr else 34, NAVY, weight=600, fit=w1 - 48)
        x2 = x0 + w1 + 12
        fill, ink = FILL.get(r['cat'], (NAVY, '#FFFFFF'))
        box(x2, y, w2, h, fill, fill if r['cat'] else LINE)
        s = 48 if sr else 64
        if r['cat']:
            txt(x2 + w2 / 2, y + 41, gap_text(r), s, ink, 'middle', fit=w2 - 30)
            txt(x2 + w2 / 2, y + 90, r['cat'].upper() + ' FLOODING', 30 if sr else 34, ink, 'middle', fit=w2 - 30)
        else:
            txt(x2 + w2 / 2, y + h / 2, gap_text(r), s, ink, 'middle', fit=w2 - 30)
        x3, t = x2 + w2 + 12, r['trend']
        box(x3, y, w3, h, NAVY)
        cy, s = y + h / 2, 34 if sr else 48
        if t in ('RISING', 'FALLING'):
            a, k = x3 + (16 if sr else 50), (28 if sr else 38)
            d = 1 if t == 'RISING' else -1
            g.append(f'<polygon points="{a},{cy + d * k * .45} {a + k},{cy + d * k * .45} {a + k / 2},{cy - d * k * .45}" fill="{SKY}"/>')
            txt(a + k + (10 if sr else 16), cy, t, s, '#FFFFFF', fit=x3 + w3 - a - k - (22 if sr else 34))
        else:
            txt(x3 + w3 / 2, cy, t or '--', s, '#FFFFFF', 'middle', fit=w3 - 30)
    return f'''<style>@font-face{{font-family:P;font-weight:600;src:url(data:font/woff2;base64,{fonts[0]})}}
@font-face{{font-family:P;font-weight:800;src:url(data:font/woff2;base64,{fonts[1]})}}body{{margin:0}}svg{{display:block;font-family:P}}</style>
<svg width="1920" height="1080"><image href="data:image/png;base64,{plate}" width="1920" height="1080"/>{''.join(g)}</svg>'''


def letters(fonts):
    from fontTools.ttLib import TTFont
    return [set(TTFont(io.BytesIO(base64.b64decode(f))).getBestCmap()) for f in fonts]


def shoot(page, markup, out, have):
    for weight, chars in (('600', have[0]), ('800', have[1])):
        used = ''.join(re.findall(rf'<text[^>]*font-weight="{weight}"[^>]*>([^<]*)<', markup)).replace('&amp;', '&')
        missing = {c for c in used if ord(c) not in chars and c != ' '}
        if missing:
            raise RuntimeError(f'the WI_FONTS secret has no {sorted(missing)}')
    page.set_content(markup)
    ok = page.evaluate("""async()=>{await Promise.all([document.fonts.load('600 30px P'),document.fonts.load('800 30px P')]);
      document.querySelectorAll('[data-fit]').forEach(t=>{const w=t.getComputedTextLength(),m=+t.dataset.fit;
        if(w>m){const s=+t.getAttribute('font-size'),n=s*m/w;t.setAttribute('font-size',n);t.setAttribute('y',+t.getAttribute('y')-(s-n)*.352)}});
      return [...document.fonts].every(f=>f.status==='loaded')}""")
    if not ok:
        raise RuntimeError('fonts did not load; check the WI_FONTS secret')
    page.wait_for_timeout(200)
    page.screenshot(path=str(out), type='jpeg', quality=92)


def draw(rows, out):
    from playwright.sync_api import sync_playwright
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    fonts = os.environ['WI_FONTS'].strip().split('.')
    have = letters(fonts)
    alert = any(r['cat'] == 'major' for r in rows)   # Weather Impact Alert look, as on the single-river graphics
    plate = base64.b64encode((HERE / f"plate_fisher_river{'_alert' if alert else ''}.png").read_bytes()).decode()
    with sync_playwright() as p:
        page = p.chromium.launch(channel='chrome').new_page(viewport={'width': 1920, 'height': 1080})
        shots = []
        for kind, name in (('full', 'near_flood_stage'), ('sr', 'near_flood_stage_standing_room')):
            shoot(page, page_html(kind, rows, fonts, plate, '&amp;' if 38 in have[0] else 'AND'), out / f'{name}.tmp.jpg', have)
            shots.append((out / f'{name}.tmp.jpg', out / f'{name}.jpg'))
        for a, b in shots:   # replace both together, only once both are drawn
            a.replace(b)


if __name__ == '__main__':
    top = ranked(datetime.now(timezone.utc))
    for r in top:
        print(r['river'], r['place'], gap_text(r), r['cat'], r['trend'], r['t'].astimezone(ET))
    draw(top, sys.argv[1])
