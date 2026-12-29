/* HA WebSocket ownership. No offline writes or automatic mutation replay. */
export type Model = Record<string, unknown>;
export type Meta = { api_version: 1; today: string; stream_epoch: string; sequence: number };
type Notice = Meta & { kind: string };
export type Connection = {
  readonly connected: boolean;
  subscribeMessage(cb: (event: Notice) => void, message: Model, options: { resubscribe: boolean }): Promise<() => void | Promise<void>>;
  addEventListener(type: string, callback: EventListener): void;
  removeEventListener(type: string, callback: EventListener): void;
};
export type Hass = { user: { id: string }; connection: Connection; callWS<T>(message: Model): Promise<T> };

export function checkedMeta(data: Meta) {
  if (data?.api_version !== 1 || !Number.isSafeInteger(data.sequence) || data.sequence < 0 ||
      typeof data.stream_epoch !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(data.today)) throw new Error('bad response');
  return data;
}
export function confirmedReceipt(result: Meta & { receipt: Model | null }, epoch: string) {
  return checkedMeta(result).stream_epoch === epoch && typeof result.receipt?.data_revision === 'string' && /^\d+$/.test(result.receipt.data_revision);
}

export class Client {
  private inflight = new Map<string, Promise<unknown>>();
  private callbacks = new Set<() => void>();
  private unsub?: () => void | Promise<void>;
  private retry?: number;
  private opening = false;
  private online = true;
  private generation = 0;
  private socketGeneration = 0;
  private retired = false;
  connected = false;
  latest?: Meta;
  readonly authKey: string;

  constructor(public hass: Hass) { this.authKey = hass.user.id; }

  private changed() { this.inflight.clear(); for (const cb of this.callbacks) cb(); }
  private cancel(fn?: () => void | Promise<void>, socket = this.socketGeneration) {
    if (fn) void Promise.resolve().then(() => {
      if (this.online && this.hass.connection.connected && socket === this.socketGeneration) return fn();
    }).catch(() => { /* HA may have removed this ID already. */ });
  }
  private stop(cancel: boolean) {
    this.generation++;
    this.opening = false;
    if (cancel) this.cancel(this.unsub);
    this.unsub = undefined;
    if (this.retry !== undefined) window.clearTimeout(this.retry);
    this.retry = undefined;
    this.connected = false;
    this.latest = undefined;
    this.changed();
  }
  private drop = () => { this.socketGeneration++; this.online = false; this.stop(false); };
  private ready = () => { this.socketGeneration++; this.online = true; this.stop(false); this.refresh(); };
  private wake = () => { if (document.visibilityState !== 'hidden') this.refresh(); };

  listen(cb: () => void) {
    this.callbacks.add(cb);
    if (this.callbacks.size === 1 && !this.retired) {
      this.online = this.hass.connection.connected;
      this.hass.connection.addEventListener('disconnected', this.drop);
      this.hass.connection.addEventListener('ready', this.ready);
      window.addEventListener('focus', this.wake);
      document.addEventListener('visibilitychange', this.wake);
      void this.subscribe();
    }
    return () => { this.callbacks.delete(cb); if (!this.callbacks.size) this.detach(); };
  }
  private detach() {
    this.stop(this.online);
    this.hass.connection.removeEventListener('disconnected', this.drop);
    this.hass.connection.removeEventListener('ready', this.ready);
    window.removeEventListener('focus', this.wake);
    document.removeEventListener('visibilitychange', this.wake);
  }
  retire() { this.retired = true; this.detach(); }

  private schedule() {
    if (!this.retired && this.online && this.callbacks.size && this.retry === undefined) {
      this.retry = window.setTimeout(() => { this.retry = undefined; void this.subscribe(); }, 2000);
    }
  }
  private async subscribe() {
    if (this.retired || !this.online || !this.hass.connection.connected || this.opening || this.unsub || !this.callbacks.size) return;
    if (this.retry !== undefined) window.clearTimeout(this.retry);
    this.retry = undefined;
    const generation = this.generation, socket = this.socketGeneration;
    this.opening = true;
    try {
      const cancel = await this.hass.connection.subscribeMessage((event) => {
        if (generation !== this.generation) return;
        try { checkedMeta(event); } catch { this.stop(true); this.schedule(); return; }
        if (this.latest && (this.latest.stream_epoch !== event.stream_epoch || this.latest.sequence > event.sequence)) return;
        if (event.kind === 'unavailable') { this.stop(true); this.schedule(); return; }
        if (this.latest?.sequence === event.sequence) return;
        this.latest = event;
        this.changed();
      }, { type: 'running_log/subscribe', api_version: 1 }, { resubscribe: false });
      if (generation !== this.generation) { this.cancel(cancel, socket); return; }
      this.unsub = cancel;
      this.connected = true;
      this.changed();
    } catch (error) {
      if (generation !== this.generation) return;
      this.stop(false);
      if ((error as { code?: string } | null)?.code !== 'unauthorized') this.schedule();
    } finally {
      if (generation === this.generation) this.opening = false;
    }
  }
  refresh() { void this.subscribe(); this.changed(); }
  accepts(data: Meta) {
    return !this.latest || (this.latest.stream_epoch === data.stream_epoch && this.latest.sequence <= data.sequence);
  }
  read<T>(op: string, body: Model = {}): Promise<T> {
    if (this.retired || !this.online) return Promise.reject({ code: 'unavailable' });
    const key = `${op}:${JSON.stringify(body)}`;
    const old = this.inflight.get(key);
    if (old) return old as Promise<T>;
    const generation = this.generation;
    const next = this.hass.callWS<T>({ type: `running_log/${op}`, api_version: 1, body }).then(data => {
      if (generation !== this.generation || this.retired) throw Error('obsolete response');
      return data;
    });
    this.inflight.set(key, next);
    const forget = () => { if (this.inflight.get(key) === next) this.inflight.delete(key); };
    void next.then(forget, forget);
    return next;
  }
  async write(op: string, body: Model, epoch: string) {
    // HA's library can queue a new call during reconnect after suspend. Do not
    // hand off writes even in the gap before its disconnected event is delivered.
    if (!this.connected || !this.hass.connection.connected || this.retired) throw { code: 'unavailable' };
    if (this.latest && this.latest.stream_epoch !== epoch) throw { code: 'stale_session' };
    const generation = this.generation;
    const receipt = await this.hass.callWS<Model>({ type: `running_log/${op}`, api_version: 1, body, stream_epoch: epoch });
    if (generation !== this.generation || this.retired || receipt?.stream_epoch !== epoch ||
        receipt.api_version !== 1 || typeof receipt.data_revision !== 'string' || !/^\d+$/.test(receipt.data_revision)) {
      throw Error('unable to verify acknowledgement');
    }
    return receipt;
  }
}
const clients = new WeakMap<Connection, Client>();
export function client(hass: Hass) {
  let current = clients.get(hass.connection);
  if (current?.authKey !== hass.user.id) {
    current?.retire();
    current = new Client(hass);
    clients.set(hass.connection, current);
  }
  current.hass = hass;
  return current;
}
