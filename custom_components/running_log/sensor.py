"""Coalesced, off-loop sensor projections of committed journal snapshots."""
from datetime import date
from decimal import Decimal
import logging

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfLength
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo

from . import DOMAIN
from .domain import PERIODS, totals

METRICS = (*("distance_" + item for item in PERIODS), "last_activity_date")
_LOGGER = logging.getLogger(__name__)


def project(snapshot, today):
    """The journal shares snapshots by copy-on-write, never mutating existing rows."""
    grouped = {rid: [] for rid in snapshot["runners"]}
    for row in snapshot["activities"].values():
        grouped[row["runner_id"]].append(row)
    return {rid: totals(rows, today, snapshot["runners"][rid]["week_start"]) for rid, rows in grouped.items()}


class Projection:
    def __init__(self, hass, entry, journal, add):
        self.hass, self.entry, self.journal, self.add = hass, entry, journal, add
        self.entities = {}
        self.generation = 0
        self.task = None
        self.retry = None
        self.active = True
        self.unlisten = journal.listen(self.request)

    @callback
    def request(self, event=None):
        if not self.active or self.journal.closed or (event and event["kind"] == "unavailable"):
            return
        self.generation += 1
        if self.retry is not None:
            self.retry.cancel()
            self.retry = None
        if self.task is None:
            self.task = self.hass.async_create_task(self.run(), "Running Log sensor projection", eager_start=False)

    async def run(self):
        try:
            while self.active and not self.journal.closed and not self.journal.repo.fenced:
                generation = self.generation
                snapshot, today = self.journal.snapshot, self.journal.today
                marker = (self.journal.epoch, self.journal.sequence)
                try:
                    result = await self.hass.async_add_executor_job(project, snapshot, today)
                    if not self.active or self.journal.closed or self.journal.repo.fenced:
                        return
                    if (generation != self.generation or snapshot is not self.journal.snapshot
                            or marker != (self.journal.epoch, self.journal.sequence)):
                        continue
                    self.publish(snapshot, result)
                except Exception as err:
                    # Already committed: projection failure must not affect acknowledgement.
                    _LOGGER.warning("Running Log sensor refresh failed (%s); retrying", type(err).__name__)
                    if self.active and not self.journal.closed and not self.journal.repo.fenced:
                        self.retry = self.hass.loop.call_later(5, self.request)
                return
        finally:
            self.task = None

    @callback
    def pause(self):
        self.active = False
        self.generation += 1
        if self.retry is not None:
            self.retry.cancel()
            self.retry = None

    @callback
    def resume(self):
        self.active = True
        self.request()

    @callback
    def close(self):
        self.pause()
        self.unlisten()

    @callback
    def publish(self, snapshot, result):
        new = {}
        for rid, (values, last) in result.items():
            runner = snapshot["runners"][rid]
            fresh = rid not in self.entities
            if fresh:
                new[rid] = [RunningSensor(snapshot["journal_id"], runner, key) for key in METRICS]
            entities = new[rid] if fresh else self.entities[rid]
            if entities[0].runner_name != runner["name"]:
                registry = dr.async_get(self.hass)
                for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
                    if (DOMAIN, entities[0].identifier) in device.identifiers:
                        registry.async_update_device(device.id, name=runner["name"])
                        break
            for entity in entities:
                key = entity.translation_key
                value = ((date.fromisoformat(last) if last else None) if key == "last_activity_date"
                         else Decimal(values[key.removeprefix("distance_")]) / 1_000_000)
                entity.update_from_journal(runner["name"], value, publish=not fresh)
        if new:
            self.add([entity for entities in new.values() for entity in entities])
            self.entities.update(new)


async def async_setup_entry(hass, entry, async_add_entities):
    journal = entry.runtime_data
    projection = journal.sensor_projection = Projection(hass, entry, journal, async_add_entities)
    entry.async_on_unload(projection.close)
    projection.request()


class RunningSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_state_class = None

    def __init__(self, journal_id, runner, key):
        self.identifier = f"{journal_id}:{runner['id']}"
        self._attr_unique_id = f"{self.identifier}:{key}"
        self._attr_translation_key = key
        self._attr_device_class = SensorDeviceClass.DATE if key == "last_activity_date" else SensorDeviceClass.DISTANCE
        self._attr_native_unit_of_measurement = None if key == "last_activity_date" else UnitOfLength.METERS
        self._attr_native_value = None
        self.runner_name = runner["name"]
        self._set_device()

    def _set_device(self):
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, self.identifier)}, name=self.runner_name, manufacturer="Running Log")

    @callback
    def update_from_journal(self, name, value, *, publish):
        if name != self.runner_name:
            self.runner_name = name
            self._set_device()
        if self._attr_native_value != value:
            old_value = self._attr_native_value
            self._attr_native_value = value
            if publish and getattr(self, "hass", None) is not None and self.entity_id is not None:
                try:
                    self.async_write_ha_state()
                except Exception:
                    self._attr_native_value = old_value
                    raise
