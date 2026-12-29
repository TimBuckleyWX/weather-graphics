"""Prints yes if it is 4:35 PM Eastern or later and today's calendar does not have the NWS afternoon report yet."""
import json, sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def due(now, status):
    if (now.hour, now.minute) < (16, 35):
        return False
    return not (status.get('day') == str(now.date()) and status.get('today_from') == 'NWS report')


if __name__ == '__main__':
    f = Path(sys.argv[1])
    print('yes' if due(datetime.now(ZoneInfo('America/New_York')), json.loads(f.read_text()) if f.exists() else {}) else 'no')
