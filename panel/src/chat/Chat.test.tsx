import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CaHost, FileDrop, ShellState } from '../api/host';
import { RpcClient } from '../api/rpc';
import { App } from '../app/App';
import { ago } from '../app/format';
import { ASKED, UNDERSTOOD, clips, fakeState, fakeWebSocketClass, learnedPreset, mockupChats, plan, polishRange, result, say, thread, work, worked, type FakeState } from '../../tests/fakeDaemon';
import { fromResolve, rangeLabel, rangesLabel } from './ranges';
import { addedLabel, asAttachment, fromPaste, fromPath, isFootage, withAdded } from './attach';
import type { ChatEvent, ChatMessageData, ChatPart } from './types';

beforeEach(() => {
  window.location.hash = '';
  delete window.caHost;
});

function mount(st: FakeState) {
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket, maxBackoffMs: 20 });
  render(<App client={client} />);
  const emit = (e: ChatEvent) => act(() => WS.instances.at(-1)!.emit('chat.event', e));
  /** What the engine does when it answers: store the message, then tell every window. */
  const answer = (id: string, parts: (ChatPart | string)[]) => {
    const m = { ...say('editor', parts, Date.now() / 1000), thread: id };
    st.chats.find((t) => t.id === id)!.messages.push(m);
    emit({ thread: id, type: 'message', message: m });
    return m;
  };
  return { WS, emit, answer };
}

const box = () => screen.findByRole('textbox', { name: 'Message the editor' });
const calls = (st: FakeState, method: string) => st.calls.filter((c) => c.method === method).map(({ params: { key: _key, ...p } }) => p);
const home = () => screen.findByRole('heading', { name: 'What do you want to edit?' });

function fakeHost(over: Partial<CaHost> = {}) {
  window.caHost = { kind: 'menubar', daemonInfo: async () => ({ ok: true, url: '', token: '' }), resolveStatus: async () => null, ...over };
}

describe('home', () => {
  it('asks what to edit, over the three newest chats, and lists them all', async () => {
    const st = fakeState({ chats: mockupChats() });
    mount(st);
    await home();
    const past = await screen.findByRole('navigation', { name: 'Past edits' });
    expect(within(past).getAllByRole('button').map((b) => b.textContent)).toEqual([
      expect.stringContaining('I can’t believe the bot beat me'),
      expect.stringContaining('The Door Dash part'),
      expect.stringContaining('Guesses Peru from one bollard'),
      'View all (5)',
    ]);
    expect(screen.getByText('Your last 3 streams')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'View all (5)' }));
    expect(screen.getByText('Twitch vs YouTube stats')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    await home();
  });

  it('sends a sentence, opens its chat, and fills in what the engine says', async () => {
    const st = fakeState();
    const { answer, emit } = mount(st);
    await home();
    await userEvent.type(await box(), `${ASKED}{Enter}`);
    expect(calls(st, 'chat.send')).toEqual([{ thread: null, text: ASKED }]);
    expect(await screen.findByText('Thinking')).toBeInTheDocument();
    expect(await box()).toHaveValue('');
    const id = st.chats[0]!.id;

    const m = answer(id, [UNDERSTOOD, work()]);
    expect(screen.queryByText('Thinking')).toBeNull();
    const log = screen.getByRole('log');
    expect(log).toHaveTextContent(UNDERSTOOD);
    expect(log.querySelectorAll('.ca-word').length).toBeGreaterThan(10); // a new reply comes in word by word
    expect(screen.getByRole('button', { name: /Finding where you lose to the bot\s*4 min left/ })).toBeInTheDocument();

    const next = work({ eta: '2 min left' }) as Extract<ChatPart, { type: 'work' }>;
    emit({ thread: id, type: 'work', message: m.id, index: 1, view: next.view });
    expect(screen.getByText('2 min left')).toBeInTheDocument();
    emit({ thread: 'another', type: 'work', message: m.id, index: 1, view: { ...next.view, eta: '9 min left' } });
    expect(screen.queryByText('9 min left')).toBeNull();

    answer(id, ['Done. Three moments fit, and I used the best one.', result()]);
    expect(screen.getByRole('article', { name: 'I can’t believe the bot beat me' })).toBeInTheDocument();
  });

  it('gives the message back when it can’t be sent', async () => {
    const st = fakeState();
    mount(st);
    await home();
    st.chats = null as never; // the engine refuses
    await userEvent.type(await box(), 'a short{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent('Couldn’t send that');
    expect(await box()).toHaveValue('a short');
  });

  it('keeps what is typed for each chat while you look around', async () => {
    const st = fakeState({ chats: mockupChats() });
    mount(st);
    await home();
    await userEvent.type(await box(), 'half a sent');
    await userEvent.click(await screen.findByRole('button', { name: /The Door Dash part/ }));
    expect(await box()).toHaveValue('');
    await userEvent.type(await box(), 'other');
    await userEvent.click(screen.getByRole('button', { name: 'Settings' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Back' }));
    expect(await box()).toHaveValue('other');
    await userEvent.click(screen.getByRole('button', { name: 'New edit' }));
    expect(await box()).toHaveValue('half a sent');
    expect(await box()).toHaveFocus();
  });
});

describe('a chat', () => {
  const open = async (st: FakeState, name = /bot beat me/) => {
    const m = mount(st);
    await userEvent.click(await screen.findByRole('button', { name }));
    await screen.findByRole('log');
    return m;
  };

  it('shows history without moving, and sends follow-ups to the same chat', async () => {
    const st = fakeState({ chats: mockupChats() });
    await open(st);
    expect(await screen.findByText('Edited in 7 min')).toBeInTheDocument();
    expect(document.querySelector('.ca-word, .is-entering')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Use 48:12 instead' }));
    expect(calls(st, 'chat.send')).toEqual([{ thread: 't1', text: 'Use 48:12 instead' }]);
  });

  it('offers choices only while they can still be picked', async () => {
    const ask = say('editor', [{ type: 'text', text: 'Which one?', options: ['The bot game', 'The ranked game'] }]);
    const st = fakeState({ chats: [thread('t1', 'the bot beat me', [say('user', ['a short']), ask])] });
    const { emit } = await open(st);
    expect(await screen.findByRole('button', { name: 'The ranked game' })).toBeInTheDocument();
    const mine: ChatMessageData = { ...say('user', ['the ranked one']), thread: 't1' };
    emit({ thread: 't1', type: 'message', message: mine });
    expect(screen.queryByRole('button', { name: 'The ranked game' })).toBeNull();
    expect(screen.getByText('Which one?')).toBeInTheDocument();
  });

  it('stops, and tries again after a failure', async () => {
    const working = thread('t1', 'the bot beat me', [say('user', [ASKED]), say('editor', [UNDERSTOOD, work()])], { working: true });
    const st = fakeState({ chats: [working] });
    const { answer } = await open(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Stop' }));
    expect(calls(st, 'chat.stop')).toEqual([{ thread: 't1' }]);
    const m = answer('t1', [{ type: 'text', text: 'I couldn’t finish that.', actions: [{ id: 'retry', label: 'Try again' }] }]);
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(calls(st, 'chat.act')).toEqual([{ message: m.id, action: 'retry', args: undefined }].map((x) => expect.objectContaining({ message: x.message, action: 'retry' })));
  });

  it('renames the style it just learned, any time later', async () => {
    const saved: ChatPart = { type: 'text', text: 'I saved that style as Kai.', actions: [{ id: 'rename_style', label: 'Rename', args: { slug: 'kai', name: 'Kai' } }] };
    const st = fakeState({ chats: [thread('t1', 'the bot beat me', [say('editor', [saved]), say('user', ['thanks'])])] });
    await open(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Rename' }));
    const name = screen.getByRole('textbox', { name: 'Style name' });
    expect(name).toHaveValue('Kai');
    await userEvent.clear(name);
    await userEvent.type(name, 'Kai cuts{Enter}');
    expect(calls(st, 'chat.act')[0]).toMatchObject({ action: 'rename_style', args: { name: 'Kai cuts' } });
    expect(screen.queryByRole('textbox', { name: 'Style name' })).toBeNull();
  });

  it('opens the edit in Resolve when it’s there, and plays it when it isn’t', async () => {
    const openPath = vi.fn(async () => undefined);
    fakeHost({ openPath });
    const st = fakeState({ chats: mockupChats() });
    await open(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Open in Resolve' }));
    expect(calls(st, 'edit.resolve')).toEqual([{ job: 'e1', deliverable: 'short_01', version: 1 }]);
    expect(await screen.findByText('short_01_v2 is open in Resolve.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Show in Finder' }));
    expect(calls(st, 'files.reveal')).toHaveLength(1);
  });

  it('plays the edit when Resolve is closed', async () => {
    const openPath = vi.fn(async () => undefined);
    fakeHost({ openPath });
    await open(fakeState({ chats: mockupChats(), resolve: { state: 'offline' } }));
    const card = await screen.findByRole('article');
    const [picture, main] = await within(card).findAllByRole('button', { name: 'Play' });
    await userEvent.click(main!);
    await userEvent.click(picture!);
    expect(openPath).toHaveBeenCalledTimes(2);
    expect(within(card).queryByRole('button', { name: 'Open in Resolve' })).toBeNull();
  });

  it('plays in the panel, closes again, and leaves it to the Mac when it can’t', async () => {
    const openPath = vi.fn(async () => undefined);
    const videoUrl = vi.fn(async (p: string) => `asset://${p}`);
    fakeHost({ openPath, videoUrl });
    await open(fakeState({ chats: mockupChats(), resolve: { state: 'offline' } }));
    const card = await screen.findByRole('article');
    await userEvent.click((await within(card).findAllByRole('button', { name: 'Play' }))[1]!);
    const title = 'I can’t believe the bot beat me';
    const video = await waitFor(() => document.querySelector(`video[aria-label="${title}"]`)!);
    expect(video).toHaveAttribute('src', expect.stringContaining('asset:///Users/me/'));
    await userEvent.click(within(card).getByRole('button', { name: 'Close the video' }));
    expect(document.querySelector('video')).toBeNull();
    expect(openPath).not.toHaveBeenCalled();

    await userEvent.click(within(card).getAllByRole('button', { name: 'Play' })[1]!);
    fireEvent.error(await waitFor(() => document.querySelector('video')!));
    expect(document.querySelector('video')).toBeNull();
    expect(openPath).toHaveBeenCalledOnce();
  });

  it('makes the video first when a version only has a timeline, then plays it', async () => {
    fakeHost({ videoUrl: async (p) => `asset://${p}` });
    const st = fakeState({ chats: mockupChats(), resolve: { state: 'offline' } });
    const m = st.chats[0]!.messages.at(-1)!;
    const card = m.parts.find((p) => p.type === 'result')!;
    const { view } = card;
    card.view = { ...view!, video: null };
    const { emit } = await open(st);
    const shown = await screen.findByRole('article');
    await userEvent.click((await within(shown).findAllByRole('button', { name: 'Play' }))[1]!);
    expect(calls(st, 'chat.act')).toEqual([{ message: m.id, action: 'render', args: { job: 'e1', deliverable: 'short_01', version: 1 } }]);
    expect(document.querySelector('video')).toBeNull();
    emit({ thread: 't1', type: 'message', message: { ...m, thread: 't1', parts: m.parts.map((p) => (p.type === 'result' ? { ...p, view } : p)) } });
    await waitFor(() => expect(document.querySelector('video')).not.toBeNull());
  });

  it('doesn’t start playing while the panel is minimized', async () => {
    let shell: (s: ShellState) => void = () => undefined;
    fakeHost({ videoUrl: async (p) => `asset://${p}`, minimize: async () => undefined, onShell: (cb) => ((shell = cb), cb({ mode: 'attached', minimized: false, width: 380 }), () => undefined) });
    const st = fakeState({ chats: mockupChats() });
    const m = st.chats[0]!.messages.at(-1)!;
    const card = m.parts.find((p) => p.type === 'result')!;
    const { view } = card;
    card.view = { ...view!, video: null };
    const { emit } = await open(st);
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
    await userEvent.click(await within(await screen.findByRole('article')).findByRole('button', { name: 'Play' }));
    act(() => shell({ mode: 'attached', minimized: true, width: 380 }));
    emit({ thread: 't1', type: 'message', message: { ...m, thread: 't1', parts: m.parts.map((p) => (p.type === 'result' ? { ...p, view } : p)) } });
    await waitFor(() => expect(document.querySelector('video')).not.toBeNull());
    const video = document.querySelector('video')!;
    expect(video).not.toHaveAttribute('autoplay');
    pause.mockClear();
    fireEvent.play(video);
    expect(pause).toHaveBeenCalledOnce();
    pause.mockRestore();
  });

  it('says so once when Resolve closes under an open edit, and keeps the chat as it was', async () => {
    let shell: (s: ShellState) => void = () => undefined;
    fakeHost({ openPath: async () => undefined, onShell: (cb) => ((shell = cb), cb({ mode: 'attached', minimized: false, width: 380 }), () => undefined) });
    const st = fakeState({ chats: mockupChats() });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await open(st);
      await screen.findByRole('button', { name: 'Open in Resolve' });
      await userEvent.type(await box(), 'half a sent');
      const log = screen.getByRole('log');
      st.resolve = { state: 'offline' };
      act(() => shell({ mode: 'free', minimized: false, width: 420 }));
      await act(() => vi.advanceTimersByTimeAsync(5100));
      const line = () => screen.queryByText(/Your edit is saved as a video\. Open Resolve to see it on a timeline\./);
      expect(line()).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Open in Resolve' })).toBeNull();
      expect(screen.getByRole('log')).toBe(log); // the same chat, not opened again
      expect(await box()).toHaveValue('half a sent');

      st.resolve = { state: 'connected' };
      await act(() => vi.advanceTimersByTimeAsync(5100));
      expect(line()).toBeNull();
      st.resolve = { state: 'offline' };
      await act(() => vi.advanceTimersByTimeAsync(5100));
      expect(line()).toBeInTheDocument();
      await userEvent.type(await box(), '{Enter}');
      expect(line()).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('says nothing about Resolve when it was never open', async () => {
    await open(fakeState({ chats: mockupChats(), resolve: { state: 'missing' } }));
    await screen.findByRole('article');
    expect(screen.queryByText(/Resolve is closed/)).toBeNull();
  });

  it('says it’s paused only where something is waiting', async () => {
    const st = fakeState({ chats: [thread('t1', 'the bot beat me', [say('user', [ASKED]), say('editor', [work({ paused: true, eta: '' })])], { working: true })] });
    st.engine.paused = true;
    st.engine.reason = 'live';
    mount(st);
    await home();
    expect(screen.queryByText('Paused while you’re live')).toBeNull();
    await userEvent.click(await screen.findByRole('button', { name: /bot beat me/ }));
    expect(await screen.findByText('Paused while you’re live')).toBeInTheDocument();
    expect(screen.getByText('Paused')).toBeInTheDocument();
  });

  it('goes home when the chat is deleted elsewhere, and says when one can’t be opened', async () => {
    const st = fakeState({ chats: mockupChats() });
    const { emit } = await open(st);
    emit({ thread: 't1', type: 'deleted' });
    await home();
    st.chats = st.chats.filter((t) => t.id !== 't2');
    await userEvent.click(screen.getByRole('button', { name: /The Door Dash part/ }));
    expect(await screen.findByText(/Couldn’t open this chat/)).toBeInTheDocument();
  });

  it('reads the chat again after the connection drops, so nothing said meanwhile is missed', async () => {
    const st = fakeState({ chats: mockupChats() });
    const { WS } = await open(st);
    await screen.findByText('Edited in 7 min');
    st.chats[0]!.messages.push({ ...say('editor', ['Said while you were away.']), thread: 't1' });
    act(() => WS.instances.at(-1)!.close());
    expect(await screen.findByText(/Lost the connection/)).toBeInTheDocument();
    expect(await screen.findByText('Said while you were away.')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/Lost the connection/)).toBeNull());
  });

  it('puts replies that beat the first read on top of it', async () => {
    const st = fakeState();
    const { WS } = mount(st);
    await home();
    await userEvent.type(await box(), 'a short');
    // the engine answers before the panel has read the new chat
    const real = WS.prototype.send;
    vi.spyOn(WS.prototype, 'send').mockImplementation(function (this: InstanceType<typeof WS>, data: string) {
      real.call(this, data);
      if (data.includes('"chat.get"')) this.emit('chat.event', { thread: st.chats[0]!.id, type: 'message', message: { ...say('editor', ['Quick answer.'], Date.now() / 1000), thread: st.chats[0]!.id } });
    });
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(screen.getByRole('log')).toHaveTextContent('Quick answer.'));
  });
});

describe('what goes with a message', () => {
  it('picks a style for this chat only', async () => {
    const st = fakeState();
    st.settings.default_preset = 'none';
    st.presets.push(learnedPreset());
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: 'Style: No style' }));
    await userEvent.click(await screen.findByRole('menuitemradio', { name: 'Funny short' }));
    expect(screen.getByRole('button', { name: 'Style: Funny short' })).toBeInTheDocument();
    await userEvent.type(await box(), 'a short{Enter}');
    expect(calls(st, 'chat.send')[0]).toMatchObject({ style: 'funny_short' });
    expect(calls(st, 'settings.set')).toEqual([]);
  });

  it('adds pasted links and paths, and says which footage it will use', async () => {
    const st = fakeState();
    mount(st);
    await userEvent.click(await box());
    await userEvent.paste('https://www.youtube.com/watch?v=abc');
    await userEvent.paste('/Users/me/Movies/a b.mp4');
    await userEvent.paste(' like this');
    expect(await box()).toHaveValue(' like this');
    expect(screen.getByText('youtube.com/watch?v=abc')).toBeInTheDocument();
    expect(screen.getByText('The video you added')).toBeInTheDocument();
    await userEvent.keyboard('{Enter}');
    expect(calls(st, 'chat.send')[0]).toEqual({ thread: null, text: 'like this', footage: ['/Users/me/Movies/a b.mp4'], refs: ['https://www.youtube.com/watch?v=abc'] });
    expect(screen.queryByText('The video you added')).toBeNull();
  });

  it('adds what the plus button picks, and what is dropped anywhere', async () => {
    let drop: (e: FileDrop) => void = () => undefined;
    fakeHost({
      chooseFile: async () => '/v/kai.mp4',
      chooseFootage: async () => ['/v/one.mp4', '/v/Streams'],
      onFileDrop: (cb) => ((drop = cb), () => undefined),
    });
    const st = fakeState();
    mount(st);
    await home();
    for (const what of ['Add footage', 'Copy a video’s style']) {
      await userEvent.click(screen.getByRole('button', { name: 'Add' }));
      await userEvent.click(screen.getByRole('menuitem', { name: what }));
    }
    expect(await screen.findByText('Style to copy')).toBeInTheDocument();
    act(() => drop({ type: 'over', paths: [], x: 0, y: 0 }));
    expect(screen.getByText('Drop to add')).toBeInTheDocument();
    act(() => drop({ type: 'drop', paths: ['/v/two.mkv', '/v/notes.txt'], x: 0, y: 0 }));
    expect(screen.queryByText('Drop to add')).toBeNull();
    expect(screen.getByRole('alert')).toHaveTextContent('I left out the files that aren’t videos.');
    expect(screen.getByText('The 3 you added')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Remove Streams' }));
    await userEvent.click(screen.getByRole('button', { name: 'Send' })); // no words are needed
    expect(calls(st, 'chat.send')[0]).toEqual({ thread: null, text: '', footage: ['/v/one.mp4', '/v/two.mkv'], refs: ['/v/kai.mp4'] });
  });

  it('sorts out what was added', () => {
    for (const clip of ['https://clips.twitch.tv/FaintLight-Gull_1', 'https://www.twitch.tv/kai/clip/FaintLight?filter=clips']) {
      expect(fromPaste(clip)).toEqual({ kind: 'clip', value: clip });
      expect(asAttachment({ kind: 'clip', value: clip }).meta).toBe('Twitch clip');
      expect(addedLabel([{ kind: 'clip', value: clip }])).toBe('The clip you added');
    }
    expect(fromPaste('https://www.twitch.tv/videos/123?t=1h')).toEqual({ kind: 'twitch', value: 'https://www.twitch.tv/videos/123?t=1h' });
    for (const f of ['/v/chat 2241.json', '~/Downloads/chat.jsonl']) {
      expect(fromPaste(f)).toEqual({ kind: 'replay', value: f });
      expect(fromPath(f)).toEqual({ kind: 'replay', value: f });
    }
    expect(asAttachment({ kind: 'replay', value: '/v/chat 2241.json' })).toEqual({ name: 'chat 2241.json', meta: 'Chat from this stream', icon: 'chat' });
    expect(addedLabel([{ kind: 'replay', value: '/v/chat.json' }])).toBeNull(); // it isn't footage
    expect(withAdded([{ kind: 'replay', value: 'a' }], [{ kind: 'replay', value: 'b' }]).map((a) => a.value)).toEqual(['b']);
    expect(fromPath('/v/notes.txt')).toBeNull();
    expect(fromPaste('see https://youtu.be/x')).toBeNull();
    expect(fromPaste('/not a video.txt')).toBeNull();
    expect(fromPaste('and/or')).toBeNull();
    expect(isFootage('/v/Streams')).toBe(true);
    expect(isFootage('/v/notes.txt')).toBe(false);
    const two = withAdded([{ kind: 'twitch', value: 'a' }], [{ kind: 'twitch', value: 'b' }, { kind: 'footage', value: '/v/x' }, { kind: 'footage', value: '/v/x' }]);
    expect(two.map((a) => a.value)).toEqual(['b', '/v/x']);
    expect(addedLabel(two)).toBe('The folder you added');
    expect(asAttachment({ kind: 'footage', value: '/v/Streams/' })).toEqual({ name: 'Streams', icon: 'folder' });
  });
});

describe('changing an edit', () => {
  const chat = (parts: ChatPart[] = []) => {
    const st = fakeState({ chats: mockupChats() });
    if (parts.length) st.chats[0]!.messages.push({ ...say('editor', parts), thread: 't1' });
    return st;
  };
  const open = async (st: FakeState) => {
    const m = mount(st);
    await userEvent.click(await screen.findByRole('button', { name: /bot beat me/ }));
    await screen.findByText('Edited in 7 min');
    return m;
  };
  const menu = async (name: string) => {
    await userEvent.click(screen.getByRole('button', { name: 'Add' }));
    await userEvent.click(await screen.findByRole('menuitem', { name }));
  };
  const offline = (st: FakeState) => ((st.resolve = { state: 'offline' }), st);

  it('shows a plan with Apply as the one main button, and follows it to Undo', async () => {
    const st = chat([plan()]);
    const { emit } = await open(st);
    const card = screen.getByRole('region', { name: 'Plan' });
    expect(card).toHaveTextContent('Bigger captions4 captions, 0:08 to 0:14');
    expect(document.querySelectorAll('.ca-panel__chat .ca-btn--primary')).toHaveLength(1);
    await userEvent.click(within(card).getByRole('button', { name: 'Apply' }));
    const m = st.chats[0]!.messages.at(-1)!;
    expect(calls(st, 'chat.act')[0]).toMatchObject({ message: m.id, action: 'apply' });
    const now = (over: Parameters<typeof plan>[0]) => emit({ thread: 't1', type: 'message', message: { ...m, parts: [plan(over)] } });
    now({ status: 'applying' });
    expect(within(card).getByRole('button', { name: 'Discard' })).toBeDisabled();
    now({ status: 'applied', n: 2, undo: true });
    expect(card).toHaveTextContent('Applied as version 2');
    await userEvent.click(within(card).getByRole('button', { name: 'Undo' }));
    expect(calls(st, 'chat.act')[1]).toMatchObject({ action: 'undo' });
    now({ status: 'applied', n: 2, undo: false }); // another change came after it
    expect(within(card).queryByRole('button')).toBeNull();
    now({ status: 'undone', n: 2 });
    expect(within(card).getAllByRole('button').map((b) => b.textContent)).toEqual(['Apply']);
    now({ status: 'discarded' });
    expect(screen.getByRole('region', { name: 'Plan' })).toHaveTextContent('Discarded. Nothing was changed.');
    expect(within(screen.getByRole('region', { name: 'Plan' })).queryByRole('button')).toBeNull();
  });

  it('leaves out one line of a plan, and shows the words a guess came from', async () => {
    const ops = [
      { kind: 'caption' as const, label: 'Bigger captions', detail: '', ask: 0 },
      { kind: 'music' as const, label: 'Quieter voice', detail: '', ask: 1, said: 'turn me down a touch' },
    ];
    const st = chat([plan({ ops })]);
    const { emit } = await open(st);
    const card = screen.getByRole('region', { name: 'Plan' });
    expect(card).toHaveTextContent('You said “turn me down a touch”');
    await userEvent.click(within(card).getByRole('button', { name: 'Leave out: Quieter voice' }));
    const m = st.chats[0]!.messages.at(-1)!;
    expect(calls(st, 'chat.act')).toEqual([{ message: m.id, action: 'leave_out', args: { ask: 1, plan_id: 'p1' } }]);
    const now = (over: Parameters<typeof plan>[0]) => emit({ thread: 't1', type: 'message', message: { ...m, parts: [plan(over)] } });
    now({ ops, status: 'applying' });
    expect(within(card).queryByRole('button', { name: /Leave out/ })).toBeNull();
    now({ ops: ops.slice(0, 1) }); // with one line, Discard is the same
    expect(within(card).queryByRole('button', { name: /Leave out/ })).toBeNull();
    now({ ops: ops.map(({ ask: _ask, ...o }) => o) }); // a plan from before this was possible
    expect(within(card).queryByRole('button', { name: /Leave out/ })).toBeNull();
  });

  it('lists the versions behind the title, and goes back to one', async () => {
    const st = chat();
    await open(st);
    expect(await box()).toHaveAttribute('placeholder', 'Ask for a change');
    expect(screen.getByText('This edit')).toBeInTheDocument();
    const title = screen.getByRole('button', { name: 'I can’t believe the bot beat me' });
    await userEvent.click(title);
    const list = await screen.findByRole('list', { name: 'Versions' });
    expect(title).toHaveAttribute('aria-expanded', 'true');
    expect(within(list).getAllByRole('listitem').map((x) => x.textContent)).toEqual([expect.stringContaining('Current'), expect.stringContaining('First version')]);
    await userEvent.click(within(list).getByRole('button', { name: 'Revert' }));
    expect(calls(st, 'chat.use_version')).toEqual([{ thread: 't1', version: 1 }]);
    expect(screen.queryByRole('list', { name: 'Versions' })).toBeNull();
  });

  it('uses the range in Resolve, shows it, and lets go of it', async () => {
    const st = chat();
    st.polish.selection = { state: 'no_timeline' };
    await open(st);
    await waitFor(() => expect(calls(st, 'resolve.status').length).toBeGreaterThan(0));
    await menu('Use the range in Resolve');
    expect(await screen.findByRole('alert')).toHaveTextContent('Open the edit’s timeline in Resolve');
    st.polish.selection = { state: 'ok', ...polishRange() };
    await menu('Use the range in Resolve');
    const clear = await screen.findByRole('button', { name: 'Stop using the range' });
    expect(screen.queryByRole('alert')).toBeNull();
    const got = fromResolve(st.polish.selection);
    expect(screen.getByText(rangesLabel(got)!)).toBeInTheDocument();
    expect(await box()).toHaveFocus();
    await userEvent.type(await box(), 'bigger captions{Enter}');
    expect(calls(st, 'chat.send')[0]).toEqual({ thread: 't1', text: 'bigger captions', ranges: got });
    expect(clear).not.toBeInTheDocument(); // it was for that message only
  });

  it('brings in the notes on the markers, which need no words', async () => {
    const st = chat();
    st.polish.selection = { state: 'ok', ...polishRange(), fps: 60, reviews: [{ in: 480, out: 840, note: 'bigger captions' }, { in: 900, out: 960, note: ' ' }, { in: 1200, out: 1260, note: 'no zoom' }] };
    await open(st);
    await menu('Use the range in Resolve');
    expect(await screen.findByText('2 parts of this edit')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Remove 0:20–0:21' }));
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(calls(st, 'chat.send')[0]).toMatchObject({ text: '', ranges: [{ in_s: 8, out_s: 14, note: 'bigger captions' }] });
  });

  it('picks parts of the video with Resolve closed, by keyboard too', async () => {
    const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
    const videoUrl = vi.fn(async (p: string) => `asset://localhost${p}`);
    fakeHost({ videoUrl });
    const st = offline(chat());
    await open(st);
    await menu('Pick a part of this edit');
    const picker = await screen.findByRole('region', { name: 'Pick a part' });
    await waitFor(() => expect(picker.querySelector('video')).toHaveAttribute('src', expect.stringContaining('bot.mp4')));
    const [start, end] = within(picker).getAllByRole('slider');
    expect(start).toHaveFocus();
    await userEvent.keyboard('{PageUp}{PageUp}{ArrowRight}');
    expect(start).toHaveAttribute('aria-valuenow', '2.1');
    expect(pause).toHaveBeenCalled(); // moving a handle shows that picture
    act(() => end!.focus());
    await userEvent.keyboard('{Home}');
    expect(end).toHaveAttribute('aria-valuenow', '2.6'); // never past the other one
    await userEvent.keyboard('{End}');
    expect(end).toHaveAttribute('aria-valuenow', '58');
    const note = within(picker).getByRole('textbox', { name: 'What to change here' });
    await userEvent.type(note, 'no zoom{Enter}');
    expect(note).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Remove 0:02–0:58' })).toBeInTheDocument();
    await userEvent.type(note, 'louder music{Enter}');
    await userEvent.click(within(picker).getByRole('button', { name: 'Done' }));
    expect(await box()).toHaveFocus();
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    const edit = { job: 'e1', deliverable: 'short_01', version: 1, in_s: 2.1, out_s: 58 };
    expect(calls(st, 'chat.send')[0]).toMatchObject({ ranges: [{ ...edit, note: 'no zoom' }, { ...edit, note: 'louder music' }] });
  });

  it('keeps a picked part when the edit moves on, so the change never spreads to all of it', async () => {
    const st = offline(chat());
    const { emit } = await open(st);
    await menu('Pick a part of this edit');
    await userEvent.click(await screen.findByRole('button', { name: 'Use this part' }));
    expect(screen.queryByRole('region', { name: 'Pick a part' })).toBeNull();
    expect(screen.getByText('Only 0:00–0:03')).toBeInTheDocument();
    const { messages: _m, source: _s, paused: _p, ...t } = st.chats[0]!;
    st.chats[0]!.current = { job: 'e1', deliverable: 'short_01', version: 2 };
    emit({ thread: 't1', type: 'thread', summary: { ...t, current: st.chats[0]!.current } });
    expect(screen.getByText('Only 0:00–0:03')).toBeInTheDocument();
    await userEvent.type(await box(), 'bigger captions{Enter}');
    expect(calls(st, 'chat.send')[0]).toMatchObject({ ranges: [{ version: 1, in_s: 0, out_s: 3 }] }); // the engine refuses it
  });

  it('uses In and Out when they are set, even with notes on the timeline', () => {
    const got = { state: 'ok' as const, ...polishRange(), fps: 60, reviews: [{ in: 480, out: 840, note: 'bigger captions' }] };
    expect(fromResolve({ ...got, in_out: true })).toEqual([expect.objectContaining({ in_s: got.range.in_s, out_s: got.range.out_s })]);
    expect(fromResolve({ ...got, in_out: true })[0]).not.toHaveProperty('note');
    expect(fromResolve({ ...got, in_out: false })[0]).toMatchObject({ in_s: 8, note: 'bigger captions' });
  });

  it('has no part to pick before there is an edit, and shows the ones that were sent', async () => {
    const sent: ChatPart = { type: 'range', ranges: [{ in_s: 8, out_s: 14, note: 'bigger captions' }, { in_s: 3700, out_s: 3725 }] };
    const st = offline(fakeState({ chats: [thread('t1', 'the bot beat me', [{ ...say('user', [sent]) }])] }));
    mount(st);
    await userEvent.click(await screen.findByRole('button', { name: /bot beat me/ }));
    expect(await screen.findByText('0:08–0:14')).toBeInTheDocument();
    expect(screen.getByText('bigger captions')).toBeInTheDocument();
    expect(screen.getByText('1:01:40–1:02:05')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Add' }));
    expect(screen.queryByRole('menuitem', { name: /part of this edit|range/ })).toBeNull();
    expect(rangeLabel({ in_s: 4, out_s: 4.2 })).toBe('0:04');
  });
});

describe('clips to pick from', () => {
  const show = async (over: Parameters<typeof clips>[0] = {}, offline = false) => {
    const st = fakeState({ chats: mockupChats(), ...(offline ? { resolve: { state: 'offline' as const } } : {}) });
    const m = { ...say('editor', ['These stood out.', clips(over)]), thread: 't1' };
    st.chats[0]!.messages.push(m);
    const made = mount(st);
    await userEvent.click(await screen.findByRole('button', { name: /bot beat me/ }));
    const list = await screen.findByRole('group', { name: 'Clips to pick from' });
    return { st, m, list, ...made };
  };
  const card = (list: HTMLElement, name: RegExp) => within(list).getByRole('button', { name });

  it('ticks at once, counts, and builds what is ticked', async () => {
    const { st, m, list } = await show();
    expect(screen.getByRole('button', { name: 'Build 1 short' })).toBeEnabled();
    expect(document.querySelectorAll('.ca-panel__chat .ca-btn--primary')).toHaveLength(1);
    await userEvent.click(card(list, /^Chat guesses Peru/));
    expect(card(list, /^Chat guesses Peru/)).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(screen.getByRole('button', { name: 'Build 2 shorts' }));
    expect(calls(st, 'chat.act')).toEqual([
      { message: m.id, action: 'pick', args: { key: 'v1:clip_02', on: true } },
      expect.objectContaining({ message: m.id, action: 'build' }),
    ]);
  });

  it('works by keyboard: down, space, enter', async () => {
    const { st, list } = await show();
    card(list, /^I can’t believe/).focus();
    await userEvent.keyboard('{ArrowDown}');
    expect(card(list, /^Chat guesses Peru/)).toHaveFocus();
    await userEvent.keyboard(' {ArrowUp}{ArrowUp}');
    expect(card(list, /^I can’t believe/)).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    expect(calls(st, 'chat.act').map((c) => c.action)).toEqual(['pick', 'build']);
  });

  it('builds in the style picked in the strip', async () => {
    const { st } = await show();
    await userEvent.click(await screen.findByRole('button', { name: /^Style: / }));
    await userEvent.click(await screen.findByRole('menuitemradio', { name: /Square short/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Build 1 short' }));
    expect(calls(st, 'chat.act').at(-1)).toMatchObject({ action: 'build', args: { style: 'shorts_1x1' } });
  });

  it('has nothing to build until one is picked, and shows more when there are more', async () => {
    const { st, m, list, emit } = await show();
    await userEvent.click(card(list, /^I can’t believe/));
    expect(screen.getByRole('button', { name: 'Pick one to build' })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: 'Show more' }));
    expect(calls(st, 'chat.act').at(-1)).toMatchObject({ message: m.id, action: 'more' });
    emit({ thread: 't1', type: 'message', message: { ...m, parts: [clips({ more: false })] } });
    expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Build 1 short' })).toBeEnabled(); // what the engine says wins
  });

  it('plays a clip on the timeline when Resolve is open', async () => {
    const { st, list } = await show();
    await userEvent.click(await within(list).findByRole('button', { name: 'Play Chat guesses Peru in two seconds, 0:27' }));
    expect(await within(list).findByRole('status')).toHaveTextContent('Press play there.');
    expect(calls(st, 'clips.preview')).toEqual([{ vod: 'v1', id: 'clip_02' }]);
  });

  it('plays a clip here when Resolve is closed, one at a time', async () => {
    fakeHost({ videoUrl: async (p) => `asset://${p}` });
    const { list } = await show({}, true);
    await userEvent.click(await within(list).findByRole('button', { name: /^Play Chat guesses/ }));
    await waitFor(() => expect(document.querySelector('video')).toHaveAttribute('src', expect.stringContaining('clip_02.mp4')));
    await userEvent.click(within(list).getByRole('button', { name: /^Play The one with/ }));
    await waitFor(() => expect(document.querySelector('video')).toHaveAttribute('src', expect.stringContaining('clip_03.mp4')));
    expect(document.querySelectorAll('video')).toHaveLength(1);
    fireEvent.error(document.querySelector('video')!);
    expect(await within(list).findByRole('status')).toHaveTextContent('Couldn’t play it here.');
  });

  it('has nothing to play when the stream is gone', async () => {
    fakeHost({ videoUrl: async (p) => `asset://${p}` });
    const base = clips();
    const { list } = await show({ clips: base.type === 'clips' ? base.clips.map((c) => ({ ...c, gone: true })) : [] }, true);
    expect(within(list).queryByRole('button', { name: /^Play/ })).toBeNull();
  });
});

describe('around the panel', () => {
  it('tells the window while you type and when you send', async () => {
    const typing = vi.fn(async () => undefined);
    fakeHost({ typing });
    mount(fakeState());
    await home();
    await userEvent.type(await box(), 'ab{Enter}');
    expect(typing.mock.calls).toEqual([[true], [true], [false]]);
  });

  it('minimized: shows an edit being ready, and opens on it', async () => {
    let shell: (s: ShellState) => void = () => undefined;
    fakeHost({ onShell: (cb) => ((shell = cb), () => undefined), setStatus: async () => undefined, minimize: async () => undefined });
    const st = fakeState({ chats: [thread('t1', 'the bot beat me', [say('user', [ASKED]), say('editor', [UNDERSTOOD, worked()])])] });
    const { answer } = mount(st);
    await home();
    act(() => shell({ mode: 'attached', minimized: true, width: 380 }));
    expect(screen.getByRole('button', { name: 'Open Content Automator' })).toBeInTheDocument();
    answer('t1', ['Done.', result()]);
    expect(screen.getByRole('button', { name: 'Open Content Automator, edit ready' })).toBeInTheDocument();
    act(() => shell({ mode: 'attached', minimized: false, width: 380 }));
    expect(await screen.findByRole('article', { name: 'I can’t believe the bot beat me' })).toBeInTheDocument();
  });

  it('shows the engine’s notifications, but not for the chat on screen, and a click opens theirs', async () => {
    let click: (thread: string) => void = () => undefined;
    let allowed = false;
    const canNotify = vi.fn(async (ask: boolean) => (allowed ||= ask));
    const notify = vi.fn(async () => undefined);
    fakeHost({ canNotify, notify, onOpenChat: (cb) => ((click = cb), () => undefined) });
    const st = fakeState({ chats: mockupChats() });
    const { WS, answer } = mount(st);
    await home();
    await waitFor(() => expect(canNotify.mock.calls).toEqual([[false]]));
    expect(calls(st, 'notify.here')).toEqual([]); // not allowed: the engine keeps showing its own
    answer('t2', [work()]);
    answer('t2', [work()]);
    await waitFor(() => expect(calls(st, 'notify.here')).toEqual([{ on: true }]));
    expect(canNotify.mock.calls.slice(0, 2)).toEqual([[false], [true]]); // asked when something was being made

    const tell = (thread: string | null) => act(() => WS.instances.at(-1)!.emit('notify', { title: 'Your edit is ready', body: 'The Door Dash part', thread }));
    tell('t2');
    await waitFor(() => expect(notify).toHaveBeenCalled());
    expect(notify).toHaveBeenCalledExactlyOnceWith({ title: 'Your edit is ready', body: 'The Door Dash part', thread: 't2' });
    act(() => click('t2'));
    expect(await screen.findByRole('log')).toHaveTextContent('The Door Dash part');
    tell('t2');
    expect(notify).toHaveBeenCalledOnce();
    tell(null);
    await waitFor(() => expect(notify).toHaveBeenCalledTimes(2));

    allowed = false; // turned off in System Settings: the engine shows that one, and the next
    tell(null);
    await waitFor(() => expect(calls(st, 'notify.here')).toEqual([{ on: true }, { on: false, missed: true }]));
    expect(notify).toHaveBeenCalledTimes(2);
  });

  it('drops the width it held for the slide once it’s a window of its own', async () => {
    let shell: (s: ShellState) => void = () => undefined;
    fakeHost({ onShell: (cb) => ((shell = cb), () => undefined), setStatus: async () => undefined, minimize: async () => undefined });
    mount(fakeState());
    await home();
    const root = document.querySelector<HTMLElement>('.ca-window')!;
    act(() => shell({ mode: 'attached', minimized: true, width: 5000 }));
    expect(root.style.width).toBe('5000px');
    act(() => shell({ mode: 'attached', minimized: false, width: 5000 }));
    expect(root.style.width).toBe('5000px'); // still sliding out
    act(() => shell({ mode: 'free', minimized: false, width: 5000 }));
    expect(root.style.width).toBe('');
  });

  it('sends the same thing again under the same name when no answer came', async () => {
    const st = fakeState();
    const { WS } = mount(st);
    await home();
    const keys = () => st.calls.filter((c) => c.method === 'chat.send').map((c) => c.params.key);
    const lose = async (what: string) => {
      st.silent = ['chat.send']; // it got there, and the connection dropped before the answer
      await userEvent.type(await box(), what);
      const before = WS.instances.length;
      act(() => WS.instances.at(-1)!.close());
      await waitFor(() => expect(WS.instances.length).toBeGreaterThan(before));
      st.silent = [];
      await waitFor(() => expect(screen.queryByText(/Lost the connection/)).toBeNull());
    };
    await lose('the raid{Enter}');
    expect(await box()).toHaveValue('the raid');
    await lose('{Enter}');
    await lose(' too{Enter}');
    const [first, second, third] = keys();
    expect(first).toBeTruthy();
    expect(second).toBe(first);
    expect(third).not.toBe(first); // different words are a different message
  });

  it('says how long ago in the shortest way', () => {
    const now = 1_000_000_000_000;
    expect([0, 300, 7200, 864_000].map((s) => ago(now / 1000 - s, now))).toEqual(['now', '5m', '2h', '10d']);
  });
});
