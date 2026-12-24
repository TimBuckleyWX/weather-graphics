"""Prints yes if it is 8:15 AM Eastern or later and today's graphics are not done.

Done means drawn since 8:15 with yesterday's reading, which the city posts around 8 AM. If the city is late, later tries draw again.
"""
import json, sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def due(now, status):
    start = now.replace(hour=8, minute=15, second=0, microsecond=0)
    if now < start:
        return False
    fresh = status.get('drawn') and datetime.fromisoformat(status['drawn']) >= start
    return not fresh or date.fromisoformat(status['reading']) < now.date() - timedelta(days=1)


if __name__ == '__main__':
    f = Path(sys.argv[1])
    print('yes' if due(datetime.now(ZoneInfo('America/New_York')), json.loads(f.read_text()) if f.exists() else {}) else 'no')
