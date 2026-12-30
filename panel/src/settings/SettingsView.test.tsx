import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { fakeState, fakeWebSocketClass, job, learnedPreset, type FakeState } from '../../tests/fakeDaemon';
import { RpcClient } from '../api/rpc';
import { App } from '../app/App';

const clientFor = (st: FakeState, WS = fakeWebSocketClass(st)) =>
  new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });

function mount(st: FakeState) {
  window.location.hash = '#/window'; // free, so Appearance counts
  const WS = fakeWebSocketClass(st);
  render(<App client={clientFor(st, WS)} />);
  return WS;
}

const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole('button', { name }));
const flip = async (name: string) => userEvent.click(await screen.findByRole('switch', { name }));
const calls = (st: FakeState, method: string) => st.calls.filter((c) => c.method === method).map((c) => c.params);
const withStyle = () => {
  const st = fakeState();
  st.presets.push(learnedPreset());
  return st;
};
async function openStyle(st: FakeState) {
  const WS = mount(st);
  await press('Settings');
  await press(/^Usual style/);
  await press('Open Funny short');
  await screen.findByRole('switch', { name: 'Usual style' });
  return WS;
}

afterEach(() => {
  window.location.hash = '';
});

describe('settings', () => {
  it('opens on nine rows that say what is set, and each page goes back to them', async () => {
    mount(withStyle());
    await press('Settings');
    expect(await screen.findByRole('button', { name: /^Usual style.*Vertical short/ })).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /^DaVinci Resolve.*Connected/ })).toBeInTheDocument();
    for (const [row, title] of [
      [/^Usual style/, 'Usual style'],
      [/^What edits include/, 'What edits include'],
      [/^Folders/, 'Folders'],
      [/^Memes and media/, 'Memes and media'],
      [/^Twitch/, 'Twitch'],
      [/^DaVinci Resolve/, 'DaVinci Resolve'],
      [/^Appearance/, 'Appearance'],
      [/^This Mac/, 'This Mac'],
    ] as const) {
      await press(row);
      expect(screen.getByRole('heading', { name: title })).toBeInTheDocument();
      await press('Back');
    }
    await flip('Pause while I’m live');
    expect(await screen.findByRole('switch', { name: 'Pause while I’m live' })).not.toBeChecked();
  });

  it('picks the usual style, or none', async () => {
    const st = withStyle();
    mount(st);
    await press('Settings');
    await press(/^Usual style/);
    await press(/^Funny short/);
    expect(await screen.findByRole('button', { name: /^Funny short/, pressed: true })).toBeInTheDocument();
    expect(st.settings.default_preset).toBe('funny_short');
    await press(/^No style/);
    expect(await screen.findByRole('button', { name: /^No style/, pressed: true })).toBeInTheDocument();
    expect(st.settings.default_preset).toBe('none');
  });

  it('keeps what edits include in the settings, or in the usual style when it’s your own', async () => {
    const st = withStyle();
    mount(st);
    await press('Settings');
    await press(/^What edits include/);
    const captions = await screen.findByRole('switch', { name: 'Captions' });
    expect(captions).toBeChecked(); // what the built-in style does
    await userEvent.click(captions);
    expect(st.settings.include.captions).toBe('off');
    expect(calls(st, 'presets.update')).toEqual([]);
    await press('Back');

    await press(/^Usual style/);
    await press(/^Funny short/);
    await press('Back');
    await press(/^What edits include/);
    expect(await screen.findByText('For your usual style')).toBeInTheDocument();
    await flip('Memes and pictures');
    expect(calls(st, 'presets.update')).toEqual([{ slug: 'funny_short', patch: { inserts: { enabled: true } } }]);
    expect(st.settings.include.pictures).toBe('auto');
  });

  it('offers what Resolve can do when it’s open, and when it’s closed', async () => {
    const st = fakeState();
    mount(st);
    await press('Settings');
    await press(/^DaVinci Resolve/);
    await flip('Open edits in Resolve');
    expect(st.settings.resolve.open_edits).toBe(false);
    st.resolve = { state: 'offline' };
    await press('Back');
    await press(/^DaVinci Resolve/);
    await flip('Build in Resolve anyway');
    expect(st.settings.resolve.build_anyway).toBe(true);
  });

  it('offers the bigger model only where it can run, and says what runs until then', async () => {
    const st = fakeState();
    Object.assign(st.ai.tier2, { available: false, using: 'Qwen3.5 2B' });
    const { unmount } = render(<App client={clientFor(st)} />);
    await press('Settings');
    await press(/^This Mac/);
    expect(await screen.findByText('6.8 GB · Finds the part you describe. Using Qwen3.5 2B for now')).toBeInTheDocument();
    await press('Download Qwen3.5 9B');
    expect(calls(st, 'ai.installTier2')).toHaveLength(1);
    unmount();

    const small = fakeState();
    Object.assign(small.ai.tier2, { available: false, supported: false, using: null });
    mount(small);
    await press('Settings');
    await press(/^This Mac/);
    expect(await screen.findByText('Needs a Mac with 24 GB of memory')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Download Qwen3.5 9B' })).toBeNull();
  });

  it('changes how the panel looks', async () => {
    const st = fakeState();
    mount(st);
    await press('Settings');
    await press(/^Appearance/);
    await press('Light');
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('light'));
    await press('Dark');
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('dark'));
    expect(st.settings.appearance).toBe('dark');
  });

  it('shows a change made in the chat straight away', async () => {
    const st = withStyle();
    const WS = mount(st);
    await press('Settings');
    await screen.findByRole('button', { name: /^Usual style.*Vertical short/ });
    st.settings = { ...st.settings, default_preset: 'funny_short' };
    act(() => WS.instances.at(-1)!.emit('settings.event', {}));
    expect(await screen.findByRole('button', { name: /^Usual style.*Funny short/ })).toBeInTheDocument();
  });
});

describe('a style’s page', () => {
  it('changes what it includes, and says what it learned', async () => {
    const st = withStyle();
    await openStyle(st);
    expect(screen.getByRole('heading', { name: 'Funny short' })).toBeInTheDocument();
    await flip('Usual style');
    expect(st.settings.default_preset).toBe('funny_short');
    await flip('Zooms');
    expect(calls(st, 'presets.update')).toEqual([{ slug: 'funny_short', patch: { zoom: { enabled: false } } }]);
    await press(/^What it learned/);
    expect(await screen.findByRole('heading', { name: 'Always the same' })).toBeInTheDocument();
    await press('Back');
    await press(/^Last check.*92% match/);
    expect(await screen.findByRole('heading', { name: 'Last check' })).toBeInTheDocument();
  });

  it('keeps a fine-tuned value when you go straight back', async () => {
    const st = withStyle();
    await openStyle(st);
    await press(/^Fine-tune/);
    await userEvent.click(await screen.findByRole('radio', { name: 'Smooth' }));
    await press('Back');
    await waitFor(() => expect(calls(st, 'presets.update')).toEqual([{ slug: 'funny_short', patch: { zoom: { style: 'smooth' } } }]));
  });

  it('shows a change made somewhere else without losing the one being made', async () => {
    const st = withStyle();
    const WS = await openStyle(st);
    await press(/^Fine-tune/);
    await userEvent.click(await screen.findByRole('radio', { name: 'Smooth' }));
    const mine = st.presets.find((p) => p.slug === 'funny_short')!;
    mine.style = { ...mine.style, captions: { ...mine.style.captions, uppercase: !mine.style.captions.uppercase } };
    act(() => WS.instances.at(-1)!.emit('settings.event', {}));
    const caps = await screen.findByRole('switch', { name: 'All capitals' });
    await waitFor(() => expect(caps.getAttribute('aria-checked')).toBe(String(mine.style.captions.uppercase)));
    expect(screen.getByRole('radio', { name: 'Smooth' })).toBeChecked();
    await waitFor(() => expect(calls(st, 'presets.update')).toEqual([{ slug: 'funny_short', patch: { zoom: { style: 'smooth' } } }]));
  });

  it('adds and removes videos, and learns again', async () => {
    const st = withStyle();
    await openStyle(st);
    await press('Remove reel_0412.mp4');
    await userEvent.type(screen.getByLabelText('Add a video'), 'https://youtu.be/abc');
    await press('Add');
    expect(calls(st, 'presets.addRef')).toEqual([{ slug: 'funny_short', value: 'https://youtu.be/abc' }]);
    await press('Learn again');
    expect(await screen.findByRole('button', { name: 'Stop' })).toBeInTheDocument();
    expect(calls(st, 'presets.learn')).toEqual([{ slug: 'funny_short' }]);
  });

  it('renames it, copies it, saves it as a file, and asks before deleting', async () => {
    const st = withStyle();
    st.settings.default_preset = 'funny_short';
    await openStyle(st);
    await press('Rename');
    const field = screen.getByLabelText('New name');
    await userEvent.clear(field);
    await userEvent.type(field, 'Kitchen short{Enter}');
    expect(await screen.findByRole('heading', { name: 'Kitchen short' })).toBeInTheDocument();
    await press('Export');
    expect(await screen.findByText(/^Saved .*\.zip\.$/)).toBeInTheDocument();
    await press('Delete');
    expect(calls(st, 'presets.delete')).toEqual([]);
    expect(screen.getByText('It’s your usual style, so new edits won’t use one.')).toBeInTheDocument();
    await press('Delete style');
    await waitFor(() => expect(st.presets.some((p) => p.slug === 'funny_short')).toBe(false));
    expect(st.settings.default_preset).toBe('none');
    expect(await screen.findByRole('button', { name: 'Add videos' })).toBeInTheDocument();
  });

  it('can’t change a built-in one, but makes a copy that can be', async () => {
    const st = fakeState();
    mount(st);
    await press('Settings');
    await press(/^Usual style/);
    await press('Open Vertical short');
    expect(await screen.findByText('Built-in styles can’t be changed. A copy can.')).toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: 'Captions' })).toBeNull();
    await press('Copy');
    expect(await screen.findByRole('switch', { name: 'Captions' })).toBeInTheDocument();
    await press('Delete');
    await press('Delete style');
    expect(await screen.findByRole('button', { name: 'Add videos' })).toBeInTheDocument();
  });

  it('learns a new one in a chat of its own', async () => {
    const st = fakeState();
    mount(st);
    await press('Settings');
    await press(/^Usual style/);
    await press('Add videos');
    const form = await screen.findByRole('form', { name: 'Videos to learn from' });
    await userEvent.type(within(form).getByLabelText('Paste a link'), 'https://youtu.be/abc');
    await userEvent.click(within(form).getByRole('button', { name: 'Learn the style' }));
    expect(await screen.findByRole('log')).toBeInTheDocument();
    expect(calls(st, 'chat.send')).toEqual([{ thread: null, text: 'Learn a style from this video', refs: ['https://youtu.be/abc'] }]);
  });

  it('never calls a style a preset', async () => {
    const st = withStyle();
    st.jobs = [job({ id: 'l1', kind: 'learn', params: { slug: 'funny_short' }, state: 'running' })];
    await openStyle(st);
    expect(document.body.textContent).not.toMatch(/preset|\bindex|segment|\bIR\b|candidate/i);
  });
});
