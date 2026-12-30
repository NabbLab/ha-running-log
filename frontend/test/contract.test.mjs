import assert from 'node:assert/strict';
import test from 'node:test';

// Use the exact shipped bytes, with a minimal DOM boundary for registration.
const elements = new Map();
globalThis.HTMLElement = class {};
globalThis.customElements = { get: (tag) => elements.get(tag), define: (tag, cls) => elements.set(tag, cls) };
globalThis.document = { createElement: (tag) => ({ tag }) };
const url = new URL('../../custom_components/running_log/static/running-log.js', import.meta.url);
const { chooseRunner, confirmedReceipt, durationCs, newRequestId } = await import(url.href);

test('published Community dashboard hooks and editable normal cards', async () => {
  const tag = 'll-strategy-dashboard-running-log';
  const strategy = customElements.get(tag);
  assert.equal(strategy.configRequired, true);
  assert.equal(strategy.getConfigElement().tag, 'running-log-card-editor');
  assert.deepEqual(strategy.getCreateSuggestions(), { title: 'Running Log', icon: 'mdi:run' });
  assert.equal(globalThis.customStrategies[0].strategyType, 'dashboard');
  assert.equal(globalThis.customStrategies[0].type, 'running-log');
  const runners = ['00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000002'];
  for (const config of [{}, ...runners.map(runner_id => ({ runner_id }))]) {
    const { views } = await strategy.generate(config);
    const reports = views.find(view => view.path === 'reports');
    assert.deepEqual(reports.sections.flatMap(section => section.cards.map(card => card.type)), [
      'custom:running-log-details', 'custom:running-log-trends',
      'custom:running-log-cumulative', 'custom:running-log-comparison',
    ]);
    const settings = views.find(view => view.path === 'settings');
    assert.equal(settings?.title, 'Settings');
    assert.deepEqual(settings.sections, [{ type: 'grid', cards: [{ type: 'custom:running-log-settings' }] }]);
    const cards = views.flatMap(v => v.sections.flatMap(s => s.cards));
    assert.equal(cards.length, 10);
    assert.equal(cards.filter(card => card.type === 'custom:running-log-settings').length, 1);
    for (const card of cards) {
      if (!config.runner_id || card.type === 'custom:running-log-settings') {
        assert.equal(Object.hasOwn(card, 'runner_id'), false);
      } else {
        assert.equal(card.runner_id, config.runner_id);
      }
      const type = card.type.replace('custom:', '');
      assert.equal(customElements.get(type).getConfigElement().tag, 'running-log-card-editor');
      assert.ok(globalThis.customCards.some(c => c.type === type));
    }
  }
});

test('each generated Sections view has one native Home shortcut to the HA root', async () => {
  const strategy = customElements.get('ll-strategy-dashboard-running-log');
  for (const config of [{}, { runner_id: '00000000-0000-4000-8000-000000000001' }]) {
    const { views } = await strategy.generate(config);
    assert.deepEqual(views.map(view => [view.path, view.type]), [
      ['overview', 'sections'], ['history', 'sections'], ['reports', 'sections'], ['races', 'sections'],
      ['settings', 'sections'],
    ]);
    for (const view of views) {
      assert.deepEqual(view.badges, [{
        type: 'shortcut', text: 'Home', icon: 'mdi:home',
        tap_action: { action: 'navigate', navigation_path: '/' },
      }], view.path);
    }
    assert.equal(new Set(views.map(view => view.badges[0])).size, views.length);
    assert.equal(new Set(views.map(view => view.badges[0].tap_action)).size, views.length);
  }
});

test('fixed, remembered, single-active and archived runner selection', () => {
  const active = { id: 'active', archived: false }, archived = { id: 'archived', archived: true }, second = { id: 'second', archived: false };
  assert.equal(chooseRunner({ runner_id: 'archived' }, [active, archived], 'active', false), archived);
  assert.equal(chooseRunner({ runner_id: 'missing' }, [active], 'active', false), undefined);
  assert.equal(chooseRunner({}, [active, second], '', false), undefined);
  assert.equal(chooseRunner({}, [active, second], 'second', false), second);
  assert.equal(chooseRunner({}, [active, archived], 'archived', false), active);
  assert.equal(chooseRunner({}, [active, archived], 'archived', true), archived);
  assert.equal(chooseRunner({}, [active, second], 'second', false, 'active'), active);
  assert.equal(chooseRunner({}, [active, second], 'second', false, 'active', 'second'), second);
});

test('duration examples and UUID without secure-context randomUUID', () => {
  assert.equal(durationCs('6:02'), 36_200);
  assert.equal(durationCs('2:53.24'), 17_324);
  assert.equal(durationCs('1:04:32'), 387_200);
  assert.equal(durationCs(''), null);
  assert.throws(() => durationCs('2:62.1'));
  const key = newRequestId();
  assert.match(key, /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
  assert.notEqual(key, newRequestId());
});

test('a lost acknowledgement is confirmed only with a matching stream and receipt', () => {
  const metadata = { api_version: 1, today: '2027-01-01', stream_epoch: 'this-boot', sequence: 3 };
  const confirmed = { ...metadata, receipt: { data_revision: '3' } };
  assert.equal(confirmedReceipt(confirmed, 'this-boot'), true);
  assert.equal(confirmedReceipt(confirmed, 'before-restore'), false);
  assert.equal(confirmedReceipt({ ...metadata, receipt: null }, 'this-boot'), false);
  assert.throws(() => confirmedReceipt({ ...confirmed, api_version: 3 }, 'this-boot'));
});
