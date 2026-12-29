import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RpcClient } from '../api/rpc';
import { MOCKUP_GUIDANCE, fakeState, fakeWebSocketClass, job, learnedPreset, type FakeState } from '../../tests/fakeDaemon';
import { App } from '../app/App';
import { DropZone } from '../ui';
import { altLabel, editStages, editorSay, findStageName, fmtHMS, footageSummary, readingLabel, refLabel, startHint } from './format';

function mount(st: FakeState) {
  window.location.hash = '#/tabs/edit'; // the old screens are behind Settings
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
  render(<App client={client} />);
}
const calls = (st: FakeState, m: string) => st.calls.filter((c) => c.method === m);

beforeEach(() => localStorage.clear());

describe('New edit', () => {
  it('is a tab, and starts an edit from a style, a video and a sentence', async () => {
    const st = fakeState();
    st.presets.push(learnedPreset());
    mount(st);
    expect(await screen.findByRole('tab', { name: 'New edit', selected: true })).toBeInTheDocument();
    const start = await screen.findByRole('button', { name: 'Edit video' });
    expect(start).toBeDisabled();
    expect(screen.getByText('Pick a style and some footage to start.')).toBeInTheDocument();

    await userEvent.click(await screen.findByRole('button', { name: /Funny short/ }));
    await userEvent.type(screen.getByRole('textbox', { name: 'Paste a video or folder path' }), '/Users/me/Movies/2026-12-18 stream.mp4{Enter}');
    expect(await screen.findByText('2026-12-18 stream.mp4')).toBeInTheDocument();
    expect(screen.getByText('2:21:04 · 1080p')).toBeInTheDocument();
    expect(screen.getByText('Indexed')).toBeInTheDocument();

    await userEvent.type(screen.getByRole('textbox', { name: 'How should it be edited?' }), MOCKUP_GUIDANCE);
    expect((await screen.findByText('Where I lose to the bot')).closest('.ca1-chip')).not.toBeNull();
    expect(screen.getByText('Captions bigger')).toBeInTheDocument();

    await userEvent.click(start);
    const sent = calls(st, 'edit.start')[0]!.params;
    expect(sent).toMatchObject({ footage: '/Users/me/Movies/2026-12-18 stream.mp4', style: 'funny_short', guidance: MOCKUP_GUIDANCE, target: 'auto' });
    expect(sent.refs).toBeUndefined();
    // working: plain stages, the part named from the guidance
    expect((await screen.findAllByText('Find where I lose to the bot')).length).toBeGreaterThan(0);
    expect(screen.getByText('New edit · 2026-12-18 stream.mp4')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(calls(st, 'jobs.cancel')).toHaveLength(1);
  });

  it('looks through a whole folder: the recordings folder in one click, and finds the part in any video', async () => {
    const st = fakeState();
    st.presets.push(learnedPreset());
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: /Funny short/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Use your recordings folder (Movies)' }));
    expect(await screen.findByText('Movies · 3 videos · 1 indexed')).toBeInTheDocument();
    expect(screen.getByText('2026-12-22 stream.mp4')).toBeInTheDocument();
    expect(screen.getByText(/Reads the 2 new videos first/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Remove 2026-12-20 stream.mp4' }));
    expect(screen.getByText('Movies · 2 videos · 1 indexed')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Edit video' }));
    expect(calls(st, 'edit.start')[0]!.params.footage).toEqual(['~/Movies/2026-12-22 stream.mp4', '~/Movies/2026-12-18 stream.mp4']);
    expect(await screen.findByText('New edit · 2 videos')).toBeInTheDocument();
  });

  it('takes several dropped videos at once', async () => {
    const st = fakeState();
    mount(st);
    const zone = (await screen.findByText('Drop your videos or a folder here')).closest('[data-dropzone]')!;
    window.caHost = { daemonInfo: async () => ({ ok: false, error: 'x' }), resolveStatus: async () => ({}), pathForFile: (f) => `/m/${f.name}` };
    fireEvent.drop(zone, { dataTransfer: { types: ['Files'], files: [new File(['x'], 'a.mp4'), new File(['x'], 'b.mov')] } });
    expect(await screen.findByText('2 videos · all indexed')).toBeInTheDocument();
    delete window.caHost;
  });

  it('learns a new style from dropped references and needs a name for it', async () => {
    const st = fakeState();
    mount(st);
    const refs = await screen.findByText('Drop reference videos here');
    const zone = refs.closest('[data-dropzone]')!;
    const file = new File(['x'], 'reel_0412.mp4', { type: 'video/mp4' });
    window.caHost = { daemonInfo: async () => ({ ok: false, error: 'x' }), resolveStatus: async () => ({}), pathForFile: (f) => `/Users/me/Movies/refs/${f.name}` };
    fireEvent.drop(zone, { dataTransfer: { types: ['Files'], files: [file] } });
    expect(await screen.findByText('reel_0412.mp4')).toBeInTheDocument();
    await userEvent.type(screen.getByRole('textbox', { name: 'Paste a link' }), 'https://www.tiktok.com/@kai/video/7311{Enter}');
    expect(screen.getByText('tiktok.com/@kai/video/7311')).toBeInTheDocument();
    expect(screen.getByText('link · downloads when you start')).toBeInTheDocument();
    await userEvent.type(screen.getByRole('textbox', { name: 'Paste a video or folder path' }), '/m/vod.mp4{Enter}');
    const start = screen.getByRole('button', { name: 'Edit video' });
    expect(start).toBeDisabled();
    await userEvent.type(screen.getByRole('textbox', { name: 'Save the style as' }), 'Kai’s reels');
    expect(screen.getByText(/Nothing leaves this Mac but the link downloads/)).toBeInTheDocument();
    await userEvent.click(start);
    expect(calls(st, 'edit.start')[0]!.params).toMatchObject({
      refs: ['/Users/me/Movies/refs/reel_0412.mp4', 'https://www.tiktok.com/@kai/video/7311'], style_name: 'Kai’s reels',
    });
    expect(await screen.findByText('Learn the style')).toBeInTheDocument();
    delete window.caHost;
  });

  it('shows the finished edit, other moments, and changes through polish', async () => {
    const st = fakeState();
    st.presets.push(learnedPreset());
    st.edit.startAs = 'done';
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: /Funny short/ }));
    await userEvent.type(screen.getByRole('textbox', { name: 'Paste a video or folder path' }), '/m/vod.mp4{Enter}');
    await userEvent.click(await screen.findByRole('button', { name: 'Edit video' }));
    expect(await screen.findByText('I can’t believe the bot beat me')).toBeInTheDocument();
    expect(screen.getByText('1:12:40–1:13:38 of vod.mp4')).toBeInTheDocument();
    expect(screen.getByText(/Made this change: captions bigger\. Didn’t do “no music”: There’s no music in this range\./)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Show in Finder' }));
    expect(calls(st, 'files.reveal')[0]!.params.path).toMatch(/c0_funny_short_v1\.mp4$/);
    await userEvent.click(screen.getByRole('button', { name: 'Open in Resolve' }));
    expect(await screen.findByText('c0_funny_short_v2 is open in Resolve.')).toBeInTheDocument();

    st.edit.startAs = 'running';
    await userEvent.click(screen.getByRole('button', { name: 'Use 48:12 instead' }));
    const again = calls(st, 'edit.start')[1]!.params;
    expect(again).toMatchObject({ style: 'funny_short', window: [2892, 2950] });
    expect(again.refs).toBeUndefined();
  });

  it('plans and applies a change to the whole edit', async () => {
    const st = fakeState();
    st.jobs = [job({ id: 'e1', kind: 'edit', state: 'done', params: { footage: '/m/vod.mp4', style: 'funny_short' }, result: st.edit.result as unknown as Record<string, unknown> })];
    localStorage.setItem('ca.edit.job', 'e1');
    mount(st);
    const box = await screen.findByRole('textbox', { name: 'Polish request' });
    await userEvent.type(box, 'no zoom at the start{Enter}');
    const req = calls(st, 'polish.request')[0]!.params;
    expect(req).toMatchObject({ job: 'edit_3b66095d', deliverable: 'c0_funny_short', in: 0 });
    await userEvent.click(await screen.findByRole('button', { name: 'Apply' }));
    expect(calls(st, 'polish.apply')).toHaveLength(1);
    await userEvent.click(screen.getByRole('button', { name: 'Start a new edit' }));
    expect(await screen.findByRole('button', { name: 'Edit video' })).toBeInTheDocument();
    expect(localStorage.getItem('ca.edit.job')).toBeNull();
  });

  it('says why a job failed, keeping what you chose', async () => {
    const st = fakeState();
    st.jobs = [job({ id: 'e2', kind: 'edit', state: 'failed', params: { footage: '/m/vod.mp4' }, error: "ValueError: couldn't find a moment to edit in that video" })];
    localStorage.setItem('ca.edit.job', 'e2');
    mount(st);
    expect(await screen.findByText(/The edit didn’t finish/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Edit video' })).toBeDisabled();
  });
});

describe('DropZone', () => {
  it('takes only the accepted kinds, and says so', async () => {
    const got: string[][] = [];
    window.caHost = { daemonInfo: async () => ({ ok: false, error: 'x' }), resolveStatus: async () => ({}), pathForFile: (f) => `/m/${f.name}` };
    render(<DropZone icon="film" title="Drop your video here" accept={['mp4']} onFiles={(p) => got.push(p)} />);
    const zone = screen.getByText('Drop your video here').closest('[data-dropzone]')!;
    fireEvent.dragOver(zone, { dataTransfer: { types: ['Files'] } });
    expect(screen.getByText('Drop to add')).toBeInTheDocument();
    fireEvent.drop(zone, { dataTransfer: { types: ['Files'], files: [new File(['x'], 'notes.txt'), new File(['x'], 'a.mp4'), new File(['x'], 'b.mp4')] } });
    expect(got).toEqual([['/m/a.mp4']]);
    expect(screen.getByRole('status')).toHaveTextContent('Skipped 1 file');
    fireEvent.drop(zone, { dataTransfer: { types: ['Files'], files: [new File(['x'], 'notes.txt')] } });
    expect(screen.getByRole('status')).toHaveTextContent('Only mp4 files.');
    delete window.caHost;
  });

  it('says to use the button when the shell gives no paths', () => {
    render(<DropZone icon="film" title="Drop" accept={['mp4']} onFiles={() => undefined} />);
    fireEvent.drop(screen.getByText('Drop').closest('[data-dropzone]')!, { dataTransfer: { types: ['Files'], files: [new File(['x'], 'a.mp4')] } });
    expect(screen.getByRole('status')).toHaveTextContent('use the button');
  });

  it('takes window drops from the menu-bar app at the point under the cursor', async () => {
    let cb: ((e: { type: 'over' | 'drop' | 'leave'; paths: string[]; x: number; y: number }) => void) | undefined;
    window.caHost = { daemonInfo: async () => ({ ok: false, error: 'x' }), resolveStatus: async () => ({}), onFileDrop: (f) => ((cb = f), () => undefined) };
    const got: string[][] = [];
    render(<DropZone icon="film" title="Drop" accept={['mp4']} onFiles={(p) => got.push(p)} />);
    const zone = screen.getByText('Drop').closest('[data-dropzone]')!;
    let under: Element = zone;
    Object.defineProperty(document, 'elementFromPoint', { configurable: true, value: () => under });
    act(() => cb!({ type: 'drop', paths: ['/m/x.mp4'], x: 10, y: 10 }));
    await waitFor(() => expect(got).toEqual([['/m/x.mp4']]));
    under = document.body;
    act(() => cb!({ type: 'drop', paths: ['/m/y.mp4'], x: 900, y: 900 }));
    expect(got).toHaveLength(1);
    delete (document as { elementFromPoint?: unknown }).elementFromPoint;
    delete window.caHost;
  });
});

describe('edit format', () => {
  it('reads times, references and stages the way the mockup does', () => {
    expect(fmtHMS(4360)).toBe('1:12:40');
    expect(fmtHMS(58)).toBe('0:58');
    expect(refLabel('https://www.tiktok.com/@kai/video/7311234567890123456')).toBe('tiktok.com/@kai/video/731123456…');
    expect(refLabel('/Users/me/refs/reel.mp4')).toBe('reel.mp4');
    expect(findStageName('Where I lose to the bot')).toBe('Find where I lose to the bot');
    expect(findStageName('The door dash part')).toBe('Find the door dash part');
    expect(findStageName(undefined)).toBe('Find the moment');
    const j = job({ id: 'x', kind: 'edit', state: 'running', stage: 'edit:build:check', params: { refs: ['/a.mp4'] } });
    expect(editStages(j).map((s) => s.status)).toEqual(['done', 'done', 'done', 'done', 'active']);
    expect(editStages({ ...j, stage: 'edit:index:transcript', params: {} }).map((s) => `${s.name}:${s.status}`)).toEqual([
      'Read the footage:active', 'Find the moment:pending', 'Edit:pending', 'Check it matches the style:pending',
    ]);
    expect(startHint(true, [], [{ path: '/a.mp4', name: 'a.mp4', duration_s: 60, height: 720, indexed: false }])).toMatch(/reads it first/);
    expect(footageSummary([{ path: '/a', name: 'a', duration_s: 1, height: 1, indexed: true }, { path: '/b', name: 'b', duration_s: 1, height: 1, indexed: false }], 3)).toBe('2 videos · 1 indexed · the newest 2 of 5');
    expect(altLabel({ start: 2892, footage: '/m/2026-12-20 stream.mp4' }, true)).toBe('Use 2026-12-20 stream.mp4 at 48:12 instead');
    expect(readingLabel('edit:index:3/12:transcript')).toBe('Reading video 3 of 12');
  });

  it('says what it did with the words before offering the other moments', () => {
    const st = fakeState();
    expect(editorSay(st.edit.result)).toBe(
      'Made this change: captions bigger. Didn’t do “no music”: There’s no music in this range. Found 3 matching moments and used the best one. The others are here if you’d rather:',
    );
    expect(editorSay({ ...st.edit.result, alternatives: [], deliverables: st.edit.result.deliverables.map((d) => ({ ...d, applied: [], skipped: [] })) })).toBe('Here’s the edit.');
  });
});
