"""Synthetic two-runner scale benchmark; actual HA Store, no network or cache warmup."""
import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID

import network_guard  # noqa: F401
from homeassistant.core import HomeAssistant
from custom_components.running_log.application import Journal
from custom_components.running_log.config_flow import seed
from custom_components.running_log.domain import activity_fields, runner_fields
from custom_components.running_log.repository import JournalStore


async def main(config):
    today = date(2027, 1, 15)
    n = 30_000
    candidate = seed('Synthetic Scale A')
    first = next(iter(candidate['runners']))
    second = str(UUID(int=100_001))
    candidate['runners'][second] = {'id': second, 'revision': '1', **runner_fields({'name': 'Synthetic Scale B'})}
    candidate['data_revision'] = str(n)
    stamp = datetime(2027, 1, 15, tzinfo=UTC).isoformat()
    for index in range(n):
        key = str(UUID(int=index + 1))
        runner = (first, second)[index % 2]
        activity = {'runner_id': runner, 'date': (today - timedelta(days=(index // 2) % 1460)).isoformat(),
                    'distance': '1.000', 'unit': 'km'}
        if index % 9 == 0:
            activity.update({'activity_type': 'race', 'sport': ('track', 'cross_country', 'recreational')[(index // 18) % 3],
                             'duration_cs': 20_000 + index % 500, 'environment': 'outdoor'})
        row = {**activity_fields(activity, today), 'id': key, 'source': 'manual', 'revision': '1',
               'created_at': stamp, 'updated_at': stamp, 'external_source': None, 'external_id': None}
        candidate['activities'][key] = row
        actor = ('synthetic-A', 'synthetic-B')[index % 2]
        candidate['receipts'][f'{actor}:activity/create:{key}'] = {
            'fingerprint': f'{index:064x}', 'result': {'activity_id': key, 'row_revision': '1', 'data_revision': str(index + 1)}}
    repo = JournalStore(HomeAssistant(config))
    start = perf_counter()
    await repo.write(None, candidate)
    setup_write = perf_counter() - start
    load_start = perf_counter()
    reopened = JournalStore(HomeAssistant(config))
    journal = Journal(reopened, await reopened.load(), lambda: today)
    loaded = perf_counter() - load_start
    assert journal.snapshot == candidate
    print(f'{n:,} activities / {n:,} receipts / 2 runners: {Path(repo.path).stat().st_size:,} bytes; '
          f'initial verified write {setup_write:.3f}s; fresh Store validation/load {loaded:.3f}s')
    results = {}
    for op, parameters in [
        ('analytics', {'period': 'all_time'}), ('analytics', {'period': 'last_year', 'granularity': 'day'}),
        ('comparison', {}), ('history', {}), ('races', {}), ('records', {}),
    ]:
        query_start = perf_counter()
        query = await journal.query(op, {'runner_id': first, **parameters})
        elapsed = perf_counter() - query_start
        print(f'uncached {op} {parameters}: {elapsed * 1000:.2f} ms')
        results[op, bool(parameters.get('granularity'))] = query
    assert results['analytics', False]['distance']['distance_um'] == '15000000000000'
    assert len(results['analytics', True]['buckets']) == 365
    assert len(results['history', False]['rows']) == 30 and results['history', False]['next_cursor']
    assert len(results['races', False]['rows']) == 30 and len(results['records', False]['rows']) == 3
    write_start = perf_counter()
    await journal.mutate('synthetic-B', 'activity/create', {'request_id': str(UUID(int=n + 1)), 'activity': activity})
    print(f'one additional verified write {perf_counter() - write_start:.3f}s')
    assert len(journal.snapshot['activities']) == len(journal.snapshot['receipts']) == n + 1


with TemporaryDirectory() as directory:
    asyncio.run(main(directory))
