"""Checked commit boundary over HA's real Store; only this integration's key."""

from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from homeassistant.helpers.json import prepare_save_json
from homeassistant.helpers.storage import Store
from homeassistant.util.json import SerializationError

from .domain import FIELDS, Invalid, activity_fields, revision, uid
from .settings import FAMILIES, setting_fields, user_key

KEY = "running_log.journal"
SCHEMA = 2
MAX_BYTES = 160 * 1024 * 1024


class StorageFault(RuntimeError):
    """Safe persistence failure. Unknown outcomes fence the writer."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def new_snapshot(runner):
    return {"schema_version": SCHEMA, "journal_id": str(uuid4()), "data_revision": "0",
            "commit_id": str(uuid4()), "runners": {runner["id"]: runner}, "activities": {},
            "receipts": {}, "categories": {}, "presets": {}, "saved_ranges": {}, "associations": {}}


def validate(snapshot):
    keys = {"schema_version", "journal_id", "data_revision", "commit_id", "runners", "activities",
            "receipts", "categories", "presets", "saved_ranges"}
    if not isinstance(snapshot, dict) or type(snapshot.get("schema_version")) is not int:
        raise StorageFault("invalid_journal")
    if snapshot["schema_version"] not in (1, SCHEMA):
        raise StorageFault("unsupported_schema")
    if snapshot["schema_version"] == SCHEMA:
        keys.add("associations")
    if set(snapshot) != keys:
        raise StorageFault("invalid_journal")
    try:
        uid(snapshot["journal_id"])
        uid(snapshot["commit_id"])
        revision(snapshot["data_revision"])
        for key in keys - {"schema_version", "journal_id", "data_revision", "commit_id"}:
            if not isinstance(snapshot[key], dict):
                raise Invalid(key)
        for key in ("runners", "activities", "categories", "presets", "saved_ranges"):
            for row_id, row in snapshot[key].items():
                if uid(row_id) != row["id"]:
                    raise Invalid(key)
        for row in snapshot["activities"].values():
            if row["runner_id"] not in snapshot["runners"]:
                raise Invalid("runner_id")
    except (Invalid, KeyError, TypeError):
        raise StorageFault("invalid_journal") from None
    return snapshot


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _validate_records(snapshot):
    """Reject malformed restored data before admitting mutations or exposing it."""
    try:
        if not snapshot["runners"]:
            raise Invalid("runners")
        if snapshot["schema_version"] == 1 and snapshot["saved_ranges"]:
            raise Invalid("saved_ranges")  # 0.1.0 never wrote a saved range
        for family in FAMILIES:
            for row in snapshot[family].values():
                fields = {k: v for k, v in row.items() if k not in {"id", "revision"}}
                if setting_fields(family, fields) != fields or revision(row["revision"]) == "0":
                    raise Invalid(family)
                if family == "saved_ranges" and row["runner_id"] is not None and row["runner_id"] not in snapshot["runners"]:
                    raise Invalid("runner_id")
        associations = snapshot.get("associations", {})
        if len(set(associations.values())) != len(associations):
            raise Invalid("account")
        for runner, account in associations.items():
            if runner not in snapshot["runners"]:
                raise Invalid("runner_id")
            user_key(account)
        for row in snapshot["activities"].values():
            entered = {k: row[k] for k in FIELDS}
            normalized = activity_fields(entered, date.max)
            if any(row[k] != v for k, v in normalized.items()) or revision(row["revision"]) == "0":
                raise Invalid("activity")
            category = row["category_id"]
            if category is not None and category not in snapshot["categories"]:
                raise Invalid("category_id")
            created, updated = (datetime.fromisoformat(row[k]) for k in ("created_at", "updated_at"))
            if any(stamp.utcoffset() != timedelta(0) for stamp in (created, updated)) or row["source"] not in {"manual", "import"}:
                raise Invalid("audit")
        seen = set()
        for key, receipt in snapshot["receipts"].items():
            actor, operation, request = key.split(":")
            if not actor or len(actor) > 64 or operation not in {"activity/create", "activity/update", "activity/delete", "settings/mutate"}:
                raise Invalid("receipt")
            uid(request)
            if set(receipt) != {"fingerprint", "result"}:
                raise Invalid("receipt")
            fingerprint = receipt["fingerprint"]
            if not isinstance(fingerprint, str) or len(fingerprint) != 64 or any(c not in "0123456789abcdef" for c in fingerprint):
                raise Invalid("receipt")
            result = receipt["result"]
            id_key = "id" if operation == "settings/mutate" else "activity_id"
            if set(result) != {id_key, "row_revision", "data_revision"}:
                raise Invalid("receipt")
            uid(result[id_key])
            if operation == "activity/delete":
                if result["row_revision"] is not None:
                    raise Invalid("receipt")
            elif revision(result["row_revision"]) == "0":
                raise Invalid("receipt")
            sequence = int(revision(result["data_revision"]))
            if not 0 < sequence <= int(snapshot["data_revision"]) or sequence in seen:
                raise Invalid("receipt")
            seen.add(sequence)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise StorageFault("invalid_journal") from None


def _reject_constant(_):
    raise ValueError("non-JSON constant")


def _read_owned(path: Path, *, candidate=None):
    """Read one exact Store envelope and sync the matching open descriptor and parent."""
    try:
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    try:
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as file:
            initial = os.fstat(file.fileno())
            if not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1 or initial.st_mode & 0o077 or initial.st_size > MAX_BYTES:
                raise StorageFault("invalid_journal")
            raw = file.read(MAX_BYTES + 1)
            if len(raw) != initial.st_size:
                raise StorageFault("invalid_journal")
            try:
                document = json.loads(raw, object_pairs_hook=_unique, parse_constant=_reject_constant)
            except (ValueError, RecursionError):
                raise StorageFault("invalid_journal") from None
            if (not isinstance(document, dict) or set(document) != {"key", "version", "minor_version", "data"}
                    or document["key"] != KEY or document["version"] != 1 or document["minor_version"] != 1):
                raise StorageFault("invalid_journal")
            content = validate(document["data"])
            if candidate is None or _canonical(content) == _canonical(candidate):
                os.fsync(file.fileno())
                os.fsync(directory)
            current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if (initial.st_dev, initial.st_ino, initial.st_size, initial.st_mtime_ns) != (
                current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns
            ):
                raise StorageFault("commit_unknown")
            return content
    finally:
        os.close(directory)


def _canonical(snapshot):
    return json.dumps(snapshot, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _check_capacity(snapshot):
    """Use the pinned HA Store encoder so an oversized write never replaces good data."""
    envelope = {"version": 1, "minor_version": 1, "key": KEY, "data": snapshot}
    try:
        _, body = prepare_save_json(envelope)
    except SerializationError:
        raise StorageFault("save_failed") from None
    if len(body.encode("utf-8") if isinstance(body, str) else body) > MAX_BYTES:
        raise StorageFault("capacity")


class JournalStore:
    def __init__(self, hass):
        self.hass = hass
        self.store = Store(hass, 1, KEY, minor_version=1, private=True, atomic_writes=True,
                           serialize_in_event_loop=False)
        self.path = Path(self.store.path)
        self.fenced = False

    async def load(self):
        try:
            disk = await self.hass.async_add_executor_job(_read_owned, self.path)
            if disk is not None:
                await self.hass.async_add_executor_job(_validate_records, disk)
                if await self.store.async_load() != disk:
                    raise StorageFault("invalid_journal")
            return disk
        except OSError:
            raise StorageFault("unavailable") from None

    async def write(self, previous, candidate):
        if self.fenced:
            raise StorageFault("commit_unknown")
        await self.hass.async_add_executor_job(_check_capacity, candidate)
        # Even a raised upstream failure may occur after the rename. Do not infer rollback.
        failed = False
        try:
            await self.store.async_save(candidate)
        except Exception:  # HA versions may also propagate other executor errors
            failed = True
        try:
            actual = await self.hass.async_add_executor_job(lambda: _read_owned(self.path, candidate=candidate))
            if not failed and actual is not None and actual["commit_id"] == candidate["commit_id"]:
                match = await self.hass.async_add_executor_job(lambda: _canonical(actual) == _canonical(candidate))
                if match:
                    return
            if actual is None and previous is None or (actual is not None and previous is not None
                    and await self.hass.async_add_executor_job(lambda: _canonical(actual) == _canonical(previous))):
                raise StorageFault("save_failed")
        except StorageFault as err:
            if err.code == "save_failed":
                raise
        except (OSError, ValueError, RecursionError):
            pass
        self.fenced = True
        raise StorageFault("commit_unknown")

    async def upgrade(self, snapshot):
        if snapshot["schema_version"] == SCHEMA:
            return snapshot
        # Keep every stored row, revision, and receipt. New HA boot epoch fences older requests.
        candidate = {**snapshot, "schema_version": SCHEMA, "commit_id": str(uuid4()), "associations": {}}
        await self.write(snapshot, candidate)
        return candidate
