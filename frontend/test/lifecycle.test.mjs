import assert from 'node:assert/strict';
import test from 'node:test';

// Runs the actual shipped constructors. This boundary models browser primitives,
// not browser layout, native HTML validation semantics, or HA's WebSocket library.
const elements = new Map(), timers = new Map();
let timer = 0;
class Element extends EventTarget {
  constructor(tag = '') {
    super(); Object.assign(this, { localName: tag, children: [], textContent: '', isConnected: true,
      value: '', classList: { add() {} }, style: {}, attributes: {}, valid: true });
  }
  attachShadow() { this.shadowRoot = new Element('shadow'); return this.shadowRoot; }
  append(...nodes) { for (const node of nodes) { node.parent = this; this.children.push(node); } }
  replaceChildren(...nodes) { this.children.forEach(child => { child.parent = undefined; }); this.children = []; this.append(...nodes); }
  get lastElementChild() { return this.children.at(-1); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this); this.parent = undefined; }
  setAttribute(key, value) { this.attributes[key] = value; }
  focus() { let node = this; while (node.parent) node = node.parent; node.activeElement = this; }
  showModal() { this.open = true; }
  close() { if (this.open) { this.open = false; this.onclose?.(); } }
  reportValidity() { this.checkedValidity = true; return this.valid; }
}
const windowTarget = new EventTarget();
Object.assign(windowTarget, {
  setTimeout(fn) { timers.set(++timer, fn); return timer; }, clearTimeout(id) { timers.delete(id); },
});
globalThis.window = windowTarget;
globalThis.document = Object.assign(new EventTarget(), {
  createElement: name => elements.has(name) ? Object.assign(new (elements.get(name))(), { localName: name }) : new Element(name),
  createElementNS: (_ns, name) => new Element(name), visibilityState: 'visible',
});
globalThis.HTMLElement = Element;
globalThis.location = { pathname: '/synthetic-running-log' };
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.customElements = { get: name => elements.get(name), define: (name, cls) => elements.set(name, cls) };
await import('../../custom_components/running_log/static/running-log.js');
const { Client } = await import('../../custom_components/running_log/static/transport.js');

const flush = () => new Promise(resolve => setImmediate(resolve));
const runTimers = () => { const jobs = [...timers.values()]; timers.clear(); jobs.forEach(fn => fn()); };
const meta = (stream_epoch = 'first', sequence = 1) => ({ api_version: 1, today: '2027-01-05', stream_epoch, sequence });
const deferred = () => { let release; const promise = new Promise(resolve => { release = resolve; }); return { promise, release }; };
const all = (node) => [node, ...node.children.flatMap(all)];
const find = (node, tag, text) => all(node).find(el => el.localName === tag && (text === undefined || el.textContent === text));
const body = el => all(el.shadowRoot).filter(n => n.localName !== 'style').map(n => n.textContent).join(' ');
const id = i => `00000000-0000-4000-8000-${String(i).padStart(12, '0')}`;
const runner = i => ({ id: id(i), name: `Synthetic Runner ${i}`, archived: false, entry_unit: 'mi' });
const boot = (m, runners, preferred_runner_id = null, admin = false) => ({ ...m, runners, preferred_runner_id, admin, categories: [], presets: [], saved_ranges: [] });
class Socket extends EventTarget {
  connected = true;
  streams = [];
  edits = [];
  subscribeMessage(callback, command, options) {
    assert.equal(command.type, 'running_log/subscribe');
    assert.deepEqual(options, { resubscribe: false });
    const handle = deferred(), index = this.streams.length;
    this.streams.push({ callback, ready: () => handle.release(() => { this.edits.push(index); }) });
    return handle.promise;
  }
  notice(index, m, kind = 'ready') { this.streams[index].callback({ ...m, kind }); }
}
function mount(tag, hass) {
  const card = document.createElement(tag);
  card.setConfig({ type: `custom:${tag}` }); card.hass = hass;
  return card;
}

test('transport invalidates delayed reads and never unsubscribes through a replacement socket', async () => {
  const connection = new Socket(), old = deferred();
  const client = new Client({ user: { id: 'synthetic transport' }, connection, callWS: () => old.promise });
  let renders = 0;
  const detach = client.listen(() => { renders++; });
  connection.notice(0, meta('first', 6));
  connection.notice(0, meta('first', 4));
  connection.notice(0, meta('wrong stream', 9));
  assert.equal(renders, 1);
  const request = client.read('bootstrap');
  connection.dispatchEvent(new Event('disconnected'));
  connection.dispatchEvent(new Event('ready'));
  connection.streams[0].ready(); old.release(meta('first', 6));
  await assert.rejects(request, /obsolete/);
  connection.notice(1, meta('second', 0)); connection.streams[1].ready(); await flush();
  assert.equal(client.latest.stream_epoch, 'second');
  assert.deepEqual(connection.edits, []);
  // Simulate the socket closing before its disconnected event has arrived.
  connection.connected = false;
  await assert.rejects(client.write('activity/create', {}, 'second'), { code: 'unavailable' });
  connection.connected = true;
  detach(); await flush();
  assert.deepEqual(connection.edits, [1]);
});

test('mounted card reloads after unload, new actor, focus and independent runner changes', async () => {
  const connection = new Socket(), r1 = runner(1), r2 = runner(2), h0 = deferred();
  let m = meta(), available = true, preferred = r1.id, reads = 0;
  const hass = { user: { id: 'synthetic-first' }, connection, callWS(msg) {
    assert.equal(msg.type, 'running_log/bootstrap');
    reads++;
    if (!available) return Promise.reject({ code: 'unavailable' });
    return Promise.resolve(boot(m, [r1, r2], preferred));
  } };
  const card = mount('running-log-quick-entry', hass);
  connection.notice(0, m); connection.streams[0].ready(); await flush();
  assert.equal(find(card.shadowRoot, 'select').value, r1.id);
  assert.equal(find(card.shadowRoot, 'button', 'Log a run').disabled, false);
  const picker = find(card.shadowRoot, 'select'); picker.value = r2.id; picker.onchange(); await flush();
  assert.equal(find(card.shadowRoot, 'select').value, r2.id);
  available = false; connection.notice(0, meta('first', 2), 'unavailable'); await flush();
  assert.match(body(card), /not available/); assert.equal(find(card.shadowRoot, 'button', 'Log a run'), undefined);
  assert.deepEqual(connection.edits, [0]);
  available = true; m = meta('reload', 0); runTimers();
  connection.notice(0, meta('first', 10));
  connection.notice(1, m); connection.streams[1].ready(); await flush();
  assert.equal(find(card.shadowRoot, 'select').value, r2.id);
  const before = reads;
  window.dispatchEvent(new Event('focus')); await flush(); assert.ok(reads > before);
  hass.callWS = () => h0.promise;
  window.dispatchEvent(new Event('focus'));
  const alternate = { user: { id: 'synthetic-second' }, connection, callWS: async () => boot(m, [r1], r1.id) };
  card.hass = alternate;
  assert.doesNotMatch(body(card), /Synthetic Runner 2/);
  connection.notice(2, m); connection.streams[2].ready(); h0.release(boot(m, [r2], r2.id)); await flush();
  assert.equal(find(card.shadowRoot, 'select').value, r1.id);
  assert.doesNotMatch(body(card), /Synthetic Runner 2/);
  card.hass = undefined; assert.match(body(card), /Sign in/); assert.doesNotMatch(body(card), /Synthetic Runner/);
  card.disconnectedCallback(); await flush();
});

test('the shipped activity form checks native validity, restores focus, and never replays a lost save', async () => {
  const connection = new Socket(), m = meta(), r = runner(1);
  let saves = 0, lookups = 0;
  const card = mount('running-log-quick-entry', { user: { id: 'synthetic-form' }, connection, async callWS(msg) {
    if (msg.type.endsWith('/bootstrap')) return boot(m, [r]);
    if (msg.type.endsWith('/activity/create')) {
      saves++; assert.equal(msg.stream_epoch, 'first'); assert.match(msg.body.request_id, /^[a-f0-9-]+$/);
      if (saves === 1) throw { code: 'invalid_input' };
      return { ...meta('other'), data_revision: '7' };
    }
    if (msg.type.endsWith('/mutation_status')) { lookups++; return { ...meta('other'), receipt: { data_revision: '7' } }; }
    assert.fail(msg.type);
  } });
  connection.notice(0, m); connection.streams[0].ready(); await flush();
  const add = find(card.shadowRoot, 'button', 'Log a run'); add.focus(); add.onclick();
  let dialog = find(card.shadowRoot, 'dialog');
  assert.equal(card.shadowRoot.activeElement.placeholder, 'For example, 2.5');
  find(dialog, 'button', 'Cancel').onclick(); assert.equal(card.shadowRoot.activeElement, add);
  add.onclick(); dialog = find(card.shadowRoot, 'dialog'); const form = find(dialog, 'form');
  const submit = () => form.onsubmit(new Event('submit', { cancelable: true }));
  form.valid = false; submit(); assert.equal(form.checkedValidity, true); assert.equal(saves, 0);
  form.valid = true; card.shadowRoot.activeElement.value = '2.5'; submit(); await flush();
  assert.match(body(card), /Check the highlighted/); assert.equal(card.shadowRoot.activeElement.value, '2.5');
  submit(); await flush(); assert.equal(lookups, 1);
  assert.match(body(card), /Save status is unknown/); assert.doesNotMatch(body(card), /Saved\./);
  assert.equal(find(dialog, 'button', 'Save activity').disabled, true);
  window.dispatchEvent(new Event('focus')); submit(); await flush(); assert.equal(saves, 2); assert.equal(lookups, 1);
  card.disconnectedCallback(); await flush();
});

test('strategy editor keeps the Home input through HA config echoes and preserves runner/options', () => {
  const strategy = customElements.get('ll-strategy-dashboard-running-log');
  const editor = strategy.getConfigElement();
  const original = { type: 'custom:running-log', runner_id: id(1), extra: 'keep' };
  const events = [];
  editor.setConfig(original);
  editor.addEventListener('config-changed', event => {
    events.push(event.detail.config);
    editor.setConfig({ ...event.detail.config });
  });
  const input = type => all(editor.shadowRoot).find(node => node.localName === 'input' && node.type === type);
  assert.equal(input('checkbox').checked, false);
  assert.equal(input('text'), undefined);
  input('checkbox').checked = true;
  input('checkbox').onchange();
  const field = input('text');
  assert.equal(field.attributes['aria-invalid'], 'true');
  field.focus();
  field.value = '//example.test/path'; field.oninput();
  assert.equal(field.attributes['aria-invalid'], 'true');
  assert.equal(input('text'), field);
  field.value = '/family-console/home'; field.oninput();
  assert.equal(field.attributes['aria-invalid'], 'false');
  assert.equal(input('text'), field);
  assert.equal(editor.shadowRoot.activeElement, field);
  assert.deepEqual(events.at(-1), { ...original, kiosk: true, console_home: '/family-console/home' });
  input('checkbox').checked = false;
  input('checkbox').onchange();
  assert.equal(input('text'), undefined);
  assert.deepEqual(events.at(-1), { ...original, console_home: '/family-console/home' });
  assert.deepEqual(original, { type: 'custom:running-log', runner_id: id(1), extra: 'keep' });
});

test('real graphical editor dispatches an independent card config and clears auth state', async () => {
  const connection = new Socket(), m = meta(), r = runner(1);
  const editor = mount('running-log-card-editor', { user: { id: 'synthetic-editor' }, connection, callWS: async () => boot(m, [r]) });
  editor.setConfig({ type: 'custom:running-log-cumulative' });
  connection.notice(0, m); connection.streams[0].ready(); await flush();
  let changed;
  editor.addEventListener('config-changed', event => { changed = event.detail.config; });
  const picker = find(editor.shadowRoot, 'select'); picker.value = r.id; picker.onchange();
  assert.equal(changed.runner_id, r.id);
  const form = find(editor.shadowRoot, 'form');
  const options = all(form).filter(el => el.localName === 'select');
  options[0].value = 'last_year'; options[0].onchange(new Event('change')); options.at(-1).value = 'month';
  form.onsubmit(new Event('submit', { cancelable: true }));
  assert.deepEqual(changed, { type: 'custom:running-log-cumulative', runner_id: r.id, period: 'last_year', granularity: 'month' });
  editor.hass = undefined; assert.doesNotMatch(body(editor), /Synthetic Runner/);
  editor.disconnectedCallback(); await flush();
});

test('Detailed totals keeps the existing metrics without the extrapolated weekly average', async t => {
  const m = meta(), r = runner(1), type = 'custom:running-log-details';
  const strategy = customElements.get('ll-strategy-dashboard-running-log');
  const { views } = await strategy.generate({ runner_id: r.id });
  const generated = views.find(view => view.path === 'reports').sections.flatMap(section => section.cards)
    .find(config => config.type === type);
  const report = { ...m, unit: 'km', start: '2027-01-01', end: '2027-01-05', elapsed_days: 5,
    distance: { label: '10.00', distance_um: '10000000000' }, count: 2, running_days: 1, average_label: '5.00',
    longest: { label: '6.00', distance_um: '6000000000' }, duration_cs: 180000, timed_count: 1, weekly_label: '14.00' };
  for (const [placement, config] of [['generated', generated], ['standalone', { type }]]) {
    await t.test(placement, async t => {
      const connection = new Socket(), card = document.createElement(config.type.replace('custom:', ''));
      t.after(async () => { card.disconnectedCallback(); await flush(); });
      card.setConfig(config);
      card.hass = { user: { id: `synthetic-details-${placement}` }, connection, async callWS(msg) {
        if (msg.type === 'running_log/bootstrap') return boot(m, [r]);
        assert.equal(msg.type, 'running_log/analytics');
        return report;
      } };
      connection.notice(0, m); connection.streams[0].ready(); await flush();
      assert.ok(find(card.shadowRoot, 'h2', 'Detailed totals'));
      assert.doesNotMatch(body(card), /Average per elapsed week|14\.00 km/);
      assert.deepEqual(all(card.shadowRoot).filter(el => el.className === 'metric')
        .map(el => [el.textContent, find(el, 'strong').textContent]), [
        ['Total distance', '10.00 km'], ['Activities', '2'], ['Running days', '1'],
        ['Distance per activity', '5.00 km'], ['Longest activity', '6.00 km'], ['Recorded duration', '30:00'],
      ]);
      assert.ok(find(card.shadowRoot, 'p', '1 of 2 activities have a duration.'));
    });
  }
});

test('mounted cumulative card uses exact query options and renders chronological accessible values', async () => {
  const connection = new Socket(), m = meta(), r = runner(1);
  const bucket = (start, distance_um, cumulative_um, label, cumulative_label) => ({ start, end: start, distance_um, cumulative_um, label, cumulative_label });
  const requests = [];
  const report = { ...m, unit: 'km', start: '2027-01-01', end: '2027-01-05', count: 2,
    distance: { label: '3.00' }, buckets: [bucket('2027-01-01', '2000000000', '2000000000', '2.00', '2.00'),
      bucket('2027-01-02', '0', '2000000000', '0.00', '2.00'), bucket('2027-01-05', '1000000000', '3000000000', '1.00', '3.00')] };
  const card = mount('running-log-cumulative', { user: { id: 'synthetic-chart' }, connection, async callWS(msg) {
    if (msg.type.endsWith('/bootstrap')) return boot(m, [r]);
    requests.push(msg.body); return report;
  } });
  connection.notice(0, m); connection.streams[0].ready(); await flush();
  assert.deepEqual(requests.at(-1), { runner_id: r.id, period: 'this_year', granularity: 'week' });
  assert.ok(find(card.shadowRoot, 'polyline'));
  assert.deepEqual(all(card.shadowRoot).filter(n => n.localName === 'li').map(n => n.textContent), [
    '2027-01-01: 2.00 km', '2027-01-02: 2.00 km', '2027-01-05: 3.00 km']);
  const form = find(card.shadowRoot, 'form');
  const options = all(form).filter(n => n.localName === 'select');
  options[0].value = 'last_year'; options[0].onchange(new Event('change')); options.at(-1).value = 'day';
  all(form).find(n => n.localName === 'input' && n.value === 'race').checked = false;
  form.onsubmit(new Event('submit', { cancelable: true })); await flush();
  assert.deepEqual(requests.at(-1), { runner_id: r.id, period: 'last_year', granularity: 'day', filters: { types: ['training'] } });
  card.disconnectedCallback(); await flush();
});
