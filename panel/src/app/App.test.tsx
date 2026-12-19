import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RpcClient } from '../api/rpc';
import { fakeState, fakeWebSocketClass, job, type FakeState } from '../../tests/fakeDaemon';
import { App } from './App';
import { PanelHeader, SettingRow, Toggle } from '../ui';

function mount(st: FakeState) {
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
  render(<App client={client} />);
  return { WS, client };
}

describe('new components', () => {
  it('SettingRow names its Toggle by the row label and hint', () => {
    render(<SettingRow label="Pexels" hint="Stock video" control={<Toggle />} />);
    const sw = screen.getByRole('switch', { name: 'Pexels' });
    expect(sw).toHaveAccessibleDescription('Stock video');
  });

  it('PanelHeader with onBack shows Back and hides the connection badge', async () => {
    const back = vi.fn();
    render(<PanelHeader title="Settings" onBack={back} />);
    expect(screen.queryByText('Resolve connected')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    expect(back).toHaveBeenCalled();
  });
});

describe('panel shell', () => {
  it('says the engine is unreachable when no daemon is found', async () => {
    const client = new RpcClient(async () => null, { maxBackoffMs: 50 });
    render(<App client={client} />);
    expect(await screen.findByText('Can’t reach the engine')).toBeInTheDocument();
    act(() => client.stop());
  });

  it('shows live Resolve status and the job queue, and cancels a job', async () => {
    const st = fakeState({ jobs: [job({ id: 'r1', state: 'running', stage: 'index:vision', progress: 0.8, eta_s: 120 }), job({ id: 'd1', state: 'done', params: { vod: '/m/old.mp4' } })] });
    mount(st);
    expect(await screen.findByText('Resolve connected')).toBeInTheDocument();
    const running = (await screen.findByText('Index · 2026-12-18 stream.mp4')).closest('article')!;
    expect(within(running).getByText('2 min left')).toBeInTheDocument();
    await userEvent.click(within(running).getByRole('button', { name: 'Cancel' }));
    expect(st.calls.some((c) => c.method === 'jobs.cancel' && c.params.id === 'r1')).toBe(true);
    expect(screen.getByText('Index · old.mp4')).toBeInTheDocument();
  });

  it('indexes a VOD from the New job list', async () => {
    const st = fakeState();
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Index a VOD' }));
    const row = (await screen.findByText('RANKING STREAMERS.mp4')).closest('.ca-setting')!;
    await userEvent.click(within(row as HTMLElement).getByRole('button', { name: 'Index' }));
    expect(st.calls.find((c) => c.method === 'index.submit')?.params.vod).toBe('/Users/me/Movies/RANKING STREAMERS.mp4');
    expect(await screen.findByText('Index · RANKING STREAMERS.mp4')).toBeInTheDocument();
  });

  it('writes settings through the daemon and asks before clearing storage', async () => {
    const st = fakeState();
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Settings' }));
    await userEvent.click(await screen.findByRole('switch', { name: 'Wikimedia Commons' }));
    expect(st.settings.media_sources.commons).toBe(true);
    await userEvent.click(screen.getByRole('radio', { name: 'Fast' }));
    expect(st.settings.resource_mode).toBe('fast');
    await userEvent.click(await screen.findByRole('button', { name: 'Clear 665 MB' }));
    expect(st.calls.some((c) => c.method === 'storage.clear')).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(await screen.findByText('Cleared 665 MB.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Back to the panel' }));
    expect(screen.getByRole('tablist')).toBeInTheDocument();
  });

  it('runs first run: headless, folders, skip the model, pick a preset', async () => {
    const st = fakeState({ resolve: { state: 'offline' } });
    st.settings.first_run_done = false;
    st.ai.tier2.available = false;
    mount(st);
    expect(await screen.findByText('Can’t reach DaVinci Resolve')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Keep going headless' }));
    expect(st.settings.headless).toBe(true);
    expect(await screen.findByText('Found 14 recordings here')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('button', { name: 'Download 2.4 GB' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }));
    await userEvent.click(screen.getByRole('button', { name: /Shorts 1:1/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Use Shorts 1:1' }));
    expect(st.settings).toMatchObject({ first_run_done: true, default_preset: 'shorts_1x1' });
    expect(await screen.findByRole('tablist')).toBeInTheDocument();
    expect(screen.getByText('Headless')).toBeInTheDocument();
  });

  it('starts the model download from first run and shows its progress', async () => {
    const st = fakeState();
    st.settings.first_run_done = false;
    st.ai.tier2.available = false;
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Continue' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Continue' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Download 2.4 GB' }));
    expect(await screen.findByText('Downloading')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Continue in background' })).toBeInTheDocument();
  });
});
