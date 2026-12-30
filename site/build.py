"""Assemble the public site (Model Center + River tracker) for GitHub Pages.

python site/build.py OUTDIR          keep the live model data (used when only the pages change)
python site/build.py OUTDIR --model  also pull a fresh set of model data (about 5-10 minutes)
python site/build.py --due           print yes when a 4 AM, 11 AM or 5 PM Eastern refresh is still owed

Fonts and logos come from the WI_SITE secret, never from this repo. The last six refreshes are carried
over from the live site, so no data is kept in the repo.
"""
import base64, datetime as dt, json, os, shutil, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
LIVE = os.environ.get('SITE_URL', 'https://timbuckleywx.github.io/weather-graphics/').rstrip('/') + '/model-center/'
SLOTS = (4, 11, 17)
WINDOW = dt.timedelta(hours=5)  # how long after a slot to keep trying


def live(name):
    """A file from the live site; None if the site has no such file yet."""
    for i in range(4):
        try:
            with urllib.request.urlopen(f'{LIVE}{name}?t={time.time_ns()}', timeout=60) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            err = e
        except OSError as e: err = e
        time.sleep(5 * (i + 1))
    raise SystemExit(f'could not read the live {name}: {err}')  # stop rather than publish without it


def due(now, updated):
    slots = [now.replace(hour=h, minute=0, second=0, microsecond=0) for h in SLOTS]
    past = [s for s in slots if s <= now]
    return bool(past) and now - past[-1] < WINDOW and (updated is None or updated < past[-1])


def main():
    if '--due' in sys.argv:
        d = live('data.json')
        print('yes' if due(dt.datetime.now(ZoneInfo('America/New_York')), dt.datetime.fromisoformat(json.loads(d)['updated_iso']) if d else None) else 'no')
        return
    out = Path(sys.argv[1]); mc = out / 'model-center'
    shutil.copytree(HERE, out, ignore=shutil.ignore_patterns('*.py', '__pycache__', 'README.md'), dirs_exist_ok=True)
    parts = os.environ['WI_SITE'].strip().split('.')
    for name, b in zip(('pn600.woff2', 'pn800.woff2', 'wfmy.webp', 'wi.webp'), parts, strict=True):
        (mc / name).write_bytes(base64.b64decode(b, validate=True))
    (mc / 'runs').mkdir(exist_ok=True)
    data, index = live('data.json'), live('runs.json')
    if data and index:
        (mc / 'data.json').write_bytes(data); (mc / 'runs.json').write_bytes(index)
        for c in json.loads(index)['cycles']:
            b = live(f"runs/{c['id']}.json")
            if b: (mc / 'runs' / f"{c['id']}.json").write_bytes(b)
    if '--model' in sys.argv or not (data and index):
        new = out.parent / 'new-data'; shutil.rmtree(new, ignore_errors=True)
        subprocess.run([sys.executable, '-I', str(HERE / 'model-center' / 'build_data.py'), str(new), str(mc / 'runs.json')], check=True, timeout=2400)
        shutil.copytree(new, mc, dirs_exist_ok=True)
        keep = {c['id'] for c in json.loads((mc / 'runs.json').read_text())['cycles']}
        for f in (mc / 'runs').glob('*.json'):
            if f.stem not in keep: f.unlink()


if __name__ == '__main__':
    main()
