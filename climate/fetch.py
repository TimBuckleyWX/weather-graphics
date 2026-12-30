"""Rebuilds the Greensboro climate files in this folder from ACIS (the data behind xMACIS).
Run: python climate/fetch.py     No packages or keys needed. Data runs through yesterday, or the last day ACIS has in full.
With --due it only says yes or no: is yesterday still missing from these files?"""
import csv, json, sys, urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
SID = 'GSOthr'
END = datetime.now(ZoneInfo('America/New_York')).date() - timedelta(days=1)
ELEMS = ['maxt', 'mint', 'pcpn', 'snow', 'snwd']

def acis(params):
    req = urllib.request.Request('https://data.rcc-acis.org/StnData', json.dumps(params).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)
    if 'data' not in out:
        raise SystemExit(f'ACIS: {out}')
    return out['data']

def num(v):
    """Number for math: trace counts as 0; missing, or a multi-day total (A/S), is None."""
    v = str(v).strip()
    if v == 'T': return 0.0
    try: return float(v)
    except ValueError: return None

def write(name, head, rows):
    with open(HERE / name, 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n'); w.writerow(head); w.writerows(rows)

def total(vals, nd): return round(sum(vals), nd) if vals else ''
def mean(vals): return round(sum(vals) / len(vals) + 1e-9, 1) if vals else ''

def summary(days):
    """days: list of (date, values). Averages and totals of what was reported, with the missing days counted."""
    col = {e: [num(v[i]) for _, v in days if num(v[i]) is not None] for i, e in enumerate(ELEMS)}
    hi, lo, r, s = col['maxt'], col['mint'], col['pcpn'], col['snow']
    avg = round((sum(hi)/len(hi) + sum(lo)/len(lo)) / 2 + 1e-9, 1) if hi and lo else ''
    n = len(days)
    return [avg, mean(hi), mean(lo), int(max(hi)) if hi else '', int(min(lo)) if lo else '', total(r, 2), total(s, 1),
            sum(x >= 90 for x in hi), sum(x >= 100 for x in hi), sum(x <= 32 for x in lo), sum(x >= .01 for x in r), sum(x >= .1 for x in s),
            max(n-len(hi), n-len(lo)), n-len(r), n-len(s)]
SUM = ['avg_temp','avg_high','avg_low','highest','lowest','precip_in','snow_in','days_90plus','days_100plus','days_32orbelow_low',
       'days_measurable_precip','days_measurable_snow','missing_temp_days','missing_precip_days','missing_snow_days']

def main():
    data = acis({'sid': SID, 'sdate': 'por', 'edate': str(END), 'elems': [{'name': e} for e in ELEMS]})
    data = [(date.fromisoformat(r[0]), [str(x).strip() for x in r[1:]]) for r in data]
    while data and all(v == 'M' for v in data[0][1]): data.pop(0)
    while data and 'M' in data[-1][1][:3]: data.pop()      # yesterday is not in yet; a later run adds it
    if len(data) < 40000: raise SystemExit(f'Only {len(data)} days came back; files left alone')
    # daily
    head = ['date','high','low','precip_in','snow_in','snow_depth_in']
    write('daily_all.csv', head, [[d, *v] for d, v in data])
    write('daily_current_year.csv', head, [[d, *v] for d, v in data if d.year == END.year])
    # months, years, snow seasons
    mo, yr, sn = defaultdict(list), defaultdict(list), defaultdict(list)
    for d, v in data:
        mo[d.year, d.month].append((d, v)); yr[d.year].append((d, v))
        sn[d.year if d.month >= 7 else d.year - 1].append((d, v))
    write('monthly.csv', ['year','month','days_in_file',*SUM], [[y, m, len(x), *summary(x)] for (y, m), x in mo.items()])
    write('yearly.csv', ['year','days_in_file',*SUM], [[y, len(x), *summary(x)] for y, x in yr.items()])
    rows = []
    for y, x in sn.items():
        s = [(num(v[3]), d) for d, v in x if num(v[3]) is not None]
        big = max(s, key=lambda t: t[0]) if s else (0, '')
        rows.append([f'{y}-{(y+1)%100:02d}', len(x), total([a for a, _ in s], 1), sum(a >= .1 for a, _ in s),
                     big[0] if big[0] else '', big[1] if big[0] else '', len(x) - len(s)])
    write('snow_seasons.csv', ['season_jul_jun','days_in_file','snow_in','days_measurable_snow','biggest_day_in','biggest_day_date','missing_snow_days'], rows)
    # records for each calendar day
    by = defaultdict(list)
    for d, v in data: by[d.strftime('%m-%d')].append((d.year, v))
    kinds = [('record_high',0,max),('record_low',1,min),('coolest_high',0,min),('warmest_low',1,max),('record_precip_in',2,max),('record_snow_in',3,max)]
    rows = []
    for md in sorted(by):
        row = [md]
        for name, i, pick in kinds:
            vals = [(num(v[i]), y) for y, v in by[md] if num(v[i]) is not None]
            best = pick(a for a, _ in vals)
            if i >= 2 and best == 0: row += [0, '']; continue
            row += [int(best) if i < 2 else best, ' '.join(str(y) for a, y in sorted(vals, key=lambda t: -t[1]) if a == best)]
        rows.append(row)
    write('daily_records.csv', ['month_day', *[c for k in kinds for c in (k[0], k[0].replace('_in','') + '_years')]], rows)
    # 1991-2020 normals (a leap year so Feb 29 is there)
    n = acis({'sid': SID, 'sdate': '2024-01-01', 'edate': '2024-12-31', 'elems': [{'name': e, 'normal': '1'} for e in ('maxt','mint','avgt','pcpn','snow')]})
    write('normals_daily.csv', ['month_day','normal_high','normal_low','normal_avg','normal_precip_in','normal_snow_in'], [[r[0][5:], *r[1:]] for r in n])
    n = acis({'sid': SID, 'sdate': '2025-01', 'edate': '2025-12', 'elems': [
        {'name': e, 'interval': 'mly', 'duration': 'mly', 'reduce': k, 'normal': '1'} for e, k in (('maxt','mean'),('mint','mean'),('avgt','mean'),('pcpn','sum'),('snow','sum'))]})
    write('normals_monthly.csv', ['month','normal_high','normal_low','normal_avg','normal_precip_in','normal_snow_in'], [[int(r[0][5:7]), *r[1:]] for r in n])
    (HERE / 'status.json').write_text(json.dumps({'data_through': str(data[-1][0]), 'first_day': str(data[0][0]), 'days': len(data), 'station': SID}) + '\n')
    print((HERE / 'status.json').read_text())
if '--due' in sys.argv:
    print('yes' if json.loads((HERE / 'status.json').read_text())['data_through'] < str(END) else 'no')
else:
    main()
