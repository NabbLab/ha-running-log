"""Pure Running Log v1 validation and basic mileage rules."""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import re
from uuid import UUID

FACTORS = {"mi": 1_609_344, "m": 1_000, "km": 1_000_000}
SPORTS = ("track", "cross_country", "recreational")
PERIODS = ("today", "this_week", "this_month", "this_year", "all_time")
DETAILS = {"location": 160, "event": 160, "shoes": 160, "notes": 2000}
FIELDS = {"runner_id", "date", "time", "distance", "unit", "activity_type", "category_id", "sport", "duration_cs", "environment", *DETAILS}


class Invalid(ValueError):
    """A safe field or operation error, never the input itself."""


def text(value, key, limit=80, *, optional=False):
    if optional and value is None:
        return None
    if not isinstance(value, str) or len(value) > limit or not value.strip():
        raise Invalid(key)
    if any(0xD800 <= ord(c) <= 0xDFFF or c == "\0" for c in value):
        raise Invalid(key)
    return value.strip()


def choice(value, allowed, field, *, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or value not in allowed:
        raise Invalid(field)
    return value


def uid(value, field="id"):
    try:
        if not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
            raise ValueError
    except ValueError:
        raise Invalid(field) from None
    return value


def revision(value):
    if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]{0,17}", value):
        raise Invalid("revision")
    return value


def shape(value, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise Invalid("fields")
    return value


def meters_um(value, unit):
    choice(unit, FACTORS, "unit")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,3})?", value):
        raise Invalid("distance")
    whole, _, fractional = value.partition(".")
    result = (int(whole) * 1000 + int(fractional.ljust(3, "0"))) * FACTORS[unit]
    if not 0 < result <= 1_000_000_000_000:
        raise Invalid("distance")
    return result


def centiseconds(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}:(?:[0-5][0-9]:)?[0-5][0-9](?:\.[0-9]{1,2})?", value):
        raise Invalid("duration")
    whole, _, frac = value.partition(".")
    total = 0
    for field in whole.split(":"):
        total = total * 60 + int(field)
    return valid_duration(total * 100 + int(frac.ljust(2, "0")))


def valid_duration(value):
    if value is None:
        return None
    if type(value) is not int or not 0 < value <= 7 * 24 * 60 * 60 * 100:
        raise Invalid("duration")
    return value


def local_date(value, today):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise Invalid("date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise Invalid("date") from None
    if parsed > today:
        raise Invalid("date")
    return parsed


def week_start(day, weekday):
    return day - timedelta(days=(day.isoweekday() - weekday) % 7)


def distance_label(distance, unit):
    val = Decimal(distance) / (FACTORS[unit] * 1000)
    return format(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def pace_label(distance, duration, unit):
    if duration is None:
        return None
    seconds = int((Decimal(duration) * FACTORS[unit] * 10 / int(distance)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    mins, remainder = divmod(seconds, 60)
    return f"{mins}:{remainder:02d} /{unit}"


def runner_fields(body):
    shape(body, {"name", "archived", "week_start", "display_unit", "entry_unit", "color", "icon"}, {"name"})
    archived, weekday = body.get("archived", False), body.get("week_start", 1)
    if type(archived) is not bool or type(weekday) is not int or weekday not in range(1, 8):
        raise Invalid("runner_settings")
    icon, color = body.get("icon"), body.get("color")
    if icon is not None and (not isinstance(icon, str) or not re.fullmatch(r"mdi:[a-z0-9-]{1,70}", icon)):
        raise Invalid("icon")
    if color is not None and (not isinstance(color, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", color)):
        raise Invalid("color")
    return {"name": text(body["name"], "name"), "archived": archived, "week_start": weekday,
            "entry_unit": choice(body.get("entry_unit", "mi"), FACTORS, "entry_unit"),
            "display_unit": choice(body.get("display_unit", "mi"), ("mi", "km"), "display_unit"),
            "icon": icon, "color": color}


def activity_fields(body, today):
    shape(body, FIELDS, {"runner_id", "date", "distance", "unit"})
    unit = body["unit"]
    um = meters_um(body["distance"], unit)
    kind = choice(body.get("activity_type", "training"), ("training", "race"), "activity_type")
    sport = choice(body.get("sport"), SPORTS, "sport", optional=kind == "training")
    category = body.get("category_id")
    local_time = body.get("time")
    if local_time is not None and (not isinstance(local_time, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", local_time)):
        raise Invalid("time")
    if category is not None:
        uid(category, "category_id")
    details = {k: text(body.get(k), k, n, optional=True) for k, n in DETAILS.items()}
    if (kind == "race" and category is not None) or (kind == "training" and details["event"] is not None):
        raise Invalid("activity_type")
    return {"runner_id": uid(body["runner_id"], "runner_id"), "date": local_date(body["date"], today).isoformat(),
            "time": local_time, "distance": body["distance"], "unit": unit, "distance_um": str(um),
            "activity_type": kind, "sport": sport, "category_id": category,
            "duration_cs": valid_duration(body.get("duration_cs")),
            "environment": choice(body.get("environment"), ("indoor", "outdoor"), "environment", optional=True), **details}


def totals(rows, today, weekday):
    day = today.isoformat()
    thresholds = {"today": day, "this_week": week_start(today, weekday).isoformat(), "this_month": today.replace(day=1).isoformat(),
                  "this_year": today.replace(month=1, day=1).isoformat(), "all_time": ""}
    result = dict.fromkeys(thresholds, 0)
    last = None
    for row in rows:
        d = row["date"]
        last = max(last or d, d)
        if d <= day:
            for key, start in thresholds.items():
                if d >= start:
                    result[key] += int(row["distance_um"])
    return result, last
