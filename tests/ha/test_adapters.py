"""Real HA flow/command/action registries with a synthetic transport boundary."""
import asyncio
from datetime import date
from decimal import Decimal
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from homeassistant import auth, config_entries
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry

from custom_components.running_log import DOMAIN, RESOURCE, async_setup, async_setup_entry, async_unload_entry, state
from custom_components.running_log.config_flow import RunnerOptions, RunningLogConfigFlow
from custom_components.running_log.sensor import async_setup_entry as setup_sensors, project


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hass = HomeAssistant(tmp.name)
        self.hass.config_entries = config_entries.ConfigEntries(self.hass, {})
        device_registry.async_setup(self.hass)
        await device_registry.async_load(self.hass)
        self.hass.auth = await auth.auth_manager_from_config(self.hass, [], [])
        self.admin = await self.hass.auth.async_create_user("Synthetic Admin", group_ids=[GROUP_ID_ADMIN])
        self.member = await self.hass.auth.async_create_user("Synthetic Member", group_ids=[GROUP_ID_USER])
        self.flow = RunningLogConfigFlow()
        self.flow.hass = self.hass
        self.flow.context = {"source": "user"}
        self.flow.flow_id = "synthetic-flow"
        self.flow.handler = DOMAIN
        self.assertEqual((await self.flow.async_step_user())["type"], FlowResultType.FORM)
        result = await self.flow.async_step_user({"name": "Synthetic Runner"})
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        self.assertTrue(await async_setup(self.hass, {}))
        self.hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())
        self.entry = SimpleNamespace(data=result["data"], entry_id="synthetic-entry", async_on_unload=self.addCleanup)
        self.sensors = []
        self.hass.config_entries = SimpleNamespace(
            async_forward_entry_setups=lambda entry, _: setup_sensors(self.hass, entry, self.sensors.extend),
            async_unload_platforms=AsyncMock(return_value=True),
        )
        self.assertTrue(await async_setup_entry(self.hass, self.entry))
        paths = self.hass.http.async_register_static_paths.call_args.args[0]
        self.assertIn(RESOURCE, {path.url_path for path in paths})
        self.journal = state(self.hass).journal
        self.day = date(2027, 1, 1)
        self.journal.today_now = lambda: self.day
        self.journal.roll()
        await self.hass.async_block_till_done()
        self.runner = next(iter(self.journal.snapshot["runners"]))
        self.record = {"runner_id": self.runner, "date": "2027-01-01", "distance": "2.500", "unit": "mi"}
        self.addAsyncCleanup(self.hass.async_block_till_done)
        self.addAsyncCleanup(async_unload_entry, self.hass, self.entry)

    def connection(self, user):
        return SimpleNamespace(user=user, subscriptions={}, send_result=Mock(), send_error=Mock(), send_event=Mock())

    async def ws(self, connection, op, body=None, *, msg_id=1, epoch=None):
        cmd = f"running_log/{op}"
        handle, schema = self.hass.data[websocket_api.DOMAIN][cmd]
        payload = {"id": msg_id, "type": cmd, "api_version": 1, "body": body or {}}
        if epoch is not None:
            payload["stream_epoch"] = epoch
        handle(self.hass, connection, schema(payload))
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def native(self, name, user_id, body):
        if name != "get_write_context":
            body = {"stream_epoch": self.journal.epoch, **body}
        return await self.hass.services.async_call(
            DOMAIN, name, body, blocking=True, return_response=True, context=Context(user_id=user_id))

    async def test_auth_registered_ws_and_native_actions_share_records(self):
        member, admin, anonymous = [self.connection(user) for user in (self.member, self.admin, None)]
        await self.ws(anonymous, "bootstrap")
        self.assertEqual(anonymous.send_error.call_args.args[1], "unauthorized")
        await self.ws(member, "bootstrap")
        initial = member.send_result.call_args.args[1]
        self.assertFalse(initial["admin"])
        self.assertNotIn(self.member.id, str(initial))
        epoch = initial["stream_epoch"]
        self.assertEqual((await self.native("get_write_context", self.member.id, {}))["stream_epoch"], epoch)
        with self.assertRaises(Unauthorized):
            await self.native("get_write_context", None, {})
        await self.ws(member, "subscribe", msg_id=9)
        payload = {"request_id": str(uuid4()), "family": "runners", "settings": {"name": "Second Synthetic Runner"}}
        await self.ws(member, "settings/mutate", payload, epoch=epoch)
        self.assertEqual(member.send_error.call_args.args[1], "unauthorized")
        await self.ws(admin, "settings/mutate", payload, epoch=epoch)
        second = admin.send_result.call_args.args[1]["id"]
        self.assertEqual(len(self.sensors), 12)
        body = {"request_id": str(uuid4()), "activity": self.record}
        with self.assertRaises(Unauthorized):
            await self.native("add_activity", None, body)
        with self.assertRaises(Unauthorized):
            await self.native("add_activity", str(uuid4()), body)
        with self.assertRaisesRegex(ServiceValidationError, "restarted"):
            await self.native("add_activity", self.member.id, {**body, "stream_epoch": "before-restart"})
        result = await self.native("add_activity", self.member.id, body)
        self.assertEqual(member.send_event.call_args.args[1]["data_revision"], result["data_revision"])
        await self.ws(member, "activity/create", body, epoch=epoch)
        self.assertTrue(member.send_result.call_args.args[1]["replayed"])
        await self.ws(member, "history", {"runner_id": second})
        self.assertEqual(member.send_result.call_args.args[1]["rows"], [])
        await self.ws(member, "activity/get", {"activity_id": result["activity_id"]})
        self.assertEqual(member.send_result.call_args.args[1]["activity"]["distance"], "2.500")
        await self.ws(member, "activity/create", {**body, "request_id": str(uuid4())}, epoch="old-stream")
        self.assertEqual(member.send_error.call_args.args[1], "stale_session")
        update = {"request_id": str(uuid4()), "activity_id": result["activity_id"], "expected_revision": "1",
                  "activity": {**self.record, "distance": "1600", "unit": "m"}}
        updated = await self.native("update_activity", self.member.id, update)
        self.assertEqual(updated["row_revision"], "2")
        await self.native("delete_activity", self.member.id, {"request_id": str(uuid4()),
                          "activity_id": result["activity_id"], "expected_revision": "2"})
        self.assertFalse(self.journal.snapshot["activities"])
        member.subscriptions[9]()
        self.assertFalse(member.subscriptions)

    async def test_real_sensor_objects_units_rollover_and_stable_rename(self):
        sensors = {s.translation_key: s for s in self.sensors}
        self.assertEqual(len(sensors), 6)
        self.assertIsNone(sensors["last_activity_date"].native_value)
        self.assertEqual(sensors["distance_today"].native_value, 0)
        await self.native("add_activity", self.member.id, {"request_id": str(uuid4()), "activity": self.record})
        await self.hass.async_block_till_done()
        self.assertEqual(sensors["distance_today"].native_value, Decimal("4023.36"))
        self.assertEqual(sensors["last_activity_date"].native_value, self.day)
        ids = [s.unique_id for s in self.sensors]
        self.day = date(2027, 1, 4)
        self.journal.roll()
        await self.hass.async_block_till_done()
        self.assertEqual(sensors["distance_today"].native_value, 0)
        self.assertEqual(sensors["distance_this_week"].native_value, 0)
        self.assertEqual(sensors["distance_this_year"].native_value, Decimal("4023.36"))
        admin = self.connection(self.admin)
        await self.ws(admin, "settings/mutate", {"request_id": str(uuid4()), "family": "runners", "id": self.runner,
                      "expected_revision": "1", "settings": {"name": "Renamed Synthetic Runner", "archived": True}}, epoch=self.journal.epoch)
        self.assertEqual([s.unique_id for s in self.sensors], ids)
        self.assertEqual(sensors["distance_today"].runner_name, "Renamed Synthetic Runner")
        self.assertTrue(self.journal.snapshot["runners"][self.runner]["archived"])
        self.assertEqual(sensors["last_activity_date"].native_value, date(2027, 1, 1))

    async def test_held_sensor_projection_never_publishes_old_or_unloaded_state(self):
        projection = self.journal.sensor_projection
        dispatch = self.hass.async_add_executor_job
        started, finish = asyncio.Event(), asyncio.Event()

        async def held(fn, *args):
            result = await dispatch(fn, *args)
            if fn is project and not started.is_set():
                started.set()
                await finish.wait()
            return result

        with (patch.object(self.hass, "async_add_executor_job", held),
              patch.object(projection, "publish", wraps=projection.publish) as publish):
            try:
                first = await self.native("add_activity", self.member.id, {"request_id": str(uuid4()), "activity": self.record})
                await asyncio.wait_for(started.wait(), 3)
                second = await self.native("add_activity", self.member.id, {"request_id": str(uuid4()), "activity": self.record})
                self.assertNotEqual(first["data_revision"], second["data_revision"])
                publish.assert_not_called()
                finish.set()
                await self.hass.async_block_till_done()
                publish.assert_called_once()
                self.assertEqual(publish.call_args.args[0]["data_revision"], second["data_revision"])
                publish.reset_mock()
                started.clear()
                finish.clear()
                self.day = date(2027, 1, 2)
                self.journal.roll()
                await asyncio.wait_for(started.wait(), 3)
                self.assertTrue(await async_unload_entry(self.hass, self.entry))
                finish.set()
                await self.hass.async_block_till_done()
                publish.assert_not_called()
            finally:
                finish.set()

    async def test_failed_sensor_publish_does_not_change_write_ack_and_can_recover(self):
        projection = self.journal.sensor_projection
        sensor = next(sensor for sensor in self.sensors if sensor.translation_key == "distance_today")
        sensor.hass = self.hass
        sensor.entity_id = "sensor.synthetic_distance_today"
        with (patch.object(sensor, "async_write_ha_state", side_effect=RuntimeError) as bad,
              self.assertLogs("custom_components.running_log.sensor", level="WARNING")):
            receipt = await self.native("add_activity", self.member.id, {"request_id": str(uuid4()), "activity": self.record})
            await self.hass.async_block_till_done()
            bad.assert_called_once()
        self.assertEqual(sensor.native_value, 0)
        self.assertIsNotNone(projection.retry)
        self.assertIn(receipt["activity_id"], self.journal.snapshot["activities"])
        with patch.object(sensor, "async_write_ha_state") as recovered:
            projection.request()  # same public invalidation path as the retry timer
            await self.hass.async_block_till_done()
            recovered.assert_called_once()
        self.assertEqual(sensor.native_value, Decimal("4023.36"))

    async def test_flat_race_day_history_and_scoped_suggestions(self):
        category = next(row["id"] for row in self.journal.snapshot["categories"].values() if row["name"] == "Warm-up")
        for distance, details in [("800", {"category_id": category, "shoes": "Synthetic Trainers"}),
                                  ("1600", {"activity_type": "race", "sport": "track", "duration_cs": 17324}),
                                  ("800", {})]:
            await self.native("add_activity", self.member.id, {"request_id": str(uuid4()),
                              "activity": {**self.record, "distance": distance, "unit": "m", **details}})
        total = await self.journal.query("report", {"runner_id": self.runner})
        self.assertEqual(total["totals"]["today"]["distance_um"], "3200000000")
        first = await self.journal.query("history", {"runner_id": self.runner, "page_size": 1})
        second = await self.journal.query("history", {"runner_id": self.runner, "cursor": first["next_cursor"]})
        self.assertEqual(first["day_totals"], second["day_totals"])
        self.assertEqual(len(first["rows"] + second["rows"]), 3)
        [race] = [row for row in first["rows"] + second["rows"] if row["activity_type"] == "race"]
        self.assertEqual((race["distance"], race["duration_cs"]), ("1600", 17324))
        self.assertIsNotNone(race["pace"])
        suggestions = await self.journal.query("suggestions", {"runner_id": self.runner, "field": "shoes", "search": "train"})
        self.assertEqual(suggestions["values"], ["Synthetic Trainers"])

    async def test_options_selector_mapping_and_reload_use_one_actor(self):
        system = await self.hass.auth.async_create_system_user("Synthetic System")
        flow = RunnerOptions()
        flow.hass = self.hass
        flow.handler = self.entry.entry_id
        flow.flow_id = "synthetic-options"
        first = await flow.async_step_init()
        self.assertEqual(first["step_id"], "init")
        choice = await flow.async_step_init(first["data_schema"]({"runner": self.runner}))
        selector = next(iter(choice["data_schema"].schema.values()))
        picks = {item["value"] for item in selector.config["options"]}
        self.assertEqual(picks, {"none", self.admin.id, self.member.id})
        self.assertNotIn(system.id, picks)
        old_conn, admin_conn = self.connection(self.member), self.connection(self.admin)
        await self.ws(old_conn, "subscribe", msg_id=9)
        result = await flow.async_step_account(choice["data_schema"]({"account": self.member.id}))
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        self.assertEqual(result["data"], {})
        await self.ws(old_conn, "bootstrap")
        response = old_conn.send_result.call_args.args[1]
        self.assertEqual(response["preferred_runner_id"], self.runner)
        self.assertNotIn(self.member.id, str(response))
        self.assertNotIn(self.admin.id, str(response))
        await self.ws(admin_conn, "bootstrap")
        self.assertIsNone(admin_conn.send_result.call_args.args[1]["preferred_runner_id"])
        body = {"activity": self.record, "request_id": str(uuid4())}
        await self.ws(old_conn, "activity/create", body, epoch=self.journal.epoch)
        receipt = old_conn.send_result.call_args.args[1]
        self.assertEqual(receipt["stream_epoch"], self.journal.epoch)
        self.assertTrue(await async_unload_entry(self.hass, self.entry))
        self.assertEqual(old_conn.send_event.call_args.args[1]["kind"], "unavailable")
        self.assertTrue(await async_setup_entry(self.hass, self.entry))
        new = state(self.hass).journal
        self.assertNotEqual(new.epoch, self.journal.epoch)
        self.assertEqual(new.snapshot, self.journal.snapshot)
        await self.ws(old_conn, "subscribe", msg_id=10)
        self.assertEqual(old_conn.send_event.call_args.args[1]["stream_epoch"], new.epoch)
        await self.ws(old_conn, "activity/create", body, epoch=self.journal.epoch)
        self.assertEqual(old_conn.send_error.call_args.args[1], "stale_session")
        await self.ws(old_conn, "mutation_status", {"request_id": body["request_id"], "operation": "activity/create"})
        status = old_conn.send_result.call_args.args[1]
        self.assertEqual(status["stream_epoch"], new.epoch)
        self.assertEqual(status["receipt"]["activity_id"], receipt["activity_id"])
        self.assertEqual((await flow.async_step_account())["reason"], "stale")

    async def test_filtered_reports_and_cursor_are_wired_to_ws(self):
        member, admin = self.connection(self.member), self.connection(self.admin)
        epoch = self.journal.epoch
        await self.ws(admin, "settings/mutate", {"request_id": str(uuid4()), "family": "saved_ranges", "settings": {
            "name": "Synthetic January", "start": "2027-01-01", "end": "2027-01-31", "runner_id": self.runner}}, epoch=epoch)
        saved = admin.send_result.call_args.args[1]["id"]
        for seconds in (30_000, 23_399, None):
            await self.native("add_activity", self.member.id, {"request_id": str(uuid4()), "activity": {
                **self.record, "activity_type": "race", "sport": "track", "duration_cs": seconds, "environment": "indoor"}})
        filtered = {"runner_id": self.runner, "period": "saved", "range_id": saved, "filters": {"environments": ["indoor"]}}
        await self.ws(member, "analytics", {**filtered, "granularity": "day"})
        analytics = member.send_result.call_args.args[1]
        self.assertEqual((analytics["count"], analytics["timed_count"], analytics["duration_cs"], len(analytics["buckets"])), (3, 2, 53_399, 1))
        await self.ws(member, "races", {**filtered, "page_size": 1})
        cursor = member.send_result.call_args.args[1]["next_cursor"]
        self.assertTrue(cursor)
        await self.ws(member, "races", {**filtered, "sort": "time", "cursor": cursor})
        self.assertEqual(member.send_error.call_args.args[1], "stale_cursor")
        await self.ws(member, "records", filtered)
        self.assertEqual([r["duration_cs"] for r in member.send_result.call_args.args[1]["rows"]], [23_399])
