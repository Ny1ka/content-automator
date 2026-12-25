import { RpcClient, RpcError } from './rpc';
import { fakeState, fakeWebSocketClass } from '../../tests/fakeDaemon';

const info = { url: 'ws://127.0.0.1:4242', token: 'tok' };
const flush = () => new Promise((r) => setTimeout(r, 5));

describe('RpcClient', () => {
  it('offers ca.v1 plus the token subprotocol and round-trips calls', async () => {
    const st = fakeState();
    const WS = fakeWebSocketClass(st);
    const c = new RpcClient(async () => info, { WebSocket: WS as unknown as typeof WebSocket });
    const states: string[] = [];
    c.onState((s) => states.push(s));
    c.start();
    await flush();
    expect(WS.instances[0]!.protocols).toEqual(['ca.v1', 'ca.token.tok']);
    expect(states).toEqual(['connecting', 'open']);
    expect((await c.call('settings.get')).resource_mode).toBe('balanced');
    await expect(c.call('settings.set', { nope: 1 } as never)).rejects.toMatchObject({ code: -32602 });
    c.stop();
  });

  it('delivers job events and rejects calls while disconnected', async () => {
    const WS = fakeWebSocketClass(fakeState());
    const c = new RpcClient(async () => info, { WebSocket: WS as unknown as typeof WebSocket });
    await expect(c.call('ping')).rejects.toBeInstanceOf(RpcError);
    const seen: number[] = [];
    c.onEvent((e) => seen.push(e.seq));
    c.start();
    await flush();
    WS.instances[0]!.emit('job.event', { seq: 7, job_id: 'a', type: 'progress', data: {}, ts: 0 });
    expect(seen).toEqual([7]);
    c.stop();
  });

  it('reconnects with fresh discovery after the daemon goes away', async () => {
    const WS = fakeWebSocketClass(fakeState());
    let n = 0;
    const discover = vi.fn(async () => ({ ...info, url: `ws://127.0.0.1:${4000 + n++}` }));
    const c = new RpcClient(discover, { WebSocket: WS as unknown as typeof WebSocket, maxBackoffMs: 10 });
    c.start();
    await flush();
    WS.instances[0]!.close();
    await new Promise((r) => setTimeout(r, 40));
    expect(WS.instances.length).toBeGreaterThanOrEqual(2);
    expect(WS.instances[1]!.url).toBe('ws://127.0.0.1:4001');
    expect(c.state).toBe('open');
    c.stop();
  });

  it('keeps retrying while no daemon is found', async () => {
    const discover = vi.fn(async () => null);
    const c = new RpcClient(discover, { maxBackoffMs: 5 });
    c.start();
    await new Promise((r) => setTimeout(r, 40));
    expect(discover.mock.calls.length).toBeGreaterThan(2);
    expect(c.state).toBe('closed');
    c.stop();
  });
});
