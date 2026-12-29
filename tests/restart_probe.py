"""Write and read the same real Store from two independent fixture processes."""
import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys

import network_guard  # noqa: F401
from homeassistant.core import HomeAssistant
from custom_components.running_log.application import Journal
from custom_components.running_log.config_flow import seed
from custom_components.running_log.repository import JournalStore

REQUEST = "00000000-0000-4000-8000-000000000001"
DAY = date(2027, 1, 15)


async def probe(mode, config):
    assert config.is_relative_to(Path.cwd() / ".run" / "tmp") and config.is_dir()
    repo = JournalStore(HomeAssistant(str(config)))
    if mode == "write":
        assert await repo.load() is None
        await repo.write(None, seed("Synthetic Runner"))
    journal = Journal(repo, await repo.load(), lambda: DAY)
    runner = next(iter(journal.snapshot["runners"]))
    inputs = [("1.000", "mi"), ("1600", "m"), ("5", "km")]
    body = {"request_id": REQUEST, "activity": {"runner_id": runner, "date": "2027-01-01", "distance": "1.000", "unit": "mi"}}
    if mode == "write":
        for idx, (distance, unit) in enumerate(inputs, 1):
            save = {"request_id": REQUEST[:-1] + str(idx), "activity": {**body["activity"], "distance": distance, "unit": unit}}
            assert not (await journal.mutate("synthetic-actor", "activity/create", save))["replayed"]
    elif mode == "read":
        rows = list(journal.snapshot["activities"].values())
        assert sorted((row["distance"], row["unit"]) for row in rows) == sorted(inputs)
        assert sum(int(row["distance_um"]) for row in rows) == 8_209_344_000
        assert Decimal(8_209_344_000) / 1_000_000 == Decimal("8209.344")
        assert {row["date"] for row in rows} == {"2027-01-01"}
        assert journal.snapshot["data_revision"] == "3"
        assert journal.status("synthetic-actor", "activity/create", REQUEST)["data_revision"] == "1"
        assert (await journal.mutate("synthetic-actor", "activity/create", body))["replayed"]
    else:
        raise AssertionError(mode)
    print(f"Independent HA Store {mode} process passed")


asyncio.run(probe(sys.argv[1], Path(sys.argv[2]).resolve()))
