"""Prints yes if it is 8:15 AM Eastern or later and the graphics have not been drawn since then today."""
import json, sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def due(now, drawn):
    start = now.replace(hour=8, minute=15, second=0, microsecond=0)
    return now >= start and (not drawn or datetime.fromisoformat(drawn) < start)


if __name__ == '__main__':
    f = Path(sys.argv[1])
    print('yes' if due(datetime.now(ZoneInfo('America/New_York')), json.loads(f.read_text()).get('drawn') if f.exists() else None) else 'no')
