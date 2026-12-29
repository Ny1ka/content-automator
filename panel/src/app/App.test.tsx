import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RpcClient } from '../api/rpc';
import { detectResult, fakeState, fakeWebSocketClass, job, learnedPreset, learning, type FakeState } from '../../tests/fakeDaemon';
import { App } from './App';
import { DaemonProvider } from './daemon';
import { TwitchSection } from '../settings/TwitchSection';
import { SettingRow, Toggle } from '../legacy';

/** The old screens are behind Settings now; `#/tabs/<tab>` opens one straight away. */
function mount(st: FakeState, route = '#/tabs/edit') {
  window.location.hash = route;
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
  render(<App client={client} />);
  return { WS, client };
}

/** New edit is the first tab; most of these tests are about Jobs. */
async function openJobs() {
  await userEvent.click(await screen.findByRole('tab', { name: 'Jobs' }));
}

describe('new components', () => {
  it('SettingRow names its Toggle by the row label and hint', () => {
    render(<SettingRow label="Pexels" hint="Stock video" control={<Toggle />} />);
    const sw = screen.getByRole('switch', { name: 'Pexels' });
    expect(sw).toHaveAccessibleDescription('Stock video');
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
    await openJobs();
    expect(await screen.findByRole('tab', { name: 'New edit' })).toBeInTheDocument();
    const running = (await screen.findByText('Index · 2026-12-18 stream.mp4')).closest('article')!;
    expect(within(running).getByText('2 min left')).toBeInTheDocument();
    await userEvent.click(within(running).getByRole('button', { name: 'Cancel' }));
    expect(st.calls.some((c) => c.method === 'jobs.cancel' && c.params.id === 'r1')).toBe(true);
    expect(screen.getByText('Index · old.mp4')).toBeInTheDocument();
  });

  it('keeps every old screen one click away in Settings, and comes back to the chat', async () => {
    mount(fakeState(), '');
    await userEvent.click(await screen.findByRole('button', { name: 'Settings' }));
    for (const name of ['New edit', 'Jobs', 'Clips', 'Presets', 'Polish']) {
      await userEvent.click(await screen.findByRole('button', { name: `Open ${name}` }));
      expect(screen.getByRole('tab', { name, selected: true })).toBeInTheDocument();
      await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    }
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    expect(screen.getByRole('heading', { name: 'What do you want to edit?' })).toBeInTheDocument();
  });

  it('indexes a VOD from the New job list', async () => {
    const st = fakeState();
    mount(st);
    await openJobs();
    await userEvent.click(await screen.findByRole('button', { name: 'Index a VOD' }));
    const row = (await screen.findByText('RANKING STREAMERS.mp4')).closest('.ca-setting')!;
    await userEvent.click(within(row as HTMLElement).getByRole('button', { name: 'Index' }));
    expect(st.calls.find((c) => c.method === 'index.submit')?.params.vod).toBe('/Users/me/Movies/RANKING STREAMERS.mp4');
    expect(await screen.findByText('Index · RANKING STREAMERS.mp4')).toBeInTheDocument();
  });

  it('writes settings through the daemon and asks before clearing storage', async () => {
    const st = fakeState();
    mount(st, '');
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
    mount(st, '');
    await userEvent.click(await screen.findByRole('button', { name: 'Settings' }));
    await userEvent.click(await screen.findByRole('button', { name: /^Memes and media/ }));
    expect(await screen.findByText('Library: 23 files')).toBeInTheDocument();
    expect(screen.getByText('9 memes · 12 reactions · 2 images')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Rescan' }));
    expect(st.calls.some((c) => c.method === 'media.scan')).toBe(true);
    expect(await screen.findByText(/Not downloaded · 110 MB/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Download' }));
    expect(await screen.findByText('Downloading 110 MB')).toBeInTheDocument();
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

  it('runs first run: headless, folders, skip the model, pick a preset', async () => {
    const st = fakeState({ resolve: { state: 'offline' } });
    st.settings.first_run_done = false;
    st.ai.tier2.available = false;
    mount(st, '');
    expect(await screen.findByText('Can’t reach DaVinci Resolve')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Keep going headless' }));
    expect(st.settings.headless).toBe(true);
    expect(await screen.findByText('Found 14 recordings here')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('button', { name: 'Download 2.4 GB' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }));
    await userEvent.click(screen.getByRole('button', { name: /Square short/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Use Square short' }));
    expect(st.settings).toMatchObject({ first_run_done: true, default_preset: 'shorts_1x1' });
    expect(await screen.findByRole('heading', { name: 'What do you want to edit?' })).toBeInTheDocument();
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

  it('offers the speech model at first run, so the first index doesn’t stall on a download', async () => {
    const st = fakeState();
    st.settings.first_run_done = false;
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Continue' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Continue' }));
    const card = await screen.findByRole('region', { name: 'Speech to text (Whisper medium)' });
    await userEvent.click(within(card).getByRole('button', { name: 'Download 1.5 GB' }));
    expect(st.calls.some((c) => c.method === 'ai.installSpeech')).toBe(true);
    expect(await within(card).findByText('Downloading')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Continue in background' })).toBeInTheDocument();
  });

  it('shows jobs as paused while OBS is live, with a reason in words', async () => {
    const st = fakeState({ jobs: [job({ id: 'r1', state: 'running', stage: 'index:shots', progress: 0.5 }), job({ id: 'q1', state: 'queued' })] });
    st.engine = { ...st.engine, paused: true, obs: { obs_running: true, streaming: true, recording: false } };
    mount(st);
    await openJobs();
    expect(await screen.findAllByText('Paused while you’re live')).toHaveLength(2); // banner title + the running job
    expect(screen.getByText(/OBS is streaming/)).toBeInTheDocument();
    const row = (await screen.findAllByText('Index · 2026-12-18 stream.mp4'))[0]!.closest('article')!;
    expect(within(row).getByText('Paused')).toBeInTheDocument();
    expect(screen.getByText('Starts when you’re done streaming')).toBeInTheDocument();
  });

  it('builds a short from an indexed VOD and shows the finished build in Finder', async () => {
    const st = fakeState({
      jobs: [
        job({ id: 'i1', state: 'done' }),
        job({
          id: 'b0',
          kind: 'build',
          state: 'done',
          params: { vod: '/m/old.mp4', candidate: 2 },
          result: { target: 'resolve', deliverables: [{ name: 'c02', video: '/r/c02.mp4', ir: '/e/v1.json', timeline: 'c02_v1', headless: false, duration_s: 26.8, title: null }] },
        }),
      ],
    });
    mount(st);
    await openJobs();
    const built = (await screen.findByText('Build · clip 2 · old.mp4')).closest('article')!;
    expect(within(built).getByText(/timeline c02_v1/)).toBeInTheDocument();
    await userEvent.click(within(built).getByRole('button', { name: 'Show in Finder' }));
    expect(st.calls.find((c) => c.method === 'files.reveal')?.params.path).toBe('/r/c02.mp4');

    const indexed = screen.getByText('Index · 2026-12-18 stream.mp4').closest('article')!;
    await userEvent.click(within(indexed).getByRole('button', { name: 'Build shorts' }));
    expect(await within(indexed).findByText(/Builds a timeline in Stream edits/)).toBeInTheDocument();
    const first = (await within(indexed).findByText('1. 65:27–66:05')).closest('.ca-setting')!;
    await userEvent.click(within(first as HTMLElement).getByRole('button', { name: 'Build' }));
    expect(st.calls.find((c) => c.method === 'build.submit')?.params).toEqual({ vod: '/Users/me/Movies/2026-12-18 stream.mp4', candidate: 1, target: 'auto' });
    expect(await screen.findByText('Build · clip 1 · 2026-12-18 stream.mp4')).toBeInTheDocument();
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

  it('sends a Twitch link and chat file with a new index job', async () => {
    const st = fakeState();
    mount(st);
    await openJobs();
    await userEvent.click(await screen.findByRole('button', { name: 'Index a VOD' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Add Twitch link or chat' }));
    await userEvent.type(screen.getByLabelText('Twitch VOD link'), 'https://www.twitch.tv/videos/2301234567');
    await userEvent.type(screen.getByLabelText('Chat replay file'), '/m/chat.json');
    const row = (await screen.findByText('RANKING STREAMERS.mp4')).closest('.ca-setting')!;
    await userEvent.click(within(row as HTMLElement).getByRole('button', { name: 'Index' }));
    expect(st.calls.find((c) => c.method === 'index.submit')?.params).toEqual({
      vod: '/Users/me/Movies/RANKING STREAMERS.mp4',
      twitch_vod: 'https://www.twitch.tv/videos/2301234567',
      chat_path: '/m/chat.json',
    });
  });
});

describe('clips', () => {
  async function openClips(st: FakeState) {
    mount(st);
    await userEvent.click(await screen.findByRole('tab', { name: 'Clips' }));
  }

  it('offers Detect clips on indexed VODs when nothing is detected yet', async () => {
    const st = fakeState({ jobs: [job({ id: 'd1', state: 'done', params: { vod: '/m/old.mp4' } })] });
    await openClips(st);
    expect(await screen.findByText('No clips detected')).toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Detect clips' }));
    expect(st.calls.find((c) => c.method === 'clips.detect')?.params).toEqual({ vod: '/m/old.mp4' });
  });

  it('reviews with the keyboard, filters, previews and builds the approved', async () => {
    const st = fakeState({ detect: detectResult() });
    await openClips(st);
    expect(await screen.findByText('4 moments found in 1 m 58 s')).toBeInTheDocument();
    expect(screen.getByText(/From chat, loud reactions, loudness, speech and viewer clips\. Ran on this Mac\./)).toBeInTheDocument();
    const items = screen.getAllByRole('listitem', { name: /to/ });
    expect(items.map((i) => within(i).getByText(/./, { selector: '.ca1-clip__title' }).textContent)).toEqual([
      'He checks his own Twitch numbers live',
      'Sketch is funny, he’s there',
      'Laser beam is better than Laser here',
      'Twitch vs YouTube stats',
    ]);
    items[0]!.focus();
    await userEvent.keyboard('j');
    expect(items[1]).toHaveFocus();
    await userEvent.keyboard('a');
    expect(st.detect?.clips[1]?.status).toBe('approved');
    expect(screen.getByRole('button', { name: 'Build 2' })).toBeEnabled();
    await userEvent.keyboard('j');
    await userEvent.keyboard('r');
    expect(st.detect?.clips[2]?.status).toBe('rejected');
    await userEvent.keyboard('r'); // toggles back
    expect(st.detect?.clips[2]?.status).toBeNull();
    await userEvent.keyboard(' ');
    expect(st.calls.find((c) => c.method === 'clips.preview')?.params).toEqual({ vod: '0fdd7eeef912d0cd', id: '63664-64084' });
    await userEvent.click(screen.getByRole('radio', { name: 'Approved 2' }));
    expect(screen.getAllByRole('listitem', { name: /to/ })).toHaveLength(2);
    await userEvent.click(screen.getByRole('button', { name: 'Build 2' }));
    const builds = st.calls.filter((c) => c.method === 'build.submit').map((c) => c.params);
    expect(builds).toEqual([
      { vod: '/Users/me/Movies/RANKING STREAMERS.mp4', clip: '39271-39659', target: 'auto' },
      { vod: '/Users/me/Movies/RANKING STREAMERS.mp4', clip: '67733-67754', target: 'auto' },
    ]);
    expect(await screen.findByText('Building 2 shorts. Follow them in Jobs.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Show jobs' }));
    expect(await screen.findAllByText('Build · a detected clip · RANKING STREAMERS.mp4')).toHaveLength(2);
  });

  it('explains a preview failure in words', async () => {
    const st = fakeState({ detect: detectResult() });
    st.resolve = { state: 'offline' };
    await openClips(st);
    await userEvent.click(await screen.findByText('Sketch is funny, he’s there'));
    expect(await screen.findByText(/Open DaVinci Resolve to preview clips/)).toBeInTheDocument();
  });
  it('lists detected segments and builds one as long-form with its title and activity', async () => {
    const st = fakeState({ detect: detectResult() });
    await openClips(st);
    await userEvent.click(await screen.findByRole('radio', { name: 'Segments' }));
    const rows = await screen.findAllByRole('listitem', { name: /to/ });
    expect(rows).toHaveLength(5);
    expect(within(rows[1]!).getByText('00:35:44 – 00:42:11 · 6:28')).toBeInTheDocument();
    expect(within(rows[1]!).getByText('Reacting')).toBeInTheDocument();
    await userEvent.click(within(rows[1]!).getByRole('button', { name: 'Build' }));
    await userEvent.click(within(rows[2]!).getByRole('radio', { name: '9:16' }));
    await userEvent.click(within(rows[2]!).getByRole('button', { name: 'Build' }));
    const builds = st.calls.filter((c) => c.method === 'build.submit').map((c) => c.params);
    expect(builds).toEqual([
      { vod: '/Users/me/Movies/RANKING STREAMERS.mp4', window: [2144.07, 2531.7], presets: ['longform_16x9'], target: 'auto', title: 'Drake’s Stream', kind: 'reacting' },
      { vod: '/Users/me/Movies/RANKING STREAMERS.mp4', window: [2531.7, 3268.9], presets: ['shorts_9x16'], target: 'auto', title: 'Duke vs Toast', kind: 'reacting' },
    ]);
    expect(within(rows[1]!).getByText('Building')).toBeInTheDocument();
    expect(screen.getByText('Building “Duke vs Toast”. Follow it in Jobs.')).toBeInTheDocument();
  });

  it('finds segments from pasted timestamps and a description, and explains empty results', async () => {
    const st = fakeState({ detect: detectResult() });
    await openClips(st);
    await userEvent.click(await screen.findByRole('radio', { name: 'Segments' }));
    await userEvent.click(await screen.findByRole('radio', { name: 'Markers' }));
    expect(await screen.findByText(/No stream markers for this VOD/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: 'Timestamps' }));
    expect(screen.getByRole('button', { name: 'Use timestamps' })).toBeDisabled();
    await userEvent.type(screen.getByLabelText('Chapter lines'), '0:00 Intro{enter}35:44 - Drake');
    await userEvent.click(screen.getByRole('button', { name: 'Use timestamps' }));
    const rows = await screen.findAllByRole('listitem', { name: /to/ });
    expect(rows.map((r) => within(r).getByText(/./, { selector: '.ca-segrow__title' }).textContent)).toEqual(['Intro', 'Drake']);
    await userEvent.click(screen.getByRole('radio', { name: 'Find' }));
    await userEvent.type(screen.getByLabelText('Describe the part'), 'door dash{enter}');
    expect(await screen.findByText(/Best match at 01:07:03: “we’re doing the door dash wrapped/)).toBeInTheDocument();
    expect(st.calls.filter((c) => c.method === 'segments.list').at(-1)?.params).toEqual({ vod: '/Users/me/Movies/RANKING STREAMERS.mp4', source: 'find', text: 'door dash' });
    await userEvent.clear(screen.getByLabelText('Describe the part'));
    await userEvent.type(screen.getByLabelText('Describe the part'), 'basketball{enter}');
    expect(await screen.findByText(/Nothing said or shown matches that/)).toBeInTheDocument();
  });

  it('asks for an indexed VOD when there is no detect result', async () => {
    const st = fakeState({ jobs: [job({ id: 'd1', state: 'done', params: { vod: '/m/old.mp4' } }), job({ id: 'd2', state: 'done', params: { vod: '/m/new.mp4' } })] });
    await openClips(st);
    await userEvent.click(await screen.findByRole('radio', { name: 'Segments' }));
    expect(await screen.findByText('old.mp4')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Change VOD' }));
    const pick = await screen.findAllByRole('button', { name: 'Use this VOD' });
    await userEvent.click(pick[1]!);
    expect(await screen.findByText('new.mp4')).toBeInTheDocument();
    expect(st.calls.filter((c) => c.method === 'segments.list').at(-1)?.params).toEqual({ vod: '/m/new.mp4', source: 'detected' });
  });
});

describe('presets', () => {
  async function openPresets(st: FakeState) {
    mount(st);
    await userEvent.click(await screen.findByRole('tab', { name: 'Presets' }));
    return screen.findByRole('list', { name: 'Presets' });
  }

  it('shows what Learn Style found: always the same, what varies, insert rules and the report', async () => {
    const st = fakeState();
    st.presets.splice(1, 0, learnedPreset());
    await openPresets(st);
    await userEvent.click(screen.getByRole('button', { name: /Funny short/ }));
    const detail = await screen.findByRole('region', { name: 'Funny short preset' });
    const refs = within(detail).getByRole('list', { name: 'References' });
    expect(within(refs).getAllByText('Measured')).toHaveLength(2);
    expect(within(refs).getByText('Downloads when learned')).toBeInTheDocument();
    const learn = within(detail).getByRole('region', { name: 'Learn style' });
    expect(within(learn).getByText('Learned from 2 of 3 references, Dec 18. 1 wasn’t measured.')).toBeInTheDocument();
    expect(within(learn).getByText('Punch zoom')).toBeInTheDocument();
    expect(within(learn).getByText('1.25×')).toBeInTheDocument();
    expect(within(learn).getByText('References 1.22–1.28×')).toBeInTheDocument();
    expect(within(learn).getByText('All 2 references')).toBeInTheDocument();
    expect(within(learn).queryByText('Smooth zoom')).not.toBeInTheDocument(); // 0: it doesn't
    expect(within(learn).getByText('Impact captions · whoosh on every zoom')).toBeInTheDocument();
    expect(within(learn).getByText('Cuts per minute')).toBeInTheDocument();
    expect(within(learn).getByText('References 6–22')).toBeInTheDocument();
    const rules = within(learn).getByRole('list', { name: 'Insert rules' });
    expect(within(rules).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'A laugh or scream→meme71%',
      'Names something→photo62%',
      'Any other line→clip40%',
    ]);
    expect(within(learn).getByText(/Learning downloads the link at 720p/)).toBeInTheDocument();
    await userEvent.click(within(learn).getByRole('button', { name: 'Open style report' }));
    expect(st.calls.at(-1)).toEqual({ method: 'presets.openReport', params: { slug: 'funny_short' } });
    expect(within(learn).getByRole('button', { name: 'Re-learn' })).toBeEnabled();
  });

  it('shows the last style check: the score with its metrics, failures first, and what to fix', async () => {
    const st = fakeState();
    st.presets.splice(1, 0, learnedPreset());
    await openPresets(st);
    await userEvent.click(screen.getByRole('button', { name: /Funny short/ }));
    const check = await screen.findByRole('region', { name: 'Style check' });
    expect(within(check).getByText('92')).toBeInTheDocument();
    expect(within(check).getByText(/c01_no_way_funny_short_v1.mp4, Dec 21/)).toBeInTheDocument();
    const labels = within(check).getAllByText(/per minute|Zoom size|Caption height/).map((e) => e.textContent);
    expect(labels).toEqual(['Zooms per minute', 'Cuts per minute', 'Zoom size', 'Caption height']);
    expect(within(check).getByText('High')).toBeInTheDocument();
    expect(within(check).getByText('71% down')).toBeInTheDocument();
    expect(within(check).getByText('References 65–75% down')).toBeInTheDocument();
    expect(within(check).getByText('Inserts are off in this preset: turn them on to match the references')).toBeInTheDocument();
    expect(within(check).getByText('Check the spelling of: Zywoo')).toBeInTheDocument();
    expect(screen.getByText('About 1.6 a minute, from your library and the sources you turned on')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('switch', { name: 'Media inserts' }));
    await act(async () => {
      await new Promise((r) => setTimeout(r, 450)); // edits are saved after a short pause
    });
    expect(st.calls.find((c) => c.method === 'presets.update')?.params).toEqual({ slug: 'funny_short', patch: { inserts: { enabled: true } } });
  });

  it('learns a style as a job, follows its stages, and shows the result', async () => {
    const st = fakeState();
    st.presets.splice(1, 0, { ...learnedPreset(), learning: null, report: null, learned: null, references: learnedPreset().references.slice(0, 1) });
    const { WS } = mount(st);
    await userEvent.click(await screen.findByRole('tab', { name: 'Presets' }));
    await userEvent.click(await screen.findByRole('button', { name: /Funny short/ }));
    const learn = await screen.findByRole('region', { name: 'Learn style' });
    expect(within(learn).getByText(/1 reference to learn from/)).toBeInTheDocument();
    await userEvent.click(within(learn).getByRole('button', { name: 'Learn style' }));
    expect(await within(learn).findByText('Reading captions')).toBeInTheDocument();
    expect(within(learn).getAllByText('Measure references')).toHaveLength(2); // the bar's label and the stage
    expect(within(learn).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '30');
    const j = st.jobs[0]!;
    expect(j.params).toEqual({ slug: 'funny_short', name: 'Funny short' });
    Object.assign(j, { state: 'done', progress: 1, stage: 'learn:done' });
    Object.assign(st.presets[1]!, { learning: learning(), learned: '2026-12-21T12:00:00Z', report: '/x/report.html' });
    act(() => WS.instances[0]!.emit('job.event', { seq: 1, job_id: j.id, type: 'state', data: {}, ts: 0 }));
    expect(await within(learn).findByText('Always the same')).toBeInTheDocument();
    expect(within(learn).getByRole('button', { name: 'Re-learn' })).toBeInTheDocument();
  });

  it('cancels learning, and needs a file before it can learn', async () => {
    const st = fakeState();
    const p = { ...learnedPreset(), learning: null, report: null, learned: null };
    st.presets.splice(1, 0, p);
    st.jobs.unshift(job({ id: 'jl', kind: 'learn', params: { slug: 'funny_short' }, state: 'running', stage: 'learn:effects', progress: 0.85 }));
    await openPresets(st);
    await userEvent.click(screen.getByRole('button', { name: /Funny short/ }));
    const learn = await screen.findByRole('region', { name: 'Learn style' });
    expect(await within(learn).findByText('Effects across references', { selector: '.ca-progress *' })).toBeInTheDocument();
    await userEvent.click(within(learn).getByRole('button', { name: 'Cancel' }));
    expect(st.calls.at(-1)).toEqual({ method: 'jobs.cancel', params: { id: 'jl' } });
  });

  it('learns from links alone: they download when learning starts', async () => {
    const st = fakeState();
    st.presets.splice(1, 0, { ...learnedPreset(), learning: null, report: null, learned: null, references: learnedPreset().references.slice(2) });
    await openPresets(st);
    await userEvent.click(screen.getByRole('button', { name: /Funny short/ }));
    const learn = await screen.findByRole('region', { name: 'Learn style' });
    expect(within(learn).getByRole('button', { name: 'Learn style' })).toBeEnabled();
    expect(within(learn).getByText(/Learning downloads the link at 720p/)).toBeInTheDocument();
  });

  it('lists builtins read-only and duplicates one into an editable preset', async () => {
    const st = fakeState();
    const list = await openPresets(st);
    expect(within(list).getAllByRole('listitem')).toHaveLength(3);
    const detail = await screen.findByRole('region', { name: 'Vertical short preset' });
    expect(within(detail).getByText('Default')).toBeInTheDocument();
    expect(within(detail).getByText(/Built-in presets can’t be changed/)).toBeInTheDocument();
    expect(within(detail).getByRole('switch', { name: 'Captions' })).toBeDisabled();
    await userEvent.click(within(detail).getByRole('button', { name: 'Duplicate' }));
    const mine = await screen.findByRole('region', { name: 'Vertical short copy preset' });
    expect(within(mine).getByRole('textbox', { name: 'Name' })).toHaveValue('Vertical short copy');
    expect(st.presets.find((p) => p.slug === 'vertical_short_copy')?.builtin).toBe(false);
  });

  it('creates, edits, adds references, renames, makes default and deletes a preset', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const st = fakeState();
    await openPresets(st);
    await userEvent.click(screen.getByRole('button', { name: 'New preset' }));
    const form = screen.getByRole('form', { name: 'New preset' });
    await userEvent.type(within(form).getByRole('textbox', { name: 'Name' }), 'Funny short');
    await userEvent.click(within(form).getByRole('radio', { name: '1:1' }));
    await userEvent.click(within(form).getByRole('button', { name: 'Create preset' }));
    const detail = await screen.findByRole('region', { name: 'Funny short preset' });
    expect(st.presets.find((p) => p.slug === 'funny_short')?.aspect).toBe('1:1');

    await userEvent.click(within(detail).getByRole('switch', { name: 'All caps' }));
    await act(async () => { vi.advanceTimersByTime(400); });
    expect(st.calls.filter((c) => c.method === 'presets.update').at(-1)?.params).toEqual({ slug: 'funny_short', patch: { captions: { uppercase: false } } });

    const ref = within(detail).getByRole('textbox', { name: 'Add a reference' });
    await userEvent.type(ref, 'ftp://nope{Enter}');
    expect(await screen.findByText(/Couldn’t add that reference: paste a YouTube/)).toBeInTheDocument();
    await userEvent.clear(ref);
    await userEvent.type(ref, 'https://www.youtube.com/watch?v=abc123{Enter}');
    expect(await within(detail).findByText('YouTube · abc123')).toBeInTheDocument();
    expect(within(detail).getByText('1 of 50 used')).toBeInTheDocument();
    await userEvent.click(within(detail).getByRole('button', { name: 'Remove YouTube · abc123' }));
    expect(await within(detail).findByText('No references yet.')).toBeInTheDocument();

    const name = within(detail).getByRole('textbox', { name: 'Name' });
    await userEvent.clear(name);
    await userEvent.type(name, 'GeoGuessr square{Enter}');
    expect(await screen.findByRole('region', { name: 'GeoGuessr square preset' })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Use for new shorts' }));
    expect(st.settings.default_preset).toBe('funny_short');
    await userEvent.click(await screen.findByRole('button', { name: 'Delete' }));
    expect(screen.getByText('It’s your default, so new shorts go back to Vertical short.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Delete preset' }));
    expect(await screen.findByText(/Deleted “GeoGuessr square”/)).toBeInTheDocument();
    expect(st.presets.some((p) => p.slug === 'funny_short')).toBe(false);
    vi.useRealTimers();
  });

  it('exports with Show in Finder and imports a .zip', async () => {
    const st = fakeState();
    await openPresets(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Export' }));
    expect(await screen.findByText('Exported shorts_9x16.zip.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Show in Finder' }));
    expect(st.calls.some((c) => c.method === 'files.reveal' && String(c.params.path).endsWith('Exports/shorts_9x16.zip'))).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Import' }));
    const form = screen.getByRole('form', { name: 'Import a preset' });
    await userEvent.type(within(form).getByRole('textbox', { name: 'Preset file' }), '/Users/me/Downloads/hype_edit.zip');
    await userEvent.click(within(form).getByRole('button', { name: 'Import preset' }));
    expect(await screen.findByText('Imported “Hype edit”.')).toBeInTheDocument();
    expect(await screen.findByRole('region', { name: 'Hype edit preset' })).toBeInTheDocument();
  });
});
