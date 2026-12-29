import asyncio
from copy import deepcopy
from datetime import date
import errno
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import prepare_save_json
from homeassistant.helpers.storage import Store
from homeassistant.util import file as ha_file

from custom_components.running_log.application import Journal, Problem
from custom_components.running_log.domain import runner_fields
from custom_components.running_log.repository import JournalStore, StorageFault, new_snapshot


class StoreCommitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.hass = HomeAssistant(self.temp.name)
        self.repo = JournalStore(self.hass)
        self.runner = str(uuid4())
        self.initial = new_snapshot({"id": self.runner, "revision": "1", **runner_fields({"name": "Synthetic Runner"})})
        await self.repo.write(None, self.initial)
        self.journal = Journal(self.repo, await self.repo.load(), lambda: date(2027, 1, 15))
        self.notifications = []
        self.journal.listen(self.notifications.append)
        self.actor = str(uuid4())
        self.record = {"runner_id": self.runner, "date": "2027-01-01", "distance": "2.500", "unit": "mi"}

    async def save(self, request, **extra):
        return await self.journal.mutate(self.actor, "activity/create", {"request_id": request, "activity": self.record, **extra})

    async def test_store_swallowed_write_error_does_not_ack_or_publish(self):
        self.assertIsInstance(self.repo.store, Store)
        attempted = []

        def fail_replace(src, dst):
            attempted.append(Path(dst).name)
            raise OSError(errno.ENOSPC, "synthetic disk full")

        request = str(uuid4())
        with patch.object(ha_file.os, "rename", fail_replace), self.assertLogs("homeassistant", level="ERROR"):
            with self.assertRaisesRegex(StorageFault, "save_failed"):
                await self.save(request)
        self.assertEqual(attempted, [self.repo.path.name])
        self.assertEqual(self.journal.snapshot, self.initial)
        self.assertEqual(self.notifications, [])
        self.assertEqual(await JournalStore(HomeAssistant(self.temp.name)).load(), self.initial)
        self.assertFalse((await self.save(request))["replayed"])
        self.assertEqual(len(self.notifications), 1)

    async def test_oversized_candidate_cannot_replace_last_readable_store(self):
        original = self.repo.path.read_bytes()
        request = str(uuid4())
        with (patch("custom_components.running_log.repository.MAX_BYTES", len(original)),
              patch.object(self.repo.store, "async_save", wraps=self.repo.store.async_save) as save):
            with self.assertRaisesRegex(StorageFault, "capacity"):
                await self.save(request)
            save.assert_not_awaited()
            self.assertEqual(await JournalStore(HomeAssistant(self.temp.name)).load(), self.initial)
        self.assertEqual(self.repo.path.read_bytes(), original)
        self.assertEqual(self.journal.snapshot, self.initial)
        self.assertFalse(self.repo.fenced)
        self.assertFalse(self.notifications)
        self.assertFalse((await self.save(request))["replayed"])
        recorded = self.repo.path.read_bytes()
        envelope = {"version": 1, "minor_version": 1, "key": self.repo.path.name, "data": self.journal.snapshot}
        self.assertEqual(prepare_save_json(envelope), ("wb", recorded))

    async def test_failure_after_actual_replacement_fences_until_fresh_read(self):
        real_fsync = os.fsync
        saw_replacement = False

        def fail_verify(fd):
            nonlocal saw_replacement
            # Inject a late sync failure after the real HA writer replaced the file.
            disk = json.loads(self.repo.path.read_bytes())["data"]
            if disk["data_revision"] == "1":
                saw_replacement = True
                raise OSError(errno.EIO, "synthetic sync failure")
            return real_fsync(fd)

        request = str(uuid4())
        with patch("custom_components.running_log.repository.os.fsync", fail_verify):
            with self.assertRaisesRegex(StorageFault, "commit_unknown"):
                await self.save(request)
        self.assertTrue(saw_replacement)
        self.assertEqual(self.journal.snapshot, self.initial)
        self.assertEqual(self.notifications, [])
        for key in (request, str(uuid4())):
            with self.assertRaisesRegex(StorageFault, "commit_unknown"):
                await self.save(key)
        new_repo = JournalStore(HomeAssistant(self.temp.name))
        restarted = Journal(new_repo, await new_repo.load(), lambda: date(2027, 1, 15))
        receipt = restarted.status(self.actor, "activity/create", request)
        self.assertEqual(receipt["data_revision"], "1")
        self.assertTrue((await restarted.mutate(self.actor, "activity/create", {"request_id": request, "activity": self.record}))["replayed"])
        [row] = restarted.snapshot["activities"].values()
        self.assertEqual((row["distance"], row["distance_um"], row["date"]), ("2.500", "4023360000", "2027-01-01"))

    async def test_replay_conflict_two_overlapping_writes_and_restart(self):
        key = str(uuid4())
        first, second = await asyncio.gather(self.save(key), self.save(str(uuid4())))
        self.assertNotEqual(first["activity_id"], second["activity_id"])
        self.assertEqual([e["data_revision"] for e in self.notifications], ["1", "2"])
        other_hass = HomeAssistant(self.temp.name)
        repo = JournalStore(other_hass)
        loaded = Journal(repo, await repo.load(), lambda: date(2027, 1, 15))
        self.assertEqual(loaded.snapshot, self.journal.snapshot)
        with self.assertRaisesRegex(Problem, "request_id_reused"):
            await loaded.mutate(self.actor, "activity/create", {"request_id": key, "activity": {**self.record, "distance": "4"}})
        self.assertTrue((await loaded.mutate(self.actor, "activity/create", {"request_id": key, "activity": self.record}))["replayed"])
        outcomes = await asyncio.gather(*(loaded.mutate(self.actor, "activity/update", {
            "request_id": str(uuid4()), "activity_id": first["activity_id"], "expected_revision": "1", "activity": {**self.record, "distance": val},
        }) for val in ("3", "4")), return_exceptions=True)
        self.assertEqual(sum(isinstance(x, dict) for x in outcomes), 1)
        self.assertEqual([x.code for x in outcomes if isinstance(x, Problem)], ["conflict"])

    async def test_missing_corrupt_and_newer_schema_do_not_reseed(self):
        original = self.repo.path.read_bytes()
        for raw, code in ((b"{", "invalid_journal"), (original.replace(b'"schema_version": 2', b'"schema_version": 3'), "unsupported_schema")):
            self.repo.path.write_bytes(raw)
            with self.assertRaisesRegex(StorageFault, code):
                await JournalStore(HomeAssistant(self.temp.name)).load()
            self.assertEqual(self.repo.path.read_bytes(), raw)
        self.repo.path.unlink()
        self.assertIsNone(await JournalStore(HomeAssistant(self.temp.name)).load())

    async def test_restored_content_requires_exact_canonical_distance(self):
        await self.save(str(uuid4()))
        document = json.loads(self.repo.path.read_bytes())
        [row] = document["data"]["activities"].values()
        row["distance_um"] = "4023360001"
        self.repo.path.write_text(json.dumps(document))
        with self.assertRaisesRegex(StorageFault, "invalid_journal"):
            await JournalStore(HomeAssistant(self.temp.name)).load()

    async def test_corrupt_settings_receipts_and_associations_are_rejected_in_place(self):
        await self.save(str(uuid4()))
        for family, settings in [
            ("categories", {"name": "Synthetic category"}),
            ("presets", {"name": "Synthetic preset", "sport": "track", "distance": "800", "unit": "m"}),
            ("saved_ranges", {"name": "Synthetic period", "start": "2027-01-01", "end": "2027-02-01"}),
        ]:
            await self.journal.mutate(self.actor, "settings/mutate", {"request_id": str(uuid4()), "family": family, "settings": settings}, admin=True)
        envelope = json.loads(self.repo.path.read_bytes())
        for family, field, invalid in [
            ("categories", "archived", "true"), ("presets", "distance", "0"),
            ("saved_ranges", "start", "2027-03-01"), ("saved_ranges", "runner_id", str(uuid4())),
            ("receipts", "fingerprint", "invalid"), ("receipts", "result", {}),
            ("associations", self.runner, "not-an-ha-user-id"), ("associations", str(uuid4()), uuid4().hex),
        ]:
            with self.subTest(family=family, field=field):
                copy = deepcopy(envelope)
                records = copy["data"][family]
                row = records if family == "associations" else next(iter(records.values()))
                row[field] = invalid
                self.repo.path.write_text(raw := json.dumps(copy))
                with self.assertRaisesRegex(StorageFault, "invalid_journal"):
                    await JournalStore(HomeAssistant(self.temp.name)).load()
                self.assertEqual(self.repo.path.read_text(), raw)

    async def test_disconnect_does_not_cancel_an_admitted_commit(self):
        started, finish = asyncio.Event(), asyncio.Event()
        real_write = self.repo.write

        async def gated(*args):
            started.set()
            await finish.wait()
            await real_write(*args)

        request = str(uuid4())
        with patch.object(self.repo, "write", gated):
            caller = asyncio.create_task(self.save(request))
            await started.wait()
            caller.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await caller
            self.assertFalse(self.journal.snapshot["activities"])
            self.assertFalse(self.notifications)
            finish.set()
            await asyncio.gather(*self.journal.tasks)
        self.assertEqual(len(self.notifications), 1)
        self.assertTrue((await self.save(request))["replayed"])
        self.assertEqual(len(self.journal.snapshot["activities"]), 1)
