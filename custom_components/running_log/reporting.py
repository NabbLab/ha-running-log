"""Civil-date query and exact projections; runs outside the event loop."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from .domain import SPORTS, Invalid, choice, distance_label, local_date, pace_label, shape, uid

DAY = timedelta(days=1)
PERIODS = ("today", "this_week", "last_week", "this_month", "last_month", "this_year", "last_year", "all_time", "custom", "saved")
FILTERS = {"types": ("activity_type", ("training", "race")), "sports": ("sport", (*SPORTS, "unspecified")),
           "environments": ("environment", ("indoor", "outdoor", "unspecified"))}
QUERY_FIELDS = {"period", "start", "end", "range_id", "filters"}
BUCKETS = ("day", "week", "month", "year")
MAX_BUCKETS = 1500


def civil(value):
    return local_date(value, date.max)


def month_shift(day, delta):
    year, month = divmod(day.year * 12 + day.month - 1 + delta, 12)
    return date(year, month + 1, 1)


def anchor(day, scale, weekday):
    if scale == "week":
        return day - timedelta(days=min(day.toordinal() - 1, (day.isoweekday() - weekday) % 7))
    if scale == "month":
        return day.replace(day=1)
    if scale == "year":
        return day.replace(month=1, day=1)
    return day


def shift(day, scale, delta):
    try:
        if scale == "month":
            return month_shift(day, delta)
        if scale == "year":
            return day.replace(year=day.year + delta)
        return day + DAY * delta * (7 if scale == "week" else 1)
    except (ValueError, OverflowError):
        return date.min if delta < 0 else date.max


def bounds(snapshot, runner, body, today):
    period = choice(body.get("period", "all_time"), PERIODS, "period")
    required = {"start", "end"} if period == "custom" else ({"range_id"} if period == "saved" else set())
    if set(body) & {"start", "end", "range_id"} != required:
        raise Invalid("range")
    if period == "all_time":
        return None, today
    if period == "today":
        return today, today
    if period in ("custom", "saved"):
        if period == "saved":
            item = snapshot["saved_ranges"].get(uid(body["range_id"], "range_id"))
            if not item or item["archived"] or item["runner_id"] not in (None, runner["id"]):
                raise Invalid("range_id")
        else:
            item = body
        start, end = civil(item["start"]), civil(item["end"])
        if start > end:
            raise Invalid("range")
        return start, min(end, today)
    relative, scale = period.split("_", 1)
    start = anchor(today, scale, runner["week_start"])
    if relative == "this":
        return start, today
    prior = shift(start, scale, -1)
    return prior, start - DAY if start > date.min else start


def filter_values(body):
    given = shape(body.get("filters", {}), FILTERS)
    result = {}
    for key, values in given.items():
        field, options = FILTERS[key]
        if not isinstance(values, list) or len(values) > len(options):
            raise Invalid(key)
        parsed = {choice(value, options, key) for value in values}
        if "unspecified" in parsed:
            parsed.remove("unspecified")
            parsed.add(None)
        result[field] = parsed
    return result


def matching(snapshot, rid, start, end, filters):
    if start and end < start:
        return []
    lo, hi = start.isoformat() if start else "", end.isoformat()
    return [row for row in snapshot["activities"].values()
            if row["runner_id"] == rid and lo <= row["date"] <= hi
            and all(row[field] in values for field, values in filters.items())]


def selection(snapshot, runner_id, body, today):
    runner = snapshot["runners"].get(uid(runner_id, "runner_id"))
    if runner is None:
        raise Invalid("runner_id")
    start, end = bounds(snapshot, runner, body, today)
    rows = matching(snapshot, runner_id, start, end, filter_values(body))
    if start is None and rows:
        start = civil(min(row["date"] for row in rows))
    return runner, (start, end), rows


def measure(amount, unit):
    return {"distance_um": str(amount), "label": distance_label(amount, unit)}


def chart(rows, start, end, scale, runner):
    if start is None or start > end:
        return []
    first = anchor(start, scale, runner["week_start"])
    grouped = defaultdict(int)
    for row in rows:
        grouped[anchor(civil(row["date"]), scale, runner["week_start"])] += int(row["distance_um"])
    buckets, cumulative = [], 0
    while first <= end:
        if len(buckets) == MAX_BUCKETS:
            raise Invalid("granularity_range")
        following = shift(first, scale, 1)
        final = min(end, following - DAY) if following > first and following != date.max else end
        amount = grouped[first]
        cumulative += amount
        buckets.append({"start": max(start, first).isoformat(), "end": final.isoformat(),
                        **measure(amount, runner["display_unit"]), "cumulative_um": str(cumulative),
                        "cumulative_label": distance_label(cumulative, runner["display_unit"])})
        if final >= end or following <= first:
            break
        first = following
    return buckets


def comparisons(snapshot, runner, filters, today):
    out = {}
    unit = runner["display_unit"]
    for key in ("week", "month", "year"):
        now = anchor(today, key, runner["week_start"])
        then = shift(now, key, -1)
        prior_last = now - DAY if now > date.min else now
        following = shift(now, key, 1)
        complete = (today == date.max or today == following - DAY)
        then_end = prior_last if complete else min(then + (today - now), prior_last)
        current = sum(int(r["distance_um"]) for r in matching(snapshot, runner["id"], now, today, filters))
        prior = sum(int(r["distance_um"]) for r in matching(snapshot, runner["id"], then, then_end, filters))
        out[key] = {"current": {"start": now.isoformat(), "end": today.isoformat(), **measure(current, unit)},
                    "previous": {"start": then.isoformat(), "end": then_end.isoformat(), **measure(prior, unit)},
                    "difference": measure(current - prior, unit), "equal_coverage": today - now == then_end - then,
                    "percent": str((Decimal(current - prior) * 100 / prior).quantize(Decimal("0.1"))) if prior else None}
    return out


def report(snapshot, runner_id, body, today):
    runner, (start, end), rows = selection(snapshot, runner_id, body, today)
    unit = runner["display_unit"]
    distances = [int(row["distance_um"]) for row in rows]
    durations = [row["duration_cs"] for row in rows if row["duration_cs"] is not None]
    total = sum(distances)
    elapsed = (end - start).days + 1 if start and end >= start else 0
    result = {"unit": unit, "start": start.isoformat() if start else None,
              "end": end.isoformat() if elapsed else None, "elapsed_days": elapsed,
              "distance": measure(total, unit), "count": len(rows), "running_days": len({r["date"] for r in rows}),
              "average_label": distance_label(Decimal(total) / len(rows), unit) if rows else None,
              "longest": measure(max(distances), unit) if rows else None,
              "duration_cs": sum(durations) if durations else None, "timed_count": len(durations),
              "weekly_label": distance_label(Decimal(total) * 7 / elapsed, unit) if elapsed else None}
    if "granularity" in body:
        result["buckets"] = chart(rows, start, end, choice(body["granularity"], BUCKETS, "granularity"), runner)
    return result


def races(snapshot, runner_id, body, today, *, personal=False):
    runner, _, rows = selection(snapshot, runner_id, body, today)
    canonical = body.get("distance_um")
    if canonical is not None and (not isinstance(canonical, str) or not canonical.isascii() or not canonical.isdecimal()
                                  or len(canonical) > 13 or not 0 < int(canonical) <= 10**12 or str(int(canonical)) != canonical):
        raise Invalid("distance_um")
    unit = runner["display_unit"]
    rows = [row for row in rows if row["activity_type"] == "race" and (canonical is None or row["distance_um"] == canonical)]
    if personal:
        winners = {}
        for row in rows:
            if row["duration_cs"] is None:
                continue
            group = (row["sport"], row["distance_um"])
            score = (row["duration_cs"], row["date"], row["time"] or "24:00", row["created_at"], row["id"])
            if group not in winners or score < winners[group][0]:
                winners[group] = (score, row)
        rows = [entry[1] for entry in winners.values()]
    sort = choice(body.get("sort", "date"), ("date", "distance", "time"), "sort")
    if sort == "time":
        rows.sort(key=lambda row: (row["duration_cs"] is None, row["duration_cs"] or 0, row["date"], row["id"]))
    elif sort == "distance":
        rows.sort(key=lambda row: (int(row["distance_um"]), row["date"], row["id"]))
    else:
        rows.sort(key=lambda row: (row["date"], row["time"] or "", row["id"]), reverse=True)
    return unit, rows


def with_pace(row, unit):
    return {**row, "pace": pace_label(row["distance_um"], row["duration_cs"], unit)}
