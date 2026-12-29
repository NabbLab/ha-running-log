"""Exercise the accepted v1 bytes in a separate process, then upgrade and reread.

Run via make upgrade-check; this script never touches other configuration.
"""
import asyncio
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

import network_guard  # noqa: F401

ROOT = Path.cwd()
WORK = Path(sys.argv[2]).resolve()
assert WORK.is_relative_to(ROOT / '.run' / 'tmp')
OLD_SHA = '4d06bc31a5424a79cb25f196dea47a4bcad43435915f1424179aa870622cba56'

if sys.argv[1] == 'prepare':
    path = Path(sys.argv[3])
    assert path.is_file(), 'Supply the retained v1 fixture archive with LEGACY_ZIP'
    assert sha256(path.read_bytes()).hexdigest() == OLD_SHA
    with ZipFile(path) as bundle:
        for name in bundle.namelist():
            parts = Path(name).parts
            assert parts[:2] == ('custom_components', 'running_log') and '..' not in parts
            bundle.extract(name, WORK / 'old')
    (WORK / 'config').mkdir()
else:
    from homeassistant.core import HomeAssistant
    from custom_components.running_log.repository import JournalStore

    async def run():
        config = WORK / 'config'
        old = await JournalStore(HomeAssistant(str(config))).load()
        assert old['schema_version'] == 1 and len(old['receipts']) == 3
        assert old['categories'] and old['presets']
        repo = JournalStore(HomeAssistant(str(config)))
        candidate = await repo.upgrade(old)
        actual = await JournalStore(HomeAssistant(str(config))).load()
        assert actual == candidate
        assert actual['schema_version'] == 2 and actual['commit_id'] != old['commit_id']
        assert actual['associations'] == {}
        assert {k: v for k, v in actual.items() if k not in {'associations', 'commit_id', 'schema_version'}} == {
            k: v for k, v in old.items() if k not in {'commit_id', 'schema_version'}}
        assert await repo.upgrade(actual) is actual
        print('Accepted 0.1.0 journal → current schema matched every existing row, revision and receipt')

    asyncio.run(run())
