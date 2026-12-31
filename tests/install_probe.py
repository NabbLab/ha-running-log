"""Use HA's loader on a fixture ZIP or its Marketplace source archive format."""
import asyncio
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import network_guard  # noqa: F401
from homeassistant import config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType


async def main(config):
    hass = HomeAssistant(config)
    loader.async_setup(hass)
    discovered = await loader.async_get_custom_components(hass)
    assert set(discovered) == {"running_log"}
    integration = await loader.async_get_integration(hass, "running_log")
    assert integration.manifest["config_flow"]
    assert integration.manifest["version"] == "0.2.8"
    component = await integration.async_get_component()
    assert Path(component.__file__).resolve().is_relative_to(Path(config)), component.__file__
    asset = Path(component.__file__).with_name("static") / "running-log.js"
    assert asset.is_file() and component.RESOURCE == "/running_log/ui/running-log.js"
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    form = await hass.config_entries.flow.async_init("running_log", context={"source": "user"})
    assert form["type"] == FlowResultType.FORM and form["step_id"] == "user"
    print("HA discovered the extracted integration and opened its configuration flow")


with TemporaryDirectory() as directory:
    domain = "custom_components/running_log"
    if len(sys.argv) == 2:
        from homeassistant.components.marketplace.repositories.base import RepositoryArchive

        archive = RepositoryArchive(Path(sys.argv[1]).read_bytes())
        metadata = json.loads(archive.read("hacs.json"))
        assert metadata == {"name": "Running Log", "homeassistant": "2026.12.4"}
        archive.extract_directory(domain, str(Path(directory) / domain))
        expected = {p.relative_to(domain) for p in Path(domain).rglob("*") if p.is_file()}
        extracted = Path(directory) / domain
        assert {p.relative_to(extracted) for p in extracted.rglob("*") if p.is_file()} == expected
        assert all((extracted / name).read_bytes() == (Path(domain) / name).read_bytes() for name in expected)
        print(f"HA Marketplace source archive extractor matched all {len(expected)} runtime files")
    else:
        version = json.loads(Path(f"{domain}/manifest.json").read_text())["version"]
        with ZipFile(f".run/artifacts/running-log-{version}-fixture.zip") as archive:
            for member in archive.namelist():
                assert (Path(directory) / member).resolve().is_relative_to(Path(directory))
            archive.extractall(directory)
    asyncio.run(main(directory))
