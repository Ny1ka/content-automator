import type { ChatEvent } from '../chat/types';
import type { EngineNotice, JobEvent, Method, Methods } from './types';

export type ConnState = 'idle' | 'connecting' | 'open' | 'closed';

export class RpcError extends Error {
  constructor(
    readonly code: number,
    message: string,
  ) {
    super(message);
    this.name = 'RpcError';
  }
}

export interface DaemonInfo {
  url: string;
  token: string;
}

type Pending = { resolve: (v: unknown) => void; reject: (e: Error) => void; timer: ReturnType<typeof setTimeout> };
type WsCtor = new (url: string, protocols?: string | string[]) => WebSocket;

export const SUBPROTOCOL = 'ca.v1';
export const tokenProtocol = (token: string) => `ca.token.${token}`;

/**
 * JSON-RPC 2.0 over WebSocket to the engine daemon (127.0.0.1 only).
 * The token rides as a subprotocol because browsers can't set headers on a WebSocket (ADR 0013).
 * Reconnects with backoff; `discover` is asked again on every attempt, since the daemon's port
 * changes when it restarts.
 */
export class RpcClient {
  private ws: WebSocket | null = null;
  private ids = 1;
  private pending = new Map<number, Pending>();
  private eventListeners = new Set<(e: JobEvent) => void>();
  private chatListeners = new Set<(e: ChatEvent) => void>();
  private noticeListeners = new Set<(n: EngineNotice) => void>();
  private settingsListeners = new Set<() => void>();
  private stateListeners = new Set<(s: ConnState) => void>();
  private retry = 0;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private stopped = false;
  state: ConnState = 'idle';

  constructor(
    private readonly discover: () => Promise<DaemonInfo | null>,
    private readonly opts: { WebSocket?: WsCtor; timeoutMs?: number; maxBackoffMs?: number } = {},
  ) {}

  start(): void {
    this.stopped = false;
    void this.open();
  }

  stop(): void {
    this.stopped = true;
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.ws?.close();
    this.ws = null;
    this.setState('closed');
  }

  onEvent(fn: (e: JobEvent) => void): () => void {
    this.eventListeners.add(fn);
    return () => this.eventListeners.delete(fn);
  }

  onChat(fn: (e: ChatEvent) => void): () => void {
    this.chatListeners.add(fn);
    return () => this.chatListeners.delete(fn);
  }

  /** A setting or a style changed, here or from the chat. */
  onSettings(fn: () => void): () => void {
    this.settingsListeners.add(fn);
    return () => this.settingsListeners.delete(fn);
  }

  onNotice(fn: (n: EngineNotice) => void): () => void {
    this.noticeListeners.add(fn);
    return () => this.noticeListeners.delete(fn);
  }

  onState(fn: (s: ConnState) => void): () => void {
    this.stateListeners.add(fn);
    return () => this.stateListeners.delete(fn);
  }

  call<M extends Method>(method: M, params?: Methods[M][0]): Promise<Methods[M][1]> {
    const ws = this.ws;
    if (!ws || this.state !== 'open') return Promise.reject(new RpcError(-32000, 'not connected to the engine'));
    const id = this.ids++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new RpcError(-32001, `${method} timed out`));
      }, this.opts.timeoutMs ?? 30_000);
      this.pending.set(id, { resolve: resolve as (v: unknown) => void, reject, timer });
      ws.send(JSON.stringify({ jsonrpc: '2.0', id, method, params: params ?? {} }));
    });
  }

  private setState(s: ConnState) {
    if (s === this.state) return;
    this.state = s;
    for (const fn of this.stateListeners) fn(s);
  }

  private async open(): Promise<void> {
    if (this.stopped) return;
    this.setState('connecting');
    let info: DaemonInfo | null = null;
    try {
      info = await this.discover();
    } catch {
      info = null;
    }
    if (this.stopped) return;
    if (!info) return this.scheduleRetry();
    const Ctor = this.opts.WebSocket ?? WebSocket;
    let ws: WebSocket;
    try {
      ws = new Ctor(info.url, [SUBPROTOCOL, tokenProtocol(info.token)]);
    } catch {
      return this.scheduleRetry();
    }
    this.ws = ws;
    ws.onopen = () => {
      this.retry = 0;
      this.setState('open');
    };
    ws.onmessage = (ev: MessageEvent) => this.receive(String(ev.data));
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.failPending();
      this.scheduleRetry();
    };
    ws.onerror = () => ws.close();
  }

  private scheduleRetry() {
    this.setState('closed');
    if (this.stopped) return;
    const delay = Math.min(this.opts.maxBackoffMs ?? 8000, 500 * 2 ** this.retry++);
    this.retryTimer = setTimeout(() => void this.open(), delay);
  }

  private failPending() {
    for (const [, p] of this.pending) {
      clearTimeout(p.timer);
      p.reject(new RpcError(-32000, 'lost the connection to the engine'));
    }
    this.pending.clear();
  }

  private receive(raw: string) {
    let msg: { id?: number; result?: unknown; error?: { code: number; message: string }; method?: string; params?: unknown };
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }
    if (msg.method === 'job.event') {
      for (const fn of this.eventListeners) fn(msg.params as JobEvent);
      return;
    }
    if (msg.method === 'chat.event') {
      for (const fn of this.chatListeners) fn(msg.params as ChatEvent);
      return;
    }
    if (msg.method === 'settings.event') {
      for (const fn of this.settingsListeners) fn();
      return;
    }
    if (msg.method === 'notify') {
      for (const fn of this.noticeListeners) fn(msg.params as EngineNotice);
      return;
    }
    if (typeof msg.id !== 'number') return;
    const p = this.pending.get(msg.id);
    if (!p) return;
    this.pending.delete(msg.id);
    clearTimeout(p.timer);
    if (msg.error) p.reject(new RpcError(msg.error.code, msg.error.message));
    else p.resolve(msg.result);
  }
}
