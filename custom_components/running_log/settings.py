"""Closed settings payloads shared by writers and journal validation."""
from datetime import date
import re

from .domain import SPORTS, Invalid, choice, local_date, meters_um, runner_fields, shape, text, uid

FAMILIES = ("runners", "categories", "presets", "saved_ranges")


def user_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise Invalid("account")
    return value


def setting_fields(family, body):
    if family == "runners":
        return runner_fields(body)
    extra = {"distance", "unit", "sport"} if family == "presets" else ({"start", "end", "runner_id"} if family == "saved_ranges" else set())
    required = {"name"} | (extra - {"runner_id"})
    shape(body, required | extra | {"archived"}, required)
    archived = body.get("archived", False)
    if type(archived) is not bool:
        raise Invalid("archived")
    values = {"name": text(body["name"], "name"), "archived": archived}
    if family == "presets":
        meters_um(body["distance"], body["unit"])
        values.update(distance=body["distance"], unit=body["unit"], sport=choice(body["sport"], SPORTS, "sport"))
    if family == "saved_ranges":
        start, end = [local_date(body[k], date.max) for k in ("start", "end")]
        if start > end:
            raise Invalid("range")
        runner = body.get("runner_id")
        values.update(start=start.isoformat(), end=end.isoformat(), runner_id=uid(runner, "runner_id") if runner is not None else None)
    return values
