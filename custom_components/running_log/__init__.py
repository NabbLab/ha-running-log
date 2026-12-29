"""Running Log Home Assistant lifecycle."""

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, Platform
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .application import Journal
from .repository import JournalStore, StorageFault

DOMAIN = "running_log"
RESOURCE = "/running_log/ui/running-log.js"
ASSETS = ("running-log.js", "transport.js")


@dataclass
class Runtime:
    setup_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    journal: Journal | None = None
    static_ready: bool = False


def state(hass):
    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = Runtime()
    return hass.data[DOMAIN]


async def async_setup(hass, config):
    from .services import register

    register(hass)
    return True


async def async_setup_entry(hass, entry):
    from homeassistant.components.http import StaticPathConfig

    runtime = state(hass)
    async with runtime.setup_lock:
        repo = JournalStore(hass)
        try:
            snapshot = await repo.load()
            if snapshot is None or snapshot["journal_id"] != entry.data.get("journal_id"):
                raise StorageFault("invalid_journal")
            snapshot = await repo.upgrade(snapshot)
        except StorageFault as err:
            raise ConfigEntryError(f"Running Log journal unavailable ({err.code}); check recovery instructions") from None
        if not runtime.static_ready:
            paths = [Path(__file__).parent / "static" / name for name in ASSETS]
            if not await hass.async_add_executor_job(lambda: all(path.is_file() for path in paths)):
                raise ConfigEntryError("Running Log frontend asset is missing; reinstall the complete bundle")
            await hass.http.async_register_static_paths([
                StaticPathConfig(f"/running_log/ui/{path.name}", str(path), False) for path in paths])
            runtime.static_ready = True
        if runtime.journal is not None:
            raise ConfigEntryError("Running Log already configured")

        def today():
            return dt_util.utcnow().astimezone(ZoneInfo(hass.config.time_zone)).date()

        journal = Journal(repo, snapshot, today)
        entry.runtime_data = journal
        await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
        runtime.journal = journal

        from homeassistant.core import callback

        @callback
        def tick(_):
            journal.roll()

        entry.async_on_unload(async_track_time_interval(hass, tick, timedelta(seconds=30)))
        entry.async_on_unload(hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, tick))
    return True


async def async_unload_entry(hass, entry):
    runtime = state(hass)
    async with runtime.setup_lock:
        journal = runtime.journal
        projection = journal.sensor_projection if journal else None
        if projection:
            projection.pause()
        unloaded = False
        try:
            unloaded = await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR])
        finally:
            if not unloaded and projection:
                projection.resume()
        if not unloaded:
            return False
        runtime.journal = None
        if projection:
            projection.close()
        if journal:
            await journal.close()
    return True
