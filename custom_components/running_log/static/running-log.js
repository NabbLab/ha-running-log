/* Running Log native Web Components; no CDN or external runtime dependencies. */
import { checkedMeta, client, confirmedReceipt } from './transport.js';
export { confirmedReceipt } from './transport.js';
const CURRENT = { today: 'Today', this_week: 'This week', this_month: 'This month', this_year: 'This year', all_time: 'All time' };
const PERIODS = { today: 'Today', this_week: 'This week', last_week: 'Last week', this_month: 'This month', last_month: 'Last month', this_year: 'This year', last_year: 'Last year', all_time: 'All time', custom: 'Custom dates', saved: 'Saved period' };
const SPORTS = { track: 'Track', cross_country: 'Cross-country', recreational: 'Recreational' };
const TYPES = { 'running-log-quick-entry': 'Running Log: Quick entry', 'running-log-summary': 'Running Log: Mileage summary', 'running-log-history': 'Running Log: Activity history', 'running-log-settings': 'Running Log: Settings', 'running-log-details': 'Running Log: Detailed totals', 'running-log-trends': 'Running Log: Mileage trend', 'running-log-cumulative': 'Running Log: Cumulative mileage', 'running-log-comparison': 'Running Log: Period comparisons', 'running-log-races': 'Running Log: Race history', 'running-log-records': 'Running Log: Personal records' };
const UNITS = { mi: 'Miles', m: 'Meters', km: 'Kilometers' };
const WEEKDAYS = { 1: 'Monday', 2: 'Tuesday', 3: 'Wednesday', 4: 'Thursday', 5: 'Friday', 6: 'Saturday', 7: 'Sunday' };
const ERRORS = {
    conflict: 'This entry changed. Close the editor, reload History, and review the latest version.',
    invalid_input: 'Check the highlighted or required fields and try again.',
    save_failed: 'The write did not save. Check storage, then try again.',
    capacity: 'The journal storage limit was reached. This change was not saved.',
    commit_unknown: 'Save status is unknown. Refresh and check History before entering it again.',
    stale_session: 'Running Log restarted. Check History before retrying.',
    unauthorized: 'You do not have permission to do that.',
    unavailable: 'Running Log is not available. Check the integration, then retry.',
    stale_cursor: 'History changed. Refresh before opening another page.',
};
const STYLE = `:host{display:block;color:var(--primary-text-color);font:inherit}ha-card{display:block;padding:16px}h2,h3{margin:0 0 12px;font-size:1.13rem}h3{margin-top:14px}.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.stack{display:grid;gap:12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr));gap:12px}label{display:grid;gap:4px}label.inline{display:flex;align-items:center;gap:8px}button,input,select,textarea{font:inherit;color:inherit;border:1px solid var(--divider-color,#777);border-radius:8px;background:var(--secondary-background-color,#fff);padding:8px;box-sizing:border-box;min-height:44px;max-width:100%}input,select,textarea{width:100%;color:var(--primary-text-color,#222)}input[type=checkbox]{min-height:auto;width:18px;height:18px}button{cursor:pointer}button.primary{background:var(--primary-color,#2764a5);color:var(--text-primary-color,#fff);border:0}button:disabled{cursor:default;opacity:.55}button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--primary-color,#2764a5);outline-offset:2px}.muted{color:var(--secondary-text-color)}.error{color:var(--error-color,#b41c23)}.entry{border-top:1px solid var(--divider-color,#aaa);padding-block:8px;overflow-wrap:anywhere}.entry span{flex:1}.metric{padding:8px;border:1px solid var(--divider-color,#aaa);border-radius:8px}.metric strong{display:block;font-size:1.4rem}summary{cursor:pointer;min-height:44px;display:flex;align-items:center}dialog{color:var(--primary-text-color,#222);background:var(--card-background-color,#fff);border:0;border-radius:14px;max-height:85dvh;width:min(90vw,36rem);padding:18px;box-sizing:border-box;overflow:auto}dialog::backdrop{background:#0008}p{margin:.45em 0}input[hidden],select[hidden],label[hidden],div[hidden]{display:none!important}`;
function element(tag, text, css) {
    const e = document.createElement(tag);
    if (text !== undefined)
        e.textContent = text;
    if (css)
        e.className = css;
    return e;
}
function button(label, fn, cls) {
    const e = element('button', label, cls);
    e.type = 'button';
    e.onclick = fn;
    return e;
}
function select(options, chosen = '') {
    const e = element('select');
    for (const [value, label] of Object.entries(options)) {
        const option = element('option', label);
        option.value = value;
        e.append(option);
    }
    e.value = chosen;
    return e;
}
function field(label, input) {
    const e = element('label');
    e.append(element('span', label), input);
    return e;
}
function input(value = '', type = 'text') {
    const e = element('input');
    e.type = type;
    e.value = value;
    return e;
}
function val(v) { return typeof v === 'string' || typeof v === 'number' ? String(v) : ''; }
function msg(e) {
    const code = typeof e === 'object' && e !== null && 'code' in e ? String(e.code) : '';
    if (code === 'invalid_input' && typeof e === 'object' && e !== null && 'message' in e) {
        if (e.message === 'Check the granularity range field.')
            return 'Choose a shorter date range or a larger chart interval.';
        if (typeof e.message === 'string' && /^Check the [a-z ]{1,40} field\.$/.test(e.message))
            return e.message;
    }
    return ERRORS[code] ?? 'Could not reach Running Log. Refresh and check History if a save was in progress.';
}
function knownFailure(e) {
    const code = typeof e === 'object' && e !== null && 'code' in e ? String(e.code) : '';
    return ['conflict', 'invalid_input', 'save_failed', 'capacity', 'unauthorized', 'unavailable', 'stale_session', 'request_id_reused'].includes(code);
}
export function newRequestId() {
    const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
export function durationCs(v) {
    if (!v)
        return null;
    if (!/^[0-9]{1,5}:(?:[0-5][0-9]:)?[0-5][0-9](?:\.[0-9]{1,2})?$/.test(v))
        throw new Error('duration');
    const [whole, frac = ''] = v.split('.');
    const result = whole.split(':').reduce((n, part) => n * 60 + Number(part), 0) * 100 + Number(frac.padEnd(2, '0'));
    if (result <= 0 || result > 60_480_000)
        throw new Error('duration');
    return result;
}
function printDuration(cs) {
    if (typeof cs !== 'number')
        return '';
    return `${Math.floor(cs / 6000)}:${String(Math.floor(cs / 100) % 60).padStart(2, '0')}${cs % 100 ? `.${String(cs % 100).padStart(2, '0')}` : ''}`;
}
function readPref(key) { try {
    return localStorage.getItem(key) ?? '';
}
catch {
    return '';
} }
function writePref(key, value) { try {
    localStorage.setItem(key, value);
}
catch { /* Optional preference */ } }
export function chooseRunner(config, runners, previous, includeArchived, associated, explicit) {
    if (config.runner_id)
        return runners.find((r) => r.id === config.runner_id);
    const candidates = runners.filter((r) => !r.archived);
    return [explicit, associated, previous].map(id => runners.find(r => (!r.archived || includeArchived) && r.id === id)).find(Boolean) ?? (candidates.length === 1 ? candidates[0] : undefined);
}
function queryConfig(cfg, kind) {
    if (kind === 'running-log-comparison')
        return ['comparison', cfg.filters ? { filters: cfg.filters } : {}];
    const period = cfg.period || (kind === 'running-log-cumulative' ? 'this_year' : 'all_time');
    const body = { period, ...(cfg.filters ? { filters: cfg.filters } : {}) };
    if (period === 'saved')
        body.range_id = cfg.range_id ?? '';
    if (period === 'custom')
        Object.assign(body, { start: cfg.start ?? '', end: cfg.end ?? '' });
    if (kind === 'running-log-history')
        return ['history', body];
    if (kind === 'running-log-races' || kind === 'running-log-records') {
        return [kind === 'running-log-races' ? 'races' : 'records', { ...body, sort: cfg.sort || 'date', ...(cfg.distance_um ? { distance_um: cfg.distance_um } : {}) }];
    }
    if (kind === 'running-log-summary' && !cfg.period && !cfg.filters)
        return ['report', {}];
    if (kind === 'running-log-trends' || kind === 'running-log-cumulative')
        body.granularity = cfg.granularity || (kind === 'running-log-trends' ? 'month' : 'week');
    return ['analytics', body];
}
function queryControls(cfg, ranges, commit, distances) {
    const root = element('form', undefined, 'stack'), grid = element('div', undefined, 'grid'), kind = cfg.type.replace(/^custom:/, '');
    let readPeriod = () => ({});
    if (kind !== 'running-log-comparison') {
        const defaults = kind === 'running-log-summary' ? { '': 'Overview totals' } : {};
        const period = select({ ...defaults, ...PERIODS }, cfg.period ?? (kind === 'running-log-summary' ? '' : kind === 'running-log-cumulative' ? 'this_year' : 'all_time'));
        const start = input(cfg.start, 'date'), end = input(cfg.end, 'date');
        const options = Object.fromEntries(ranges.filter(r => !r.archived && (!cfg.runner_id || r.runner_id === null || r.runner_id === cfg.runner_id)).map(r => [r.id, r.name]));
        if (cfg.range_id && !options[cfg.range_id])
            options[cfg.range_id] = 'Saved period unavailable for this runner';
        const saved = select({ '': 'Choose a saved period', ...options }, cfg.range_id);
        const first = field('Start date', start), last = field('End date', end), range = field('Saved period', saved);
        period.onchange = () => {
            first.hidden = last.hidden = period.value !== 'custom';
            start.required = end.required = !first.hidden;
            range.hidden = period.value !== 'saved';
            saved.required = !range.hidden;
        };
        period.onchange(new Event('change'));
        grid.append(field('Period', period), first, last, range);
        readPeriod = () => ({ period: period.value || undefined, start: start.required ? start.value : undefined,
            end: end.required ? end.value : undefined, range_id: saved.required ? saved.value : undefined });
    }
    const groups = {
        types: ['Activity type', { training: 'Training', race: 'Race' }], sports: ['Sport', { ...SPORTS, unspecified: 'Not specified' }],
        environments: ['Environment', { indoor: 'Indoor', outdoor: 'Outdoor', unspecified: 'Not specified' }],
    };
    const race = ['running-log-races', 'running-log-records'].includes(kind);
    const reads = [];
    for (const [key, [title, choices]] of Object.entries(groups)) {
        if (race && key === 'types')
            continue;
        const group = element('fieldset');
        group.append(element('legend', title));
        const checks = Object.entries(choices).map(([value, label]) => {
            const check = input(value, 'checkbox');
            check.checked = cfg.filters?.[key]?.includes(value) ?? true;
            group.append(field(label, check));
            group.lastElementChild?.classList.add('inline');
            return check;
        });
        grid.append(group);
        reads.push(() => [key, checks.every(c => c.checked) ? undefined : checks.filter(c => c.checked).map(c => c.value)]);
    }
    const gran = select({ day: 'Daily', week: 'Weekly', month: 'Monthly', year: 'Yearly' }, cfg.granularity ?? (kind === 'running-log-trends' ? 'month' : 'week'));
    const sort = select({ date: 'Most recent', distance: 'Shortest distance', time: 'Fastest time' }, cfg.sort || 'date');
    const opts = Object.fromEntries(distances?.map(d => [d.distance_um, d.label]) ?? []);
    if (cfg.distance_um && !opts[cfg.distance_um])
        opts[cfg.distance_um] = 'Previously selected exact distance';
    const distance = select({ '': 'Any distance', ...opts }, cfg.distance_um ?? '');
    const chart = kind === 'running-log-trends' || kind === 'running-log-cumulative';
    if (chart)
        grid.append(field('Granularity', gran));
    if (race) {
        grid.append(field('Sort order', sort));
        if (distances)
            grid.append(field('Exact distance', distance));
    }
    root.append(grid);
    const apply = element('button', 'Apply report settings');
    apply.type = 'submit';
    root.append(apply);
    root.onsubmit = event => {
        event.preventDefault();
        if (!root.reportValidity())
            return;
        const filters = Object.fromEntries(reads.map(read => read()).filter((pair) => pair[1] !== undefined));
        commit({ ...readPeriod(), filters: Object.keys(filters).length ? filters : undefined, ...(chart ? { granularity: gran.value } : {}),
            ...(race ? { sort: sort.value, distance_um: distance.value || undefined } : {}) });
    };
    return root;
}
class RunningCard extends HTMLElement {
    static getConfigElement() { return document.createElement('running-log-card-editor'); }
    static getStubConfig() { return {}; }
    getCardSize() { return 3; }
    root = this.attachShadow({ mode: 'open' });
    view = document.createElement('ha-card');
    cfg;
    api;
    disconnect;
    state;
    runner;
    generation = 0;
    validated = false;
    history;
    override = {};
    query;
    notice = '';
    pageRequest = 0;
    modal;
    constructor() {
        super();
        this.root.append(element('style', STYLE), this.view);
    }
    setConfig(value) {
        if (value.runner_id && !/^[a-f0-9-]{36}$/.test(value.runner_id))
            throw new Error('Invalid runner ID');
        if (value.period && !Object.hasOwn(PERIODS, value.period))
            throw new Error('Invalid reporting period');
        if (JSON.stringify(value) === JSON.stringify(this.cfg))
            return;
        this.override = {};
        this.closeModal();
        this.cfg = { ...value };
        if (this.isConnected && this.api)
            this.renderStatus('Loading Running Log…');
        void this.refresh();
    }
    get hass() { return this.api?.hass; }
    set hass(h) {
        const next = h?.user && h.connection ? client(h) : undefined;
        if (next === this.api)
            return;
        this.disconnect?.();
        this.disconnect = undefined;
        this.reset();
        this.api = next;
        this.renderStatus(next ? 'Loading Running Log…' : 'Sign in to open Running Log.');
        if (this.isConnected)
            this.connect();
    }
    connectedCallback() { this.connect(); }
    disconnectedCallback() { this.disconnect?.(); this.disconnect = undefined; this.reset(); }
    reset() {
        this.generation++;
        this.pageRequest++;
        this.validated = false;
        this.state = this.runner = this.history = this.query = undefined;
        this.selected = this.notice = '';
        this.override = {};
        this.controlsOpen = false;
        this.closeModal();
    }
    connect() {
        if (this.api && !this.disconnect)
            this.disconnect = this.api.listen(() => { void this.refresh(); });
        if (!this.api)
            this.renderStatus('Sign in to open Running Log.');
        void this.refresh();
    }
    get kind() { return this.localName; }
    scope() { return `${location.pathname}:${this.kind}:${this.cfg?.runner_id ?? ''}:${this.api?.authKey ?? ''}`; }
    selected = '';
    renderStatus(text, failure = false) {
        this.view.replaceChildren(element('h2', TYPES[this.kind].split(': ')[1]), element('p', text, failure ? 'error' : 'muted'));
        if (failure)
            this.view.append(button('Refresh', () => this.api?.refresh()));
    }
    async refresh() {
        this.validated = false;
        this.pageRequest++;
        const generation = ++this.generation;
        const api = this.api, cfg = this.cfg;
        if (!api || !cfg || !this.isConnected)
            return;
        if (!this.state)
            this.renderStatus('Loading Running Log…');
        try {
            const data = await api.read('bootstrap');
            checkedMeta(data);
            if (!Array.isArray(data.runners) || !Array.isArray(data.categories) || !Array.isArray(data.presets) || !Array.isArray(data.saved_ranges))
                throw new Error('bad response');
            if (generation !== this.generation)
                return;
            if (!api.accepts(data))
                return;
            const runner = chooseRunner(cfg, data.runners, readPref(`running-log:runner:${this.scope()}`), this.kind !== 'running-log-quick-entry', data.preferred_runner_id, this.selected);
            if (this.runner?.id !== runner?.id)
                this.closeModal();
            const reportCard = runner && !['running-log-quick-entry', 'running-log-settings'].includes(this.kind);
            const query = reportCard ? queryConfig({ ...cfg, ...this.override }, this.kind) : undefined;
            if (query)
                query[1].runner_id = runner.id;
            let response, issue = '';
            try {
                if (query)
                    response = await api.read(query[0], query[1]);
            }
            catch (error) {
                issue = msg(error);
            }
            if (generation !== this.generation)
                return;
            if (!api.accepts(data))
                return;
            if (response && (checkedMeta(response).stream_epoch !== data.stream_epoch || response.sequence !== data.sequence)) {
                this.renderStatus('The journal changed while loading. Refresh for the latest data.', true);
                return;
            }
            this.state = data;
            this.runner = runner;
            this.history = response && 'rows' in response ? response : undefined;
            this.query = query;
            this.validated = api.connected;
            this.draw(response, issue);
        }
        catch (error) {
            if (generation === this.generation)
                this.renderStatus(msg(error), true);
        }
    }
    controlsOpen = false;
    draw(report, issue = '') {
        const state = this.state, runner = this.runner;
        this.view.replaceChildren(element('h2', TYPES[this.kind].split(': ')[1]));
        if (!this.validated)
            this.view.append(element('p', 'Updates are disconnected. Saving is paused.', 'error'), button('Reconnect', () => this.api?.refresh()));
        if (this.notice) {
            const status = element('p', this.notice);
            status.setAttribute('role', 'status');
            this.view.append(status);
        }
        if (this.kind === 'running-log-settings') {
            this.drawSettings(state);
            return;
        }
        if (this.cfg?.runner_id && !runner) {
            this.view.append(element('p', 'Configured runner unavailable. Edit the card to choose a different runner.'));
            return;
        }
        if (!this.cfg?.runner_id) {
            const list = state.runners.filter((r) => !r.archived || this.kind !== 'running-log-quick-entry');
            const options = Object.fromEntries(list.map((r) => [r.id, r.name + (r.archived ? ' (archived)' : '')]));
            const picker = select({ '': 'Choose a runner', ...options }, runner?.id ?? '');
            picker.onchange = () => { this.closeModal(); this.selected = picker.value; this.override = {}; writePref(`running-log:runner:${this.scope()}`, picker.value); this.renderStatus('Loading runner…'); void this.refresh(); };
            this.view.append(field('Runner', picker));
        }
        else if (runner) {
            const identity = element('p', undefined, 'row muted');
            if (runner.icon) {
                const icon = document.createElement('ha-icon');
                icon.setAttribute('icon', runner.icon);
                icon.setAttribute('aria-hidden', 'true');
                identity.append(icon);
            }
            if (runner.color)
                identity.style.borderInlineStart = `4px solid ${runner.color}`;
            identity.append(element('span', runner.name + (runner.archived ? ' (archived)' : '')));
            this.view.append(identity);
        }
        if (!runner)
            return;
        if (this.kind === 'running-log-quick-entry') {
            const add = button('Log a run', () => this.editActivity(), 'primary');
            add.disabled = runner.archived || !this.validated;
            this.view.append(add);
        }
        else {
            const details = element('details');
            details.open = this.controlsOpen || Boolean(issue);
            details.ontoggle = () => { this.controlsOpen = details.open; };
            details.append(element('summary', 'Period and filters'), queryControls({ ...this.cfg, ...this.override, runner_id: runner.id }, state.saved_ranges, update => {
                this.override = update;
                this.controlsOpen = true;
                void this.refresh();
            }, this.history?.distances ?? []));
            this.view.append(details);
        }
        if (issue) {
            this.view.append(element('p', issue, 'error'));
            return;
        }
        if (report && 'totals' in report) {
            const grid = element('div', undefined, 'grid');
            for (const key of Object.keys(CURRENT)) {
                const cell = element('div', CURRENT[key], 'metric');
                cell.append(element('strong', `${report.totals[key].label} ${report.unit}`));
                grid.append(cell);
            }
            this.view.append(grid);
        }
        else if (report && 'periods' in report)
            this.renderComparison(report);
        else if (report && 'distance' in report)
            this.renderAnalytics(report);
        else if (this.history)
            this.renderRows(this.history, this.view, true);
    }
    renderAnalytics(report) {
        const show = (value) => value == null ? '—' : `${value} ${report.unit}`;
        const grid = element('div', undefined, 'grid');
        this.view.append(element('p', report.start && report.end ? `${report.start} to ${report.end}` : 'No elapsed dates in this selection.', 'muted'));
        const metrics = report.buckets ? [['Distance', show(report.distance.label)]] : [
            ['Total distance', show(report.distance.label)], ['Activities', String(report.count)], ['Running days', String(report.running_days)],
            ['Distance per activity', show(report.average_label)], ['Longest activity', show(report.longest?.label)],
            ...(this.kind === 'running-log-details' ? [] : [['Average per elapsed week', show(report.weekly_label)]]),
            ['Recorded duration', report.duration_cs === null ? '—' : printDuration(report.duration_cs)],
        ];
        for (const [name, value] of metrics) {
            const cell = element('div', name, 'metric');
            cell.append(element('strong', value));
            grid.append(cell);
        }
        this.view.append(grid);
        if (!report.count)
            this.view.append(element('p', 'No runs match these filters.', 'muted'));
        if (!report.buckets && report.timed_count < report.count)
            this.view.append(element('p', `${report.timed_count} of ${report.count} activities have a duration.`, 'muted'));
        if (!report.buckets?.length)
            return;
        const cum = this.kind === 'running-log-cumulative', boxes = report.buckets;
        const amounts = boxes.map(x => Number(cum ? x.cumulative_um : x.distance_um));
        const maximum = Math.max(1, ...amounts), ns = 'http://www.w3.org/2000/svg';
        const graph = document.createElementNS(ns, 'svg');
        graph.setAttribute('viewBox', '0 0 600 140');
        graph.setAttribute('width', '100%');
        graph.setAttribute('aria-hidden', 'true');
        if (cum) {
            const line = document.createElementNS(ns, 'polyline');
            line.setAttribute('points', ['0,130', ...amounts.map((value, i) => `${600 * (i + 1) / amounts.length},${130 - 120 * value / maximum}`)].join(' '));
            line.setAttribute('stroke', 'var(--primary-color, #2764a5)');
            line.setAttribute('stroke-width', '3');
            line.setAttribute('fill', 'none');
            graph.append(line);
        }
        else {
            const bars = document.createElementNS(ns, 'path'), width = 600 / amounts.length;
            bars.setAttribute('d', amounts.map((value, i) => `M${i * width} 130v${-120 * value / maximum}h${width * .8}V130Z`).join(' '));
            bars.setAttribute('fill', 'var(--primary-color, #2764a5)');
            graph.append(bars);
        }
        const table = element('details');
        table.append(element('summary', 'Chart values by date'));
        const rows = element('ol');
        for (const bucket of boxes)
            rows.append(element('li', `${bucket.start}${bucket.end !== bucket.start ? ` to ${bucket.end}` : ''}: ${show(cum ? bucket.cumulative_label : bucket.label)}`));
        table.append(rows);
        this.view.append(graph, table);
    }
    renderComparison(report) {
        const grid = element('div', undefined, 'grid');
        for (const [label, period] of Object.entries(report.periods)) {
            const card = element('div', undefined, 'metric');
            card.append(element('h3', `This ${label} vs. prior ${label}`));
            for (const [name, value] of [['Current', period.current], ['Prior', period.previous]]) {
                card.append(element('p', `${name}: ${value.label} ${report.unit} (${value.start} to ${value.end})`));
            }
            card.append(element('p', `Difference: ${period.difference.label} ${report.unit}${period.percent === null ? '' : ` (${period.percent}%)`}`));
            if (!period.equal_coverage)
                card.append(element('p', 'The prior period has fewer days available.', 'muted'));
            grid.append(card);
        }
        this.view.append(grid);
    }
    renderRows(history, root, first) {
        if (!history.rows.length && first)
            root.append(element('p', 'No activities match these filters.', 'muted'));
        const race = Boolean(history.distances);
        let last = '';
        for (const row of history.rows) {
            const day = val(row.date);
            if (!race && day !== last) {
                root.append(element('h3', `${day} · ${history.day_totals[day]} ${history.unit}`));
                last = day;
            }
            const line = element('div', undefined, 'row entry');
            line.append(element('span', `${race ? `${day} · ` : ''}${row.distance} ${row.unit} · ${row.sport ? SPORTS[row.sport] : row.activity_type === 'race' ? 'Race' : 'Training'}${row.event ? ` · ${row.event}` : ''}${row.duration_cs ? ` · ${printDuration(row.duration_cs)}` : ''}${row.pace ? ` · ${row.pace}` : ''}`));
            const edit = button('Edit', () => this.editActivity(row));
            edit.disabled = !this.validated;
            const del = button('Delete', () => this.deleteActivity(row));
            del.disabled = !this.validated;
            line.append(edit, del);
            root.append(line);
        }
        if (history.next_cursor) {
            const more = button('More activities', () => {
                const api = this.api, page = ++this.pageRequest;
                more.disabled = true;
                const [op, body] = this.query;
                void api.read(op, { ...body, cursor: history.next_cursor }).then((next) => {
                    if (page !== this.pageRequest)
                        return;
                    if (!api.accepts(checkedMeta(next)) || next.stream_epoch !== history.stream_epoch || next.sequence !== history.sequence) {
                        void this.refresh();
                        return;
                    }
                    more.remove();
                    this.renderRows(next, root, false);
                }).catch(() => { if (page === this.pageRequest)
                    void this.refresh(); });
            });
            root.append(more);
        }
    }
    closeModal() { this.modal?.close(); this.modal?.remove(); this.modal = undefined; }
    dialog(title) {
        this.closeModal();
        const modal = element('dialog'), heading = element('h2', title), focused = this.root.activeElement;
        heading.id = 'running-log-dialog-heading';
        modal.setAttribute('aria-labelledby', heading.id);
        modal.append(heading);
        this.root.append(modal);
        this.modal = modal;
        modal.onclose = () => {
            modal.remove();
            if (this.modal === modal)
                this.modal = undefined;
            if (focused instanceof HTMLElement && focused.isConnected)
                focused.focus();
            else {
                this.view.tabIndex = -1;
                this.view.focus();
            }
        };
        return modal;
    }
    mutationForm(modal, op, contents, collect, label, done) {
        const form = element('form', undefined, 'stack'), actions = element('div', undefined, 'row');
        const status = element('p', '', 'error');
        status.setAttribute('role', 'alert');
        const save = element('button', label, 'primary');
        save.type = 'submit';
        const cancel = button('Cancel', () => modal.close());
        actions.append(save, cancel);
        form.append(contents, status, actions);
        modal.append(form);
        const api = this.api, epoch = this.state.stream_epoch;
        let pending = false, unknown = false;
        modal.oncancel = (event) => { if (pending)
            event.preventDefault(); };
        form.onsubmit = (event) => {
            event.preventDefault();
            if (pending || unknown)
                return;
            if (!form.reportValidity())
                return;
            if (!this.validated || api !== this.api || epoch !== this.state?.stream_epoch) {
                status.textContent = 'This editor is no longer current. Refresh and check the journal.';
                return;
            }
            let body;
            try {
                body = { ...collect(), request_id: newRequestId() };
            }
            catch {
                status.textContent = 'Enter a valid duration, such as 6:02 or 2:53.24.';
                return;
            }
            pending = true;
            save.disabled = cancel.disabled = true;
            status.textContent = 'Saving…';
            const success = () => {
                if (this.modal !== modal || api !== this.api)
                    return;
                done?.();
                this.notice = op === 'activity/delete' ? 'Activity deleted.' : 'Saved.';
                modal.close();
                api.refresh();
            };
            void api.write(op, body, epoch).then((receipt) => {
                if (!receipt || typeof receipt !== 'object' || !('data_revision' in receipt))
                    throw Error('bad acknowledgement');
                success();
            }).catch(async (error) => {
                if (this.modal !== modal || api !== this.api)
                    return;
                if (!knownFailure(error)) {
                    unknown = true;
                    try {
                        const result = await api.read('mutation_status', { operation: op, request_id: body.request_id });
                        if (api.accepts(result) && confirmedReceipt(result, epoch)) {
                            success();
                            return;
                        }
                    }
                    catch { /* Do not replay after uncertainty */ }
                    status.textContent = ERRORS.commit_unknown;
                }
                else {
                    status.textContent = msg(error);
                    if (['stale_session', 'conflict', 'request_id_reused'].includes(String(error.code)))
                        unknown = true;
                }
            }).finally(() => { pending = false; save.disabled = unknown; cancel.disabled = false; });
        };
        modal.showModal();
    }
    deleteActivity(row) {
        const modal = this.dialog('Delete activity?');
        this.mutationForm(modal, 'activity/delete', element('p', `${row.distance} ${row.unit} on ${row.date}. This cannot be undone.`), () => ({ activity_id: row.id, expected_revision: row.revision }), 'Delete activity');
    }
    editActivity(row) {
        const state = this.state, selected = this.runner;
        const modal = this.dialog(row ? 'Edit activity' : 'Log a run');
        const contents = element('div', undefined, 'stack'), basic = element('div', undefined, 'grid');
        const day = input(row ? val(row.date) : state.today, 'date');
        day.required = true;
        day.max = state.today;
        const distance = input(val(row?.distance));
        distance.required = true;
        distance.inputMode = 'decimal';
        distance.pattern = '[0-9]{1,9}(\\.[0-9]{1,3})?';
        distance.placeholder = 'For example, 2.5';
        const pref = `running-log:unit:${this.api.authKey}:${selected.id}`;
        const remembered = readPref(pref);
        const unit = select(UNITS, val(row?.unit) || (Object.hasOwn(UNITS, remembered) ? remembered : selected.entry_unit));
        const kind = select({ training: 'Training', race: 'Race' }, val(row?.activity_type) || 'training');
        const runner = select(Object.fromEntries(state.runners.filter((r) => !r.archived || r.id === selected.id).map((r) => [r.id, r.name])), val(row?.runner_id) || selected.id);
        if (row)
            basic.append(field('Runner', runner));
        basic.append(field('Date', day), field('Distance', distance), field('Unit', unit), field('Activity type', kind));
        contents.append(basic);
        const quick = element('div', undefined, 'row');
        contents.append(quick);
        const sport = select({ '': 'Not specified', ...SPORTS }, val(row?.sport));
        const category = select({ '': 'Not specified', ...Object.fromEntries(state.categories.filter((x) => !x.archived || x.id === row?.category_id).map((x) => [x.id, x.name])) }, val(row?.category_id));
        const race = element('div', undefined, 'grid'), raceSport = field('Race sport', sport);
        const presets = select({ '': 'Custom distance' });
        race.append(raceSport, field('Race distance', presets));
        contents.append(race);
        const details = element('details');
        details.open = Boolean(row);
        const fields = element('div', undefined, 'grid');
        const time = input(val(row?.time), 'time'), duration = input(printDuration(row?.duration_cs));
        duration.placeholder = 'M:SS or H:MM:SS';
        const env = select({ '': 'Not specified', indoor: 'Indoor', outdoor: 'Outdoor' }, val(row?.environment));
        const locationInput = input(val(row?.location)), shoes = input(val(row?.shoes)), racingEvent = input(val(row?.event)), notes = element('textarea');
        notes.value = val(row?.notes);
        notes.maxLength = 2000;
        for (const e of [locationInput, shoes, racingEvent])
            e.maxLength = 160;
        const eventField = field('Race or event name', racingEvent), categoryField = field('Training category', category);
        const trainingSport = select({ '': 'Not specified', ...SPORTS }, val(row?.sport));
        const trainingSportField = field('Training sport', trainingSport);
        fields.append(field('Time of day', time), field('Duration', duration), field('Environment', env), categoryField, trainingSportField, field('Location or route', locationInput), field('Shoes', shoes), eventField, field('Notes', notes));
        details.append(element('summary', 'Optional details'), fields);
        contents.append(details);
        const redraw = () => {
            const isRace = kind.value === 'race';
            race.hidden = !isRace;
            sport.required = isRace;
            categoryField.hidden = trainingSportField.hidden = isRace;
            eventField.hidden = !isRace;
            quick.replaceChildren();
            if (!row && this.cfg?.quick_distances && !isRace) {
                const values = unit.value === 'm' ? ['400', '800', '1600'] : ['1', '2', '3', '5'];
                for (const v of values)
                    quick.append(button(`${v} ${unit.value}`, () => { distance.value = v; }));
            }
            presets.replaceChildren();
            const custom = element('option', 'Custom distance');
            custom.value = '';
            presets.append(custom);
            for (const item of state.presets.filter((x) => !x.archived && x.sport === sport.value)) {
                const opt = element('option', item.name);
                opt.value = item.id;
                presets.append(opt);
            }
        };
        kind.onchange = sport.onchange = unit.onchange = redraw;
        presets.onchange = () => { const p = state.presets.find((x) => x.id === presets.value); if (p?.distance && p.unit) {
            distance.value = p.distance;
            unit.value = p.unit;
        } };
        for (const [key, control] of [['location', locationInput], ['shoes', shoes]]) {
            const list = element('datalist');
            list.id = `running-log-${key}`;
            control.setAttribute('list', list.id);
            contents.append(list);
            let seq = 0;
            control.onfocus = () => {
                const request = ++seq, rid = runner.value;
                void this.api?.read('suggestions', { runner_id: rid, field: key }).then((data) => {
                    if (request !== seq || this.modal !== modal || rid !== runner.value)
                        return;
                    list.replaceChildren(...data.values.map((v) => { const opt = element('option'); opt.value = v; return opt; }));
                }).catch(() => { });
            };
            runner.addEventListener('change', () => { seq++; list.replaceChildren(); });
        }
        redraw();
        this.mutationForm(modal, row ? 'activity/update' : 'activity/create', contents, () => {
            const isRace = kind.value === 'race';
            const activity = { runner_id: runner.value, date: day.value, distance: distance.value, unit: unit.value, activity_type: kind.value,
                time: time.value || null, duration_cs: durationCs(duration.value), environment: env.value || null,
                sport: (isRace ? sport.value : trainingSport.value) || null, category_id: isRace ? null : category.value || null,
                event: isRace ? racingEvent.value.trim() || null : null, location: locationInput.value.trim() || null,
                shoes: shoes.value.trim() || null, notes: notes.value.trim() || null };
            return row ? { activity_id: row.id, expected_revision: row.revision, activity } : { activity };
        }, row ? 'Save changes' : 'Save activity', () => { if (!row)
            writePref(pref, unit.value); });
        (row ? day : distance).focus();
    }
    drawSettings(data) {
        if (!data.admin) {
            this.view.append(element('p', 'Only Home Assistant administrators can change journal settings.'));
            return;
        }
        this.view.append(element('p', 'Household users share access to all activities. Runner selection does not restrict access.', 'muted'), element('p', 'To choose a default runner for a Home Assistant account, open Settings → Devices & services → Running Log → Configure.', 'muted'));
        for (const [family, label] of [['runners', 'Runner'], ['categories', 'Training category'], ['presets', 'Race distance'], ['saved_ranges', 'Saved period']]) {
            const section = element('details');
            section.open = family === 'runners';
            section.append(element('summary', `${label} settings`));
            const add = button(`Add ${label.toLowerCase()}`, () => this.editSetting(family, label));
            add.disabled = !this.validated;
            section.append(add);
            for (const row of data[family]) {
                const line = element('div', undefined, 'row entry');
                line.append(element('span', `${row.name}${row.archived ? ' (archived)' : ''}`));
                const edit = button('Edit', () => this.editSetting(family, label, row));
                edit.disabled = !this.validated;
                line.append(edit);
                section.append(line);
            }
            this.view.append(section);
        }
    }
    editSetting(family, label, row) {
        const modal = this.dialog(`${row ? 'Edit' : 'Add'} ${label.toLowerCase()}`), fields = element('div', undefined, 'grid');
        const name = input(row?.name);
        name.required = true;
        name.maxLength = 80;
        const archived = input('', 'checkbox');
        archived.checked = row?.archived ?? false;
        const arch = field('Archived', archived);
        arch.className = 'inline';
        fields.append(field('Name', name), arch);
        const r = row, p = row, range = row;
        const entryUnit = select(UNITS, r?.entry_unit ?? 'mi'), displayUnit = select({ mi: 'Miles', km: 'Kilometers' }, r?.display_unit ?? 'mi');
        const week = select(WEEKDAYS, String(r?.week_start ?? 1)), color = input(r?.color ?? ''), icon = input(r?.icon ?? '');
        const distance = input(p?.distance ?? ''), unit = select(UNITS, p?.unit ?? 'm'), sport = select(SPORTS, p?.sport ?? 'track');
        if (family === 'runners') {
            color.placeholder = '#2060A0';
            color.pattern = '#[0-9A-Fa-f]{6}';
            icon.placeholder = 'mdi:run';
            icon.pattern = 'mdi:[a-z0-9\\-]{1,60}';
            fields.append(field('Entry unit', entryUnit), field('Mileage display unit', displayUnit), field('Week starts on', week), field('Color (optional)', color), field('Icon (optional)', icon));
        }
        if (family === 'presets') {
            distance.required = true;
            distance.inputMode = 'decimal';
            fields.append(field('Distance', distance), field('Unit', unit), field('Sport', sport));
        }
        const start = input(range?.start, 'date'), end = input(range?.end, 'date');
        start.required = end.required = true;
        const scope = select({ '': 'All runners', ...Object.fromEntries(this.state.runners.map(r => [r.id, r.name])) }, range?.runner_id ?? '');
        if (family === 'saved_ranges')
            fields.append(field('Start date', start), field('End date', end), field('Runner scope', scope));
        this.mutationForm(modal, 'settings/mutate', fields, () => {
            const settings = { name: name.value.trim(), archived: archived.checked };
            if (family === 'runners')
                Object.assign(settings, { entry_unit: entryUnit.value, display_unit: displayUnit.value, week_start: Number(week.value), color: color.value || null, icon: icon.value || null });
            if (family === 'presets')
                Object.assign(settings, { distance: distance.value, unit: unit.value, sport: sport.value });
            if (family === 'saved_ranges')
                Object.assign(settings, { start: start.value, end: end.value, runner_id: scope.value || null });
            return { family, settings, ...(row ? { id: row.id, expected_revision: row.revision } : {}) };
        }, 'Save settings');
        name.focus();
    }
}
// Only plain, absolute HA routes, not URLs, encoded segments or the default-dashboard redirect.
function localDashboardPath(value) {
    return typeof value === 'string' && value.trim() === value && /^\/[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*\/?$/.test(value);
}
function dashboardRoot() {
    // HA resolves the panel before generating its views; use that URL, not the title or a fixed slug.
    const panel = globalThis.location?.pathname.split('/')[1];
    return panel && localDashboardPath(`/${panel}`) ? `/${panel}` : undefined;
}
function shortcut(text, icon, path) {
    return { type: 'shortcut', text, icon, tap_action: { action: 'navigate', navigation_path: path } };
}
class ConfigEditor extends HTMLElement {
    root = this.attachShadow({ mode: 'open' });
    cfg = { type: '' };
    api;
    data;
    disconnect;
    error = '';
    load = 0;
    setConfig(cfg) {
        const previous = this.cfg;
        this.cfg = { ...cfg };
        // HA echoes each config-changed event back through setConfig; keep the text field focused.
        if (cfg.type === 'custom:running-log' && previous.type === cfg.type && previous.kiosk === cfg.kiosk &&
            previous.console_home === cfg.console_home && previous.runner_id === cfg.runner_id)
            return;
        this.render();
    }
    set hass(hass) {
        const next = hass?.user && hass.connection ? client(hass) : undefined;
        if (this.api === next)
            return;
        this.disconnectedCallback();
        this.api = next;
        this.error = '';
        this.render();
        if (this.isConnected)
            this.connectedCallback();
    }
    connectedCallback() {
        if (this.api && !this.disconnect)
            this.disconnect = this.api.listen(() => { this.fetch(); });
        this.fetch();
    }
    disconnectedCallback() {
        this.disconnect?.();
        this.disconnect = undefined;
        this.data = undefined;
        this.load++;
    }
    fetch() {
        const next = this.api;
        if (!next)
            return;
        const id = ++this.load;
        void next.read('bootstrap').then((data) => {
            if (id === this.load && next.accepts(checkedMeta(data))) {
                this.data = data;
                this.error = '';
                this.render();
            }
        }).catch((error) => { if (id === this.load) {
            this.data = undefined;
            this.error = msg(error);
            this.render();
        } });
    }
    change(update, render = true) {
        const config = { ...this.cfg, ...update };
        for (const key of Object.keys(config))
            if (config[key] === undefined)
                delete config[key];
        this.cfg = config;
        this.dispatchEvent(new CustomEvent('config-changed', { detail: { config }, bubbles: true, composed: true }));
        if (render)
            this.render();
    }
    render() {
        const cfg = this.cfg;
        this.root.replaceChildren(element('style', STYLE));
        const box = element('div', undefined, 'stack');
        this.root.append(box);
        if (this.error)
            box.append(element('p', this.error, 'error'));
        if (cfg.type === 'custom:running-log-settings') {
            box.append(element('p', 'Administrators can manage runners, training categories, race distances and saved periods.'));
            return;
        }
        const options = Object.fromEntries((this.data?.runners ?? []).map((r) => [r.id, r.name + (r.archived ? ' (archived)' : '')]));
        if (cfg.runner_id && !options[cfg.runner_id])
            options[cfg.runner_id] = 'Current runner (unavailable)';
        const picker = select({ '': 'Choose per user', ...options }, cfg.runner_id ?? '');
        picker.onchange = () => this.change({ runner_id: picker.value || undefined });
        box.append(field('Runner', picker));
        if (cfg.type === 'custom:running-log') {
            const kiosk = input('', 'checkbox');
            kiosk.checked = cfg.kiosk === true;
            kiosk.onchange = () => this.change({ kiosk: kiosk.checked || undefined });
            const label = field('Kiosk mode', kiosk);
            label.className = 'inline';
            box.append(label);
            if (!kiosk.checked)
                return;
            const home = input(typeof cfg.console_home === 'string' ? cfg.console_home : '');
            home.placeholder = '/family-console/home';
            home.setAttribute('aria-describedby', 'running-log-console-help');
            const hint = element('p', undefined, 'muted');
            hint.id = 'running-log-console-help';
            hint.setAttribute('aria-live', 'polite');
            const updateHint = () => {
                const valid = localDashboardPath(home.value);
                hint.textContent = valid
                    ? 'Use a different Home Assistant dashboard. The optional Kiosk Mode plugin hides the header and sidebar.'
                    : 'Enter a local path, such as /family-console/home. Until then, the standard dashboard stays active.';
                home.setAttribute('aria-invalid', String(!valid));
            };
            home.oninput = () => { updateHint(); this.change({ console_home: home.value || undefined }, false); };
            updateHint();
            box.append(field('Console Home path', home), hint);
        }
        else if (cfg.type === 'custom:running-log-quick-entry') {
            const quick = input('', 'checkbox');
            quick.checked = cfg.quick_distances ?? false;
            quick.onchange = () => this.change({ quick_distances: quick.checked });
            const label = field('Show quick distance buttons', quick);
            label.className = 'inline';
            box.append(label);
        }
        else if (cfg.type.replace(/^custom:/, '') in TYPES)
            box.append(queryControls(cfg, this.data?.saved_ranges ?? [], value => this.change(value)));
    }
}
class RunningStrategy extends HTMLElement {
    static configRequired = true;
    static getConfigElement() { return document.createElement('running-log-card-editor'); }
    static getCreateSuggestions() { return { title: 'Running Log', icon: 'mdi:run' }; }
    static async generate(config) {
        const card = (type) => ({ type: `custom:${type}`, ...(config.runner_id ? { runner_id: config.runner_id } : {}) });
        const views = [
            { title: 'Overview', path: 'overview', type: 'sections', sections: [{ type: 'grid', cards: [card('running-log-quick-entry'), card('running-log-summary')] }] },
            { title: 'History', path: 'history', type: 'sections', sections: [{ type: 'grid', cards: [card('running-log-history')] }] },
            { title: 'Reports', path: 'reports', type: 'sections', sections: [{ type: 'grid', cards: [card('running-log-details'), card('running-log-trends'), card('running-log-cumulative'), card('running-log-comparison')] }] },
            { title: 'Races', path: 'races', type: 'sections', sections: [{ type: 'grid', cards: [card('running-log-races'), card('running-log-records')] }] },
            { title: 'Settings', path: 'settings', type: 'sections', sections: [{ type: 'grid', cards: [{ type: 'custom:running-log-settings' }] }] },
        ];
        const home = config.console_home;
        const root = config.kiosk === true ? dashboardRoot() : undefined;
        if (!root || !localDashboardPath(home) || `/${home.split('/')[1]}` === root) {
            return { views: views.map(view => ({ ...view, badges: [shortcut('Home', 'mdi:home', '/')] })) };
        }
        const kioskViews = views.filter(view => view.path !== 'settings');
        const icons = { overview: 'mdi:view-dashboard', history: 'mdi:history', reports: 'mdi:chart-bar', races: 'mdi:flag-checkered' };
        return {
            kiosk_mode: { hide_header: true, hide_sidebar: true },
            views: kioskViews.map(view => ({ ...view, ...(view.path === 'reports' ? {
                    // HA clamps the final section's span to the available columns.
                    max_columns: 3,
                    sections: view.sections[0].cards.map(report => report.type === 'custom:running-log-comparison'
                        ? { type: 'grid', column_span: 3, cards: [{ ...report, grid_options: { columns: 'full' } }] }
                        : { type: 'grid', cards: [report] }),
                } : {}), badges: [
                    { ...shortcut('Home', 'mdi:home', home), color: 'secondary-text' },
                    ...kioskViews.map(target => ({
                        ...shortcut(target.title, icons[target.path], `${root}/${target.path}`),
                        color: target === view ? 'primary' : 'secondary-text',
                    })),
                ] })),
        };
    }
}
const host = globalThis;
for (const [type, name] of Object.entries(TYPES)) {
    if (!customElements.get(type))
        customElements.define(type, class extends RunningCard {
        });
    const cards = host.customCards ??= [];
    if (!cards.some((card) => card.type === type))
        cards.push({ type, name, description: name, preview: false });
}
if (!customElements.get('running-log-card-editor'))
    customElements.define('running-log-card-editor', ConfigEditor);
if (!customElements.get('ll-strategy-dashboard-running-log'))
    customElements.define('ll-strategy-dashboard-running-log', RunningStrategy);
const strategies = host.customStrategies ??= [];
if (!strategies.some((item) => item.type === 'running-log' && item.strategyType === 'dashboard')) {
    strategies.push({ type: 'running-log', strategyType: 'dashboard', name: 'Running Log', description: 'Quick entry, activity history, mileage reports and races' });
}
