export function checkedMeta(data) {
    if (data?.api_version !== 1 || !Number.isSafeInteger(data.sequence) || data.sequence < 0 ||
        typeof data.stream_epoch !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(data.today))
        throw new Error('bad response');
    return data;
}
export function confirmedReceipt(result, epoch) {
    return checkedMeta(result).stream_epoch === epoch && typeof result.receipt?.data_revision === 'string' && /^\d+$/.test(result.receipt.data_revision);
}
export class Client {
    hass;
    inflight = new Map();
    callbacks = new Set();
    unsub;
    retry;
    opening = false;
    online = true;
    generation = 0;
    socketGeneration = 0;
    retired = false;
    connected = false;
    latest;
    authKey;
    constructor(hass) {
        this.hass = hass;
        this.authKey = hass.user.id;
    }
    changed() { this.inflight.clear(); for (const cb of this.callbacks)
        cb(); }
    cancel(fn, socket = this.socketGeneration) {
        if (fn)
            void Promise.resolve().then(() => {
                if (this.online && this.hass.connection.connected && socket === this.socketGeneration)
                    return fn();
            }).catch(() => { });
    }
    stop(cancel) {
        this.generation++;
        this.opening = false;
        if (cancel)
            this.cancel(this.unsub);
        this.unsub = undefined;
        if (this.retry !== undefined)
            window.clearTimeout(this.retry);
        this.retry = undefined;
        this.connected = false;
        this.latest = undefined;
        this.changed();
    }
    drop = () => { this.socketGeneration++; this.online = false; this.stop(false); };
    ready = () => { this.socketGeneration++; this.online = true; this.stop(false); this.refresh(); };
    wake = () => { if (document.visibilityState !== 'hidden')
        this.refresh(); };
    listen(cb) {
        this.callbacks.add(cb);
        if (this.callbacks.size === 1 && !this.retired) {
            this.online = this.hass.connection.connected;
            this.hass.connection.addEventListener('disconnected', this.drop);
            this.hass.connection.addEventListener('ready', this.ready);
            window.addEventListener('focus', this.wake);
            document.addEventListener('visibilitychange', this.wake);
            void this.subscribe();
        }
        return () => { this.callbacks.delete(cb); if (!this.callbacks.size)
            this.detach(); };
    }
    detach() {
        this.stop(this.online);
        this.hass.connection.removeEventListener('disconnected', this.drop);
        this.hass.connection.removeEventListener('ready', this.ready);
        window.removeEventListener('focus', this.wake);
        document.removeEventListener('visibilitychange', this.wake);
    }
    retire() { this.retired = true; this.detach(); }
    schedule() {
        if (!this.retired && this.online && this.callbacks.size && this.retry === undefined) {
            this.retry = window.setTimeout(() => { this.retry = undefined; void this.subscribe(); }, 2000);
        }
    }
    async subscribe() {
        if (this.retired || !this.online || !this.hass.connection.connected || this.opening || this.unsub || !this.callbacks.size)
            return;
        if (this.retry !== undefined)
            window.clearTimeout(this.retry);
        this.retry = undefined;
        const generation = this.generation, socket = this.socketGeneration;
        this.opening = true;
        try {
            const cancel = await this.hass.connection.subscribeMessage((event) => {
                if (generation !== this.generation)
                    return;
                try {
                    checkedMeta(event);
                }
                catch {
                    this.stop(true);
                    this.schedule();
                    return;
                }
                if (this.latest && (this.latest.stream_epoch !== event.stream_epoch || this.latest.sequence > event.sequence))
                    return;
                if (event.kind === 'unavailable') {
                    this.stop(true);
                    this.schedule();
                    return;
                }
                if (this.latest?.sequence === event.sequence)
                    return;
                this.latest = event;
                this.changed();
            }, { type: 'running_log/subscribe', api_version: 1 }, { resubscribe: false });
            if (generation !== this.generation) {
                this.cancel(cancel, socket);
                return;
            }
            this.unsub = cancel;
            this.connected = true;
            this.changed();
        }
        catch (error) {
            if (generation !== this.generation)
                return;
            this.stop(false);
            if (error?.code !== 'unauthorized')
                this.schedule();
        }
        finally {
            if (generation === this.generation)
                this.opening = false;
        }
    }
    refresh() { void this.subscribe(); this.changed(); }
    accepts(data) {
        return !this.latest || (this.latest.stream_epoch === data.stream_epoch && this.latest.sequence <= data.sequence);
    }
    read(op, body = {}) {
        if (this.retired || !this.online)
            return Promise.reject({ code: 'unavailable' });
        const key = `${op}:${JSON.stringify(body)}`;
        const old = this.inflight.get(key);
        if (old)
            return old;
        const generation = this.generation;
        const next = this.hass.callWS({ type: `running_log/${op}`, api_version: 1, body }).then(data => {
            if (generation !== this.generation || this.retired)
                throw Error('obsolete response');
            return data;
        });
        this.inflight.set(key, next);
        const forget = () => { if (this.inflight.get(key) === next)
            this.inflight.delete(key); };
        void next.then(forget, forget);
        return next;
    }
    async write(op, body, epoch) {
        // HA's library can queue a new call during reconnect after suspend. Do not
        // hand off writes even in the gap before its disconnected event is delivered.
        if (!this.connected || !this.hass.connection.connected || this.retired)
            throw { code: 'unavailable' };
        if (this.latest && this.latest.stream_epoch !== epoch)
            throw { code: 'stale_session' };
        const generation = this.generation;
        const receipt = await this.hass.callWS({ type: `running_log/${op}`, api_version: 1, body, stream_epoch: epoch });
        if (generation !== this.generation || this.retired || receipt?.stream_epoch !== epoch ||
            receipt.api_version !== 1 || typeof receipt.data_revision !== 'string' || !/^\d+$/.test(receipt.data_revision)) {
            throw Error('unable to verify acknowledgement');
        }
        return receipt;
    }
}
const clients = new WeakMap();
export function client(hass) {
    let current = clients.get(hass.connection);
    if (current?.authKey !== hass.user.id) {
        current?.retire();
        current = new Client(hass);
        clients.set(hass.connection, current);
    }
    current.hass = hass;
    return current;
}
