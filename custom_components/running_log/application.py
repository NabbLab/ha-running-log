"""Serialized journal operations used by both native actions and WebSocket."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
import json
import logging
from uuid import uuid4

from .domain import Invalid, activity_fields, choice, distance_label, revision, shape, totals, uid
from .repository import StorageFault
from .reporting import QUERY_FIELDS, comparisons, filter_values, races, report, selection, with_pace
from .settings import FAMILIES, setting_fields, user_key

_LOGGER = logging.getLogger(__name__)
WRITES = {"activity/create", "activity/update", "activity/delete", "settings/mutate"}


class Problem(ValueError):
    def __init__(self, code, field=None):
        self.code = code
        self.field = field
        super().__init__(code)


class Journal:
    """A single event-loop writer. Requests never hold mutable durable state."""

    def __init__(self, repo, snapshot, today):
        self.repo = repo
        self.snapshot = snapshot
        self.today_now = today
        self.today = today()
        self.epoch = str(uuid4())
        self.sequence = 0
        self.lock = asyncio.Lock()
        self.listeners: set[Callable] = set()
        self.tasks = set()
        self.closed = False
        self.sensor_projection = None

    def listen(self, callback):
        self.listeners.add(callback)
        return lambda: self.listeners.discard(callback)

    def metadata(self):
        return {"api_version": 1, "stream_epoch": self.epoch, "sequence": self.sequence,
                "data_revision": self.snapshot["data_revision"], "today": self.today.isoformat()}

    def notify(self, kind, affected=()):
        self.sequence += 1
        event = {**self.metadata(), "kind": kind, "affected_runner_ids": sorted(set(affected))}
        for cb in tuple(self.listeners):
            try:
                cb(event)
            except Exception:
                _LOGGER.warning("Running Log update listener failed")

    def roll(self):
        current = self.today_now()
        if self.today != current and not self.closed:
            self.today = current
            self.notify("rollover")

    async def close(self):
        self.closed = True
        if self.tasks:
            await asyncio.gather(*tuple(self.tasks), return_exceptions=True)
        self.notify("unavailable")
        self.listeners.clear()

    def ready(self):
        if self.closed:
            raise Problem("unavailable")
        if self.repo.fenced:
            raise StorageFault("commit_unknown")

    @staticmethod
    def _receipt_key(actor, op, key):
        choice(op, WRITES, "operation")
        uid(key, "request_id")
        return f"{actor}:{op}:{key}"

    def status(self, actor, op, key):
        self.ready()
        receipt = self.snapshot["receipts"].get(self._receipt_key(actor, op, key))
        return {**receipt["result"], "replayed": True} if receipt else None

    async def mutate(self, actor, op, message, *, admin=False, authorize=None, epoch=None):
        self.ready()
        if not actor or (op == "settings/mutate" and not admin):
            raise Problem("unauthorized")
        return await self.settle(self._mutate(actor, op, message, authorize, epoch))

    async def settle(self, operation):
        task = asyncio.create_task(operation)
        self.tasks.add(task)

        def finished(done):
            self.tasks.discard(done)
            if not done.cancelled():
                done.exception()  # caller may have disconnected; task still settles

        task.add_done_callback(finished)
        return await asyncio.shield(task)

    async def _mutate(self, actor, op, message, authorize, epoch):
        async with self.lock:
            self.ready()
            if authorize is not None and not await authorize():
                raise Problem("unauthorized")
            if epoch is not None and epoch != self.epoch:
                raise Problem("stale_session")
            self.roll()
            allowed = {"request_id"}
            if op in ("activity/create", "activity/update"):
                allowed.add("activity")
            if op in ("activity/update", "activity/delete"):
                allowed.update(("activity_id", "expected_revision"))
            if op == "settings/mutate":
                allowed |= {"family", "settings"}
            shape(message, allowed | ({"id", "expected_revision"} if op == "settings/mutate" else set()), allowed)
            key = self._receipt_key(actor, op, message["request_id"])
            try:
                serialized = json.dumps(message, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
            except (TypeError, ValueError, RecursionError):
                raise Invalid("fields") from None
            if len(serialized) > 32_768:
                raise Invalid("fields")
            fingerprint = sha256(serialized.encode()).hexdigest()
            old = self.snapshot
            if receipt := old["receipts"].get(key):
                if fingerprint != receipt["fingerprint"]:
                    raise Problem("request_id_reused")
                return {**receipt["result"], "replayed": True}
            sequence = str(int(old["data_revision"]) + 1)
            if op == "settings/mutate":
                candidate, result, affected = self._setting(old, message)
            else:
                candidate, result, affected = self._activity(old, op, message)
            result["data_revision"] = sequence
            candidate.update(commit_id=str(uuid4()), data_revision=sequence,
                             receipts={**old["receipts"], key: {"fingerprint": fingerprint, "result": result}})
            await self.repo.write(old, candidate)
            self.snapshot = candidate
            self.notify("settings" if op == "settings/mutate" else "activity", affected)
            return {**result, "replayed": False}

    @staticmethod
    def _current(records, row_id, expected):
        row = records.get(uid(row_id))
        if row is None or row["revision"] != revision(expected):
            raise Problem("conflict")
        return row

    def _activity(self, old, op, message):
        rows = old["activities"].copy()
        prior = None if op == "activity/create" else self._current(rows, message["activity_id"], message["expected_revision"])
        row_id = prior["id"] if prior else str(uuid4())
        affected = {prior["runner_id"]} if prior else set()
        rev = None
        if op == "activity/delete":
            del rows[row_id]
        else:
            values = activity_fields(message["activity"], self.today)
            target = old["runners"].get(values["runner_id"])
            if not target or (target["archived"] and (prior is None or prior["runner_id"] != target["id"])):
                raise Invalid("runner_id")
            if category_id := values["category_id"]:
                cat = old["categories"].get(category_id)
                if cat is None or (cat["archived"] and (prior is None or prior["category_id"] != category_id)):
                    raise Invalid("category_id")
            stamp = datetime.now(UTC).isoformat()
            rev = str(int(prior["revision"]) + 1) if prior else "1"
            rows[row_id] = {**values, "id": row_id, "revision": rev,
                            "created_at": prior["created_at"] if prior else stamp, "updated_at": stamp,
                            "source": prior["source"] if prior else "manual",
                            "external_source": prior.get("external_source") if prior else None,
                            "external_id": prior.get("external_id") if prior else None}
            affected.add(values["runner_id"])
        return {**old, "activities": rows}, {"activity_id": row_id, "row_revision": rev}, affected

    def _setting(self, old, message):
        family = choice(message["family"], FAMILIES, "family")
        records = old[family].copy()
        row_id = message.get("id")
        prior = self._current(records, row_id, message.get("expected_revision")) if row_id is not None else None
        if prior is None and ("id" in message or "expected_revision" in message):
            raise Invalid("id")
        values = setting_fields(family, message["settings"])
        if family == "saved_ranges" and values["runner_id"] is not None and values["runner_id"] not in old["runners"]:
            raise Invalid("runner_id")
        row_id = row_id or str(uuid4())
        rev = str(int(prior["revision"]) + 1) if prior else "1"
        records[row_id] = {**values, "id": row_id, "revision": rev}
        return {**old, family: records}, {"id": row_id, "row_revision": rev}, {row_id} if family == "runners" else set()

    async def bind_from_admin_options(self, runner_id, account, expected, validate_account):
        """Only called by HA's admin-protected options flow, never via WS/action."""
        self.ready()
        return await self.settle(self._bind(runner_id, account, expected, validate_account))

    async def _bind(self, runner_id, account, expected, validate_account):
        async with self.lock:
            self.ready()
            old = self.snapshot
            associations = old["associations"].copy()
            if runner_id not in old["runners"] or associations.get(runner_id) != expected:
                raise Problem("conflict")
            if account is not None:
                if old["runners"][runner_id]["archived"] or not await validate_account(user_key(account)):
                    raise Invalid("account")
                if any(rid != runner_id and current == account for rid, current in associations.items()):
                    raise Invalid("account_in_use")
                associations[runner_id] = account
            else:
                associations.pop(runner_id, None)
            if associations != old["associations"]:
                candidate = {**old, "commit_id": str(uuid4()), "data_revision": str(int(old["data_revision"]) + 1),
                             "associations": associations}
                await self.repo.write(old, candidate)
                self.snapshot = candidate
                self.notify("settings", (runner_id,))

    def bootstrap(self, admin, actor=None):
        self.ready()
        self.roll()
        selected = next((rid for rid, account in self.snapshot["associations"].items()
                         if account == actor and not self.snapshot["runners"][rid]["archived"]), None)
        return {**self.metadata(), "admin": admin, "runners": list(self.snapshot["runners"].values()),
                "categories": list(self.snapshot["categories"].values()), "presets": list(self.snapshot["presets"].values()),
                "saved_ranges": list(self.snapshot["saved_ranges"].values()), "preferred_runner_id": selected}

    async def query(self, op, body):
        self.ready()
        self.roll()
        snapshot, meta, today = self.snapshot, self.metadata(), self.today
        result = await self.repo.hass.async_add_executor_job(_project, op, body, snapshot, meta, today)
        self.ready()
        return result


def _project(op, body, snapshot, meta, today):
    if op == "activity/get":
        shape(body, {"activity_id"}, {"activity_id"})
        row = snapshot["activities"].get(uid(body["activity_id"]))
        if row is None:
            raise Problem("not_found")
        return {**meta, "activity": row}
    allowed = {"runner_id"}
    if op in {"analytics", "history", "races", "records"}:
        allowed |= QUERY_FIELDS
    if op == "analytics":
        allowed.add("granularity")
    if op == "comparison":
        allowed.add("filters")
    if op in {"races", "records"}:
        allowed |= {"sort", "distance_um", "cursor", "page_size"}
    if op == "history":
        allowed |= {"cursor", "page_size"}
    elif op == "suggestions":
        allowed |= {"field", "search"}
    shape(body, allowed, {"runner_id", "field"} if op == "suggestions" else {"runner_id"})
    runner = snapshot["runners"].get(uid(body["runner_id"], "runner_id"))
    if runner is None:
        raise Invalid("runner_id")
    unit = runner["display_unit"]
    if op == "analytics":
        return {**meta, **report(snapshot, runner["id"], body, today)}
    if op == "comparison":
        return {**meta, "unit": unit, "periods": comparisons(snapshot, runner, filter_values(body), today)}
    race_query = op in {"races", "records"}
    if race_query:
        _, rows = races(snapshot, runner["id"], body, today, personal=op == "records")
        _, source = races(snapshot, runner["id"], {k: v for k, v in body.items() if k != "distance_um"}, today)
        representatives = {row["distance_um"]: f'{row["distance"]} {row["unit"]}' for row in source}
        distances = [{"distance_um": key, "label": representatives[key]} for key in sorted(representatives, key=int)]
    else:
        _, _, rows = selection(snapshot, runner["id"], body, today)
    if op == "report":
        values, last = totals(rows, today, runner["week_start"])
        return {**meta, "unit": unit,
                "totals": {k: {"distance_um": str(v), "label": distance_label(v, unit)} for k, v in values.items()},
                "last_activity_date": last}
    if op == "suggestions":
        field = choice(body["field"], ("shoes", "location"), "field")
        search = body.get("search", "")
        if not isinstance(search, str) or len(search) > 160:
            raise Invalid("search")
        unique = {}
        for row in sorted(rows, key=lambda r: r["updated_at"], reverse=True):
            if (value := row[field]) and search.casefold() in value.casefold():
                unique.setdefault(value.casefold(), value)
                if len(unique) == 30:
                    break
        return {**meta, "values": list(unique.values())}
    size = body.get("page_size", 30)
    if type(size) is not int or not 1 <= size <= 100:
        raise Invalid("page_size")
    if not race_query:
        rows.sort(key=lambda r: (r["date"], r["time"] or "", r["created_at"], r["id"]), reverse=True)
    query_key = sha256(json.dumps({k: v for k, v in body.items() if k not in {"cursor", "page_size"}}, sort_keys=True).encode()).hexdigest()[:24]
    marker = f'{meta["stream_epoch"]}:{meta["sequence"]}:{op}:{query_key}:'
    start = 0
    if (cursor := body.get("cursor")) is not None:
        if not isinstance(cursor, str) or len(cursor) > 180:
            raise Invalid("cursor")
        if not cursor.startswith(marker):
            raise Problem("stale_cursor")
        row_id = uid(cursor.removeprefix(marker))
        for idx, row in enumerate(rows):
            if row["id"] == row_id:
                start = idx + 1
                break
        else:
            raise Problem("stale_cursor")
    page = rows[start:start + size]
    day_totals = dict.fromkeys((row["date"] for row in page), 0)
    for row in rows:
        if row["date"] in day_totals:
            day_totals[row["date"]] += int(row["distance_um"])
    next_cursor = (f'{marker}{page[-1]["id"]}'
                   if start + size < len(rows) else None)
    return {**meta, "unit": unit, "rows": [with_pace(row, unit) for row in page],
            "day_totals": {day: distance_label(val, unit) for day, val in day_totals.items()}, "next_cursor": next_cursor,
            **({"distances": distances} if race_query else {})}
