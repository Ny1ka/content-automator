import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RpcClient } from '../api/rpc';
import { fakeState, fakeWebSocketClass, job, type FakeState } from '../../tests/fakeDaemon';
import { App } from './App';
import { DaemonProvider } from './daemon';
import { TwitchSection } from '../settings/TwitchSection';

function mount(st: FakeState) {
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
  render(<App client={client} />);
  return { WS, client };
}
const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole('button', { name }));

describe('panel shell', () => {
  it('says the engine isn’t running when none is found', async () => {
    const client = new RpcClient(async () => null, { maxBackoffMs: 50 });
    render(<App client={client} />);
    expect(await screen.findByRole('heading', { name: 'The editor isn’t running' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    act(() => client.stop());
  });

  it('writes settings through the daemon and asks before clearing storage', async () => {
    const st = fakeState();
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Settings' }));
    await userEvent.click(await screen.findByRole('button', { name: /^Memes and media/ }));
    await userEvent.click(await screen.findByRole('switch', { name: 'Wikimedia Commons' }));
    expect(st.settings.media_sources.commons).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    await userEvent.click(await screen.findByRole('button', { name: /^This Mac/ }));
    await userEvent.click(screen.getByRole('radio', { name: 'Fast' }));
    expect(st.settings.resource_mode).toBe('fast');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Clear' })).toBeEnabled());
    await userEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(st.calls.some((c) => c.method === 'storage.clear')).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Clear 665 MB' }));
    expect(await screen.findByText('Cleared 665 MB.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    expect(screen.getByRole('heading', { name: 'What do you want to edit?' })).toBeInTheDocument();
  });

  it('sets up media: library rescan, picture search, and a source key kept in the Keychain', async () => {
    const st = fakeState();
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Settings' }));
    await userEvent.click(await screen.findByRole('button', { name: /^Memes and media/ }));
    expect(await screen.findByText('Library: 23 files')).toBeInTheDocument();
    expect(screen.getByText('9 memes · 12 reactions · 2 images')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Rescan' }));
    expect(st.calls.some((c) => c.method === 'media.scan')).toBe(true);
    expect(await screen.findByText(/^110 MB · Without it/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Download Picture search' }));
    expect(await screen.findByRole('progressbar', { name: 'Downloading' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Stop downloading Picture search' }));
    expect(st.calls.some((c) => c.method === 'jobs.cancel')).toBe(true);
    await userEvent.click(screen.getByRole('switch', { name: 'Pexels' }));
    const field = await screen.findByLabelText('Pexels key');
    expect(field).toHaveAttribute('type', 'password');
    await userEvent.type(field, 'abcdefghijklmnop1234');
    await userEvent.click(screen.getByRole('button', { name: 'Save key' }));
    expect(st.media.keys.pexels).toBe(true);
    expect(await screen.findByText(/Key saved in the Keychain/)).toBeInTheDocument();
    expect(st.calls.find((c) => c.method === 'media.setKey')?.params).toEqual({ source: 'pexels', key: 'abcdefghijklmnop1234' });
    await userEvent.click(screen.getByRole('button', { name: 'Remove Pexels key' }));
    expect(st.media.keys.pexels).toBe(false);
  });
});

describe('first run', () => {
  const fresh = (over: Partial<FakeState> = {}) => {
    const st = fakeState(over);
    st.settings.first_run_done = false;
    Object.assign(st.ai.tier2, { available: false, using: null });
    return st;
  };

  it('is the first chat: Resolve, folders, models, a style, then the box', async () => {
    const st = fresh({ resolve: { state: 'offline' } });
    mount(st);
    expect(await screen.findByText(/I can’t reach DaVinci Resolve\. You don’t need it/)).toBeInTheDocument();
    await press('Continue');
    expect(await screen.findByText('14 recordings in it')).toBeInTheDocument();
    await press('Continue');
    expect(await screen.findByRole('button', { name: 'Download Speech to text' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Download Qwen3.5 9B' })).toBeInTheDocument();
    expect(screen.getByText(/I’ll look for your streams in Movies/)).toBeInTheDocument(); // what was settled stays
    await press('Continue');
    await press(/^Square short/);
    await press('Back');
    await press('Continue');
    expect(screen.getByRole('button', { name: /^Square short/ })).toHaveAttribute('aria-pressed', 'true');
    await press('Start');
    expect(st.settings).toMatchObject({ first_run_done: true, default_preset: 'shorts_1x1' });
    expect(await screen.findByRole('heading', { name: 'What do you want to edit?' })).toBeInTheDocument();
  });

  it('can be skipped at once, and changes nothing', async () => {
    const st = fresh();
    const before = structuredClone(st.settings);
    mount(st);
    await press('Skip setup');
    expect(await screen.findByRole('heading', { name: 'What do you want to edit?' })).toBeInTheDocument();
    expect(st.settings).toEqual({ ...before, first_run_done: true });
  });

  it('leaves the bigger model out on a Mac that can’t run it', async () => {
    const st = fresh();
    st.ai.tier2.supported = false;
    mount(st);
    await press('Continue');
    await press('Continue');
    expect(await screen.findByText('Speech to text')).toBeInTheDocument();
    expect(screen.queryByText('Qwen3.5 9B')).toBeNull();
  });

  it('downloads a model while you go on, can stop it, and says when one failed', async () => {
    const st = fresh();
    mount(st);
    await press('Continue');
    await press('Continue');
    await press('Download Speech to text');
    expect(await screen.findByRole('progressbar', { name: 'Downloading' })).toHaveAttribute('aria-valuenow', '20');
    expect(screen.getByRole('button', { name: 'Continue' })).toBeEnabled();
    await press('Stop downloading Speech to text');
    expect(st.calls.find((c) => c.method === 'jobs.cancel')?.params).toEqual({ id: st.jobs[0]!.id });
    st.jobs = [job({ id: 'f', kind: 'tier2.install', params: {}, state: 'failed', error: 'RuntimeError: No space left on device', updated_at: Date.now() / 1000 })];
    await press('Back');
    await press('Continue');
    expect(await screen.findByText('The download stopped: No space left on device')).toBeInTheDocument();
  });

  it('can stop a download until it’s over: behind newer jobs, and with its files already there', async () => {
    const st = fresh();
    st.ai.speech!.available = true;
    const newer = Array.from({ length: 30 }, (_, i) => job({ id: `n${i}`, kind: 'index', params: {}, state: 'done' }));
    st.jobs = [...newer, job({ id: 'mine', kind: 'speech.install', params: {}, state: 'running', progress: 0.9 })];
    mount(st);
    await press('Continue');
    await press('Continue');
    await press('Stop downloading Speech to text');
    expect(st.calls.find((c) => c.method === 'jobs.cancel')?.params).toEqual({ id: 'mine' });
  });
});

describe('twitch', () => {
  function mountTwitch(st: FakeState) {
    const WS = fakeWebSocketClass(st);
    const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
    render(
      <DaemonProvider client={client}>
        <TwitchSection pollMs={20} />
      </DaemonProvider>,
    );
  }

  it('connects with a device code and disconnects', async () => {
    const st = fakeState();
    st.twitchWaits = true;
    mountTwitch(st);
    const connect = await screen.findByRole('button', { name: 'Connect Twitch' });
    expect(screen.queryByLabelText('Client ID')).not.toBeInTheDocument(); // asked for only once you connect
    await userEvent.click(connect);
    expect(connect).toBeDisabled();
    await userEvent.type(await screen.findByLabelText('Client ID'), 'abcdefghij0123456789abcdefghij');
    await userEvent.click(connect);
    expect(st.calls.find((c) => c.method === 'twitch.connectStart')?.params).toEqual({ client_id: 'abcdefghij0123456789abcdefghij' });
    expect(screen.getByText('WDJB-MJHT')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Open twitch.tv/activate' }));
    expect(st.calls.some((c) => c.method === 'twitch.openActivate')).toBe(true);
    st.twitchWaits = false; // approved
    expect(await screen.findByText('Connected as nyika')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Disconnect' }));
    expect(await screen.findByText('Not connected')).toBeInTheDocument();
    expect(screen.queryByLabelText('Client ID')).toBeNull(); // the client ID is kept
  });
});
