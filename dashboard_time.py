from datetime import timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def dashboard_zone(name, offset):
    if name:
        try:
            zone = ZoneInfo(name)
            return zone, name, {"tz": name}
        except (ValueError, ZoneInfoNotFoundError):
            pass
    offset = offset if -1440 < offset < 1440 else 0
    zone = timezone(timedelta(minutes=-offset))
    return zone, zone.tzname(None), {"offset": offset}
