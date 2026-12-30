"""Pulls Greensboro (PTI, threaded record) daily highs and lows from ACIS and builds the 2026 year-in-review numbers.

Usage: python fetch.py OUTPUT_FOLDER [YEAR]
Writes OUTPUT_FOLDER/gso_YEAR.json: every day's high, low and 1991-2020 normals, whether it set or tied a
daily record (high, low, warmest low, coldest high) against all earlier years, monthly averages vs normal, and the extremes.
"""
import json, re, sys, urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

URL = 'https://data.rcc-acis.org/StnData'
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
YEAR = int(sys.argv[2]) if len(sys.argv) > 2 else 2026


def post(body):
    req = urllib.request.Request(URL, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=120))['data']


def num(v):
    m = re.match(r'-?\d+(\.\d+)?', str(v).strip())
    return float(m[0]) if m else None


hist = post({'sid': 'GSOthr', 'sdate': 'por', 'edate': f'{YEAR}-12-31', 'elems': ['maxt', 'mint']})
norm = {r[0]: (num(r[1]), num(r[2])) for r in post({'sid': 'GSOthr', 'sdate': f'{YEAR}-01-01', 'edate': f'{YEAR}-12-31',
        'elems': [{'name': 'maxt', 'normal': '1'}, {'name': 'mint', 'normal': '1'}]})}

prior = defaultdict(lambda: {'hi': [], 'lo': [], 'hilo': [], 'lohi': []})   # by MM-DD, earlier years only
days = []
for d, hi, lo in hist:
    y, md = int(d[:4]), d[5:]
    hi, lo = num(hi), num(lo)
    if y < YEAR:
        p = prior[md]
        if hi is not None: p['hi'].append((hi, y)); p['lohi'].append((hi, y))
        if lo is not None: p['lo'].append((lo, y)); p['hilo'].append((lo, y))
    elif y == YEAR:
        days.append((d, md, hi, lo))

rows = []
for d, md, hi, lo in days:
    p = prior[md]
    r = {'date': d, 'high': hi, 'low': lo, 'normal_high': norm.get(d, (None, None))[0], 'normal_low': norm.get(d, (None, None))[1]}
    if hi is not None and p['hi']:
        best = max(p['hi']); r['record_high'] = best[0]; r['record_high_year'] = best[1]
        r['new_record_high'] = hi > best[0]; r['tied_record_high'] = hi == best[0]
        worst = min(p['lohi']); r['record_low_high'] = worst[0]; r['new_record_cold_high'] = hi < worst[0]
    if lo is not None and p['lo']:
        cold = min(p['lo']); r['record_low'] = cold[0]; r['record_low_year'] = cold[1]
        r['new_record_low'] = lo < cold[0]; r['tied_record_low'] = lo == cold[0]
        warm = max(p['hilo']); r['record_high_low'] = warm[0]; r['new_record_warm_low'] = lo > warm[0]
    rows.append(r)

months = {}
for m in range(1, 13):
    sel = [r for r in rows if int(r['date'][5:7]) == m and r['high'] is not None and r['low'] is not None and r['normal_high'] is not None and r['normal_low'] is not None]
    if sel:
        avg = sum((r['high'] + r['low']) / 2 for r in sel) / len(sel)
        nrm = sum((r['normal_high'] + r['normal_low']) / 2 for r in sel) / len(sel)
        months[m] = {'avg_temp': round(avg, 1), 'normal_avg_temp': round(nrm, 1), 'departure': round(avg - nrm, 1), 'days': len(sel)}

# rank each 2026 month (and the year to date) against every earlier year, mean of daily (high+low)/2, complete months only
agg = defaultdict(lambda: [0.0, 0])
for d, hi, lo in hist:
    hi, lo = num(hi), num(lo)
    if hi is None or lo is None: continue
    y, m = int(d[:4]), int(d[5:7])
    agg[(y, m)][0] += (hi + lo) / 2; agg[(y, m)][1] += 1
import calendar
for m, v in months.items():
    ys = {y: a[0] / a[1] for (y, mm), a in agg.items() if mm == m and a[1] >= calendar.monthrange(y, m)[1] - 2}
    if YEAR in ys:
        better = sorted(y for y, t in ys.items() if round(t, 1) > round(ys[YEAR], 1))
        tied = sorted(y for y, t in ys.items() if round(t, 1) == round(ys[YEAR], 1) and y != YEAR)
        v['warmest_rank'] = len(better) + 1; v['tied_with_years'] = tied; v['years_compared'] = len(ys)
        v['coldest_rank'] = len([1 for y, t in ys.items() if round(t, 1) < round(ys[YEAR], 1)]) + 1
hs = [r for r in rows if r['high'] is not None]; ls = [r for r in rows if r['low'] is not None]
summary = {
    'last_date': rows[-1]['date'] if rows else None,
    'hottest': sorted(hs, key=lambda r: -r['high'])[:5], 'coldest_lows': sorted(ls, key=lambda r: r['low'])[:5],
    'days_100_plus': sum(r['high'] >= 100 for r in hs), 'days_90_plus': sum(r['high'] >= 90 for r in hs), 'days_80_plus': sum(r['high'] >= 80 for r in hs),
    'new_record_highs': [r['date'] for r in rows if r.get('new_record_high')], 'tied_record_highs': [r['date'] for r in rows if r.get('tied_record_high')],
    'new_record_lows': [r['date'] for r in rows if r.get('new_record_low')], 'tied_record_lows': [r['date'] for r in rows if r.get('tied_record_low')],
    'new_record_warm_lows': [r['date'] for r in rows if r.get('new_record_warm_low')],
    'new_record_cold_highs': [r['date'] for r in rows if r.get('new_record_cold_high')],
}
(out / f'gso_{YEAR}.json').write_text(json.dumps({'station': 'Greensboro PTI (GSOthr, threaded record)', 'source': 'ACIS / NOAA', 'summary': summary, 'months': months, 'days': rows}, indent=1))
print(json.dumps({k: v for k, v in summary.items() if k not in ('hottest', 'coldest_lows')}, indent=1)); print(len(rows), 'days')
