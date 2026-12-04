"""Schedule logic.

Two modes per digest:
  * "interval" — every N minutes (30 min … several weeks), counted from a start moment,
    optionally only on chosen weekdays and outside quiet hours (for intervals under a day);
  * "times"    — exact clock times on chosen weekdays.
A "slot" is a local timestamp key like "2026-12-03 21:00"; sent slots are remembered so
nothing is delivered twice. A grace window lets the app catch up after the computer slept.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MIN_INTERVAL = 30            # minutes
MAX_INTERVAL = 60 * 24 * 7 * 8   # 8 weeks
DEFAULT_START = "2026-01-01T21:00"


def zone(name: str, fallback: str = "UTC") -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(fallback)


def valid_tz(name: str) -> bool:
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def parse_hhmm(text: str) -> str | None:
    text = str(text).strip().replace(".", ":")
    try:
        hh, mm = map(int, text.split(":"))
    except ValueError:
        return None
    return f"{hh:02d}:{mm:02d}" if 0 <= hh < 24 and 0 <= mm < 60 else None


def _minutes(hm: str) -> int:
    h, m = map(int, (parse_hhmm(hm) or "00:00").split(":"))
    return h * 60 + m


def _key(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M")


def _tz(d: dict, tz_name: str) -> ZoneInfo:
    return zone(d.get("timezone") or tz_name)


def interval_of(d: dict) -> int:
    return max(MIN_INTERVAL, min(MAX_INTERVAL, int(d.get("interval_minutes") or 1440)))


def start_of(d: dict, tz: ZoneInfo) -> datetime:
    try:
        dt = datetime.fromisoformat(d.get("start") or DEFAULT_START)
    except ValueError:
        dt = datetime.fromisoformat(DEFAULT_START)
    return dt.replace(tzinfo=tz, second=0, microsecond=0)


def in_quiet_hours(d: dict, t: datetime) -> bool:
    if not d.get("quiet_enabled"):
        return False
    a, b, m = _minutes(d.get("quiet_from", "23:00")), _minutes(d.get("quiet_to", "08:00")), t.hour * 60 + t.minute
    if a == b:
        return False
    return a <= m < b if a < b else (m >= a or m < b)


def _allowed(d: dict, t: datetime) -> bool:
    """Weekday and quiet-hours filters apply to sub-daily intervals and to exact times."""
    if d.get("schedule_mode", "interval") == "interval" and interval_of(d) >= 1440:
        return True
    if t.weekday() not in d.get("days", list(range(7))):
        return False
    return not in_quiet_hours(d, t)


def _interval_index(d: dict, local: datetime) -> tuple[datetime, timedelta, int]:
    """Start, step and index of the latest slot not after `local` (-1 if before start)."""
    start = start_of(d, local.tzinfo)
    step = timedelta(minutes=interval_of(d))
    if local < start:
        return start, step, -1
    # wall-clock arithmetic keeps "every day at 21:00" at 21:00 across DST changes
    k = int((local.replace(tzinfo=None) - start.replace(tzinfo=None)) // step)
    return start, step, k


def due_slots(digest: dict, now_utc: datetime, tz_name: str, grace_minutes: int = 90) -> list[str]:
    if not digest.get("enabled", True):
        return []
    local = now_utc.astimezone(_tz(digest, tz_name))
    done = set(digest.get("last_slots") or [])

    if digest.get("schedule_mode", "interval") == "interval":
        start, step, k = _interval_index(digest, local)
        if k < 0:
            return []
        slot = start + k * step
        grace = timedelta(minutes=min(grace_minutes, max(1, interval_of(digest) - 1)))
        if slot <= local < slot + grace and _allowed(digest, slot) and _key(slot) not in done:
            return [_key(slot)]
        return []

    due = []
    for shift in (0, -1):  # the grace window may cross midnight
        day = (local + timedelta(days=shift)).date()
        for t in digest.get("times", []):
            hm = parse_hhmm(t)
            if not hm:
                continue
            target = datetime.combine(day, datetime.strptime(hm, "%H:%M").time(), local.tzinfo)
            if (target <= local < target + timedelta(minutes=grace_minutes)
                    and target.weekday() in digest.get("days", []) and _key(target) not in done):
                due.append(_key(target))
    return sorted(due)


def upcoming(digest: dict, now_utc: datetime, tz_name: str, count: int = 5) -> list[datetime]:
    """Next planned deliveries (local, timezone-aware)."""
    if not digest.get("enabled", True):
        return []
    local = now_utc.astimezone(_tz(digest, tz_name))
    out: list[datetime] = []
    if digest.get("schedule_mode", "interval") == "interval":
        start, step, k = _interval_index(digest, local)
        i = k + 1
        for _ in range(20000):
            slot = start + i * step
            if _allowed(digest, slot):
                out.append(slot)
                if len(out) >= count:
                    break
            i += 1
        return out
    if not digest.get("times") or not digest.get("days"):
        return []
    for shift in range(0, 15):
        day = (local + timedelta(days=shift)).date()
        if day.weekday() not in digest["days"]:
            continue
        for t in sorted(filter(None, map(parse_hhmm, digest["times"]))):
            cand = datetime.combine(day, datetime.strptime(t, "%H:%M").time(), local.tzinfo)
            if cand > local:
                out.append(cand)
                if len(out) >= count:
                    return out
    return out


def next_run(digest: dict, now_utc: datetime, tz_name: str) -> datetime | None:
    nxt = upcoming(digest, now_utc, tz_name, 1)
    return nxt[0] if nxt else None


def slots_on(digest: dict, day: date, tz_name: str) -> list[str]:
    """Clock times (HH:MM) of deliveries on a given local date — for the day strip."""
    tz = _tz(digest, tz_name)
    if digest.get("schedule_mode", "interval") == "interval":
        day_start = datetime.combine(day, datetime.min.time(), tz)
        start, step, k = _interval_index(digest, day_start - timedelta(minutes=1))
        out, i = [], k + 1
        while len(out) < 200:
            slot = start + i * step
            if slot.date() > day:
                break
            if slot.date() == day and _allowed(digest, slot):
                out.append(slot.strftime("%H:%M"))
            i += 1
        return out
    if day.weekday() not in digest.get("days", []):
        return []
    return sorted(filter(None, map(parse_hhmm, digest.get("times", []))))
