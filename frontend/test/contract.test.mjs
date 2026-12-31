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
    assert.equal(Object.hasOwn(reports, 'max_columns'), false);
    assert.equal(reports.sections.length, 1);
    assert.equal(Object.hasOwn(reports.sections[0], 'column_span'), false);
    assert(reports.sections[0].cards.every(card => !Object.hasOwn(card, 'grid_options')));
    assert.deepEqual(reports.sections[0].cards.map(card => card.type), [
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

test('opt-in keeps report card order, spans only the final comparison section, and highlights the current shortcut', async () => {
  const strategy = customElements.get('ll-strategy-dashboard-running-log');
  const runner_id = '00000000-0000-4000-8000-000000000001';
  const { views: normal } = await strategy.generate({ runner_id });
  for (const pathname of ['/wall-runs', '/my-journal/reports']) {
    globalThis.location = { pathname };
    const panel = pathname.split('/')[1];
    const config = await strategy.generate({ runner_id, kiosk: true, console_home: '/family-console/main_floor' });
    assert.deepEqual(config.kiosk_mode, { hide_header: true, hide_sidebar: true });
    assert.deepEqual(config.views.map(view => view.path), ['overview', 'history', 'reports', 'races']);
    for (const view of config.views) {
      const { badges: _standardBadges, ...standardView } = normal.find(candidate => candidate.path === view.path);
      const { badges: kioskBadges, ...kioskView } = view;
      assert.deepEqual(kioskView, view.path === 'reports' ? {
        ...standardView, max_columns: 3,
        sections: [
          ...standardView.sections[0].cards.slice(0, 3).map(card => ({ type: 'grid', cards: [card] })),
          { type: 'grid', column_span: 3, cards: [{ type: 'custom:running-log-comparison', runner_id, grid_options: { columns: 'full' } }] },
        ],
      } : standardView);
      assert.deepEqual(kioskBadges.map(badge => [badge.text, badge.color, badge.tap_action]), [
        ['Home', 'secondary-text', { action: 'navigate', navigation_path: '/family-console/main_floor' }],
        ...config.views.map(target => [target.title, target === view ? 'primary' : 'secondary-text',
          { action: 'navigate', navigation_path: `/${panel}/${target.path}` }]),
      ]);
      assert.ok(view.badges.every(badge => badge.type === 'shortcut' && badge.icon.startsWith('mdi:')));
    }
  }
});

test('disabled kiosk, missing/unsafe Home, and unresolved or self routes leave the ordinary dashboard intact', async () => {
  const strategy = customElements.get('ll-strategy-dashboard-running-log');
  const normal = await strategy.generate({});
  assert.equal(Object.hasOwn(normal, 'kiosk_mode'), false);
  globalThis.location = { pathname: '/wall-runs/history' };
  for (const console_home of [undefined, null, 1, {}, '', '/', '//host/home', 'https://host/home',
    'javascript:alert(1)', '/\\host/home', '/ok\\child', '/%5chost', '/%2f%2fhost', '/%252fhost',
    '/safe/%2E%2E/home', '/safe/../home', '/./home', '/safe//home', '/safe?next=//host', '/safe#hash',
    '/safe\n', '/sa\tfe', ' /safe', '/safe ', '/wall-runs', '/wall-runs/overview']) {
    assert.deepEqual(await strategy.generate({ kiosk: true, console_home }), normal, String(console_home));
  }
  for (const kiosk of [undefined, false, 'true', 1]) {
    assert.deepEqual(await strategy.generate({ kiosk, console_home: '/good-console' }), normal);
  }
  for (const pathname of ['/', '//unexpected/path', '/%2Fhost/history']) {
    globalThis.location = { pathname };
    assert.deepEqual(await strategy.generate({ kiosk: true, console_home: '/good-console' }), normal);
  }
  delete globalThis.location;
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
