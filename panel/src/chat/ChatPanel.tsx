import { useCallback, useEffect, useRef, useState } from 'react';
import { host } from '../api/host';
import type { Settings } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { ago, plainError } from '../app/format';
import { usePanel } from '../app/Panel';
import { Banner, Composer, ContextStrip, EditList, PanelBar, Thinking, VersionList, type PlusMenuItem } from '../ui';
import { addedLabel, asAttachment, fromPaste, isFootage, withAdded, type Added } from './attach';
import { Message, isOpen, planOpen, unanswered } from './Message';
import { PartPicker } from './PartPicker';
import { NO_RANGE, fromResolve, rangeRows, rangesLabel } from './ranges';
import { useChat, useChatList } from './useChat';
import { useDrop } from './useDrop';
import type { ChatRange, ChatSend, ChatThread, ChatVersion, ResultPart, ResultView } from './types';
import './Chat.css';

export type ChatView = { at: 'home' } | { at: 'all' } | { at: 'chat'; id: string; since: number };

/** What's typed and added but not sent. Kept for each chat, and one for a new edit. */
export interface Draft {
  text: string;
  added: Added[];
  /** The parts of the edit it's about. */
  ranges?: ChatRange[];
  style?: string;
  /** It was sent, but the answer never came: the same thing sent again goes under the same key. */
  tried?: { key: string; what: string };
}
export type Drafts = Record<string, Draft>;
const EMPTY: Draft = { text: '', added: [] };
const NEW = 'new';
export const NO_STYLE = 'none';
const MAX_TEXT = 500;
const MAX_RANGES = 20; // as many as the engine takes in one message
const RECENT = 3;

const MENU: PlusMenuItem[] = [
  { id: 'footage', label: 'Add footage', icon: 'film' },
  { id: 'style', label: 'Copy a video’s style', icon: 'wand' },
];

/** The edit that's open, as the chat last showed it. */
function openResult(chat?: ChatThread): { part: ResultPart; view: ResultView } | undefined {
  for (const m of [...(chat?.messages ?? [])].reverse())
    for (const part of m.parts) if (part.type === 'result' && part.view && isOpen(part, chat?.current)) return { part, view: part.view };
  return undefined;
}

export interface ChatPanelProps {
  settings: Settings;
  view: ChatView;
  onView: (v: ChatView) => void;
  onSettings: () => void;
  drafts: Drafts;
  onDrafts: (f: (d: Drafts) => Drafts) => void;
  /** The engine can't be reached right now: say so, keep everything on screen. */
  lost?: boolean;
}

export function ChatPanel({ settings, view, onView, onSettings, drafts, onDrafts, lost }: ChatPanelProps) {
  const { client } = useDaemon();
  const { windowed, onMinimize } = usePanel();
  const list = useChatList();
  const id = view.at === 'chat' ? view.id : null;
  const { chat, error } = useChat(id, () => onView({ at: 'home' }));
  const presets = useRpc('presets.list', undefined, { onSettings: true });
  const engine = useRpc('engine.status', undefined, { onEvents: true, intervalMs: 5000 });
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 5000 });
  const [problem, setProblem] = useState<string>();
  const [picking, setPicking] = useState(false);
  const [versions, setVersions] = useState<ChatVersion[]>();
  const dock = useRef<HTMLDivElement>(null);

  const key = id ?? NEW;
  const draft = drafts[key] ?? EMPTY;
  const change = useCallback(
    (at: string, f: (d: Draft) => Draft) => onDrafts((all) => ({ ...all, [at]: f(all[at] ?? EMPTY) })),
    [onDrafts],
  );
  const add = useCallback((more: Added[]) => change(key, (d) => ({ ...d, added: withAdded(d.added, more) })), [change, key]);

  // The box is where every view starts, and the row that was clicked is gone.
  useEffect(() => {
    dock.current?.querySelector('textarea')?.focus();
    setProblem(undefined);
    setPicking(false);
    setVersions(undefined);
  }, [view]);

  // Another version is open now: the list of them is old, and so is the picture in the picker. Parts already picked
  // stay with the message: the engine says they're from another version, where dropping them would change it all.
  const now = chat?.current;
  const at = now ? `${now.job}/${now.deliverable}/${now.version}` : '';
  useEffect(() => {
    setVersions(undefined);
    setPicking(false);
  }, [id, at]);

  const over = useDrop((paths) => {
    const ok = paths.filter((p) => p && isFootage(p));
    if (ok.length) add(ok.map((value) => ({ kind: 'footage', value })));
    setProblem(
      ok.length === paths.length ? undefined
      : paths.some((p) => !p) ? 'Dropping doesn’t work here. Use the plus button instead.'
      : ok.length ? 'I left out the files that aren’t videos.'
      : 'I can only edit videos, like mp4, mov or mkv.',
    );
  });

  const send = async (text: string, extra: Omit<Draft, 'text'> = { added: [] }) => {
    setProblem(undefined);
    setClosed(false);
    void host()?.typing?.(false);
    const p: ChatSend = { thread: id, text };
    const footage = extra.added.filter((a) => a.kind === 'footage').map((a) => a.value);
    const refs = extra.added.filter((a) => a.kind !== 'footage').map((a) => a.value);
    if (footage.length) p.footage = footage;
    if (refs.length) p.refs = refs;
    if (extra.ranges?.length) p.ranges = extra.ranges;
    if (extra.style !== undefined) p.style = extra.style;
    const what = JSON.stringify(p);
    p.key = extra.tried?.what === what ? extra.tried.key : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    const since = Date.now() / 1000 - 1; // the engine's clock is this Mac's; its rounding may not be
    try {
      const got = await client.call('chat.send', p);
      if (!id) onView({ at: 'chat', id: got.thread.id, since });
    } catch (e) {
      setProblem(`Couldn’t send that: ${plainError(e instanceof Error ? e.message : String(e))}`);
      return { key: p.key, what };
    }
    return null;
  };
  const sendDraft = (text: string) => {
    const was = { ...draft, text };
    change(key, () => EMPTY);
    setPicking(false);
    void send(text, was).then((tried) => {
      // give it back, unless something new has been typed meanwhile
      if (tried) change(key, (d) => (d.text || d.added.length || d.ranges?.length ? d : { ...was, tried }));
    });
  };

  const pick = async (what: string) => {
    const h = host();
    if (!h?.chooseFile) return setProblem('Drop a video on the panel, or paste its link or path.');
    try {
      if (what === 'style') {
        const f = await h.chooseFile();
        if (f) add([{ kind: 'style', value: f }]);
        return;
      }
      const got = h.chooseFootage ? await h.chooseFootage(settings.folders.vods) : [await h.chooseFile(settings.folders.vods)];
      add(got.flatMap((value) => (value ? [{ kind: 'footage' as const, value }] : [])));
    } catch {
      setProblem('Couldn’t open the file picker. Drop the video on the panel instead.');
    }
  };

  const connected = resolve.data?.state === 'connected';
  const shown = openResult(chat);
  // Resolve closing under an open edit is worth a line. Being closed from the start isn't.
  const wasConnected = useRef(false);
  const [closed, setClosed] = useState(false);
  const known = !!resolve.data;
  const hasEdit = !!shown;
  useEffect(() => {
    if (!known) return;
    if (connected || !hasEdit) setClosed(false);
    else if (wasConnected.current) setClosed(true);
    wasConnected.current = connected;
  }, [known, connected, hasEdit]);
  const duration = shown?.view.duration_s;
  const ranges = draft.ranges ?? [];
  const setRanges = (f: (r: ChatRange[]) => ChatRange[]) => change(key, (d) => ({ ...d, ranges: f(d.ranges ?? []).slice(-MAX_RANGES) }));
  const fromTimeline = async () => {
    setProblem(undefined);
    try {
      const got = await client.call('polish.selection', {});
      if (got.state !== 'ok') return setProblem(NO_RANGE[got.state]);
      setRanges(() => fromResolve(got));
      dock.current?.querySelector('textarea')?.focus();
    } catch (e) {
      setProblem(`Couldn’t read the range in Resolve: ${plainError(e instanceof Error ? e.message : String(e))}`);
    }
  };
  const menu: PlusMenuItem[] = [
    ...MENU,
    ...(connected ? [{ id: 'range', label: 'Use the range in Resolve', icon: 'flag' as const }]
    : duration ? [{ id: 'part', label: 'Pick a part of this edit', icon: 'flag' as const }]
    : []),
  ];
  const onMenu = (what: string) => {
    if (what === 'range') void fromTimeline();
    else if (what === 'part') setPicking(true);
    else void pick(what);
  };
  const closePicker = () => {
    setPicking(false);
    dock.current?.querySelector('textarea')?.focus();
  };
  const toggleVersions = async () => {
    if (versions) return setVersions(undefined);
    try {
      setVersions((await client.call('chat.versions', { thread: id! })).versions);
    } catch (e) {
      setProblem(`Couldn’t read the versions: ${plainError(e instanceof Error ? e.message : String(e))}`);
    }
  };
  const useVersion = async (n: string) => {
    const v = versions?.find((x) => `v${x.n}` === n);
    setVersions(undefined);
    if (!v) return;
    try {
      await client.call('chat.use_version', { thread: id!, version: v.version });
    } catch (e) {
      setProblem(`Couldn’t go back to that version: ${plainError(e instanceof Error ? e.message : String(e))}`);
    }
  };

  const names = presets.data?.presets ?? [];
  const wanted = draft.style ?? chat?.style ?? settings.default_preset;
  const styled = names.some((p) => p.slug === wanted) ? wanted : NO_STYLE;
  const styles = [
    { id: NO_STYLE, label: 'No style', aspect: '', checked: styled === NO_STYLE },
    ...names.map((p) => ({ id: p.slug, label: p.name, aspect: p.aspect, checked: styled === p.slug })),
  ];
  const source = id ? chat?.source : list?.source;
  const added = addedLabel(draft.added);
  const rows = rangeRows(ranges);
  const planning = planOpen(chat?.messages ?? []);
  const choosing = !!chat?.messages.at(-1)?.parts.some((p) => p.type === 'clips');
  const working = !!chat?.working;
  const paused = working && !!engine.data?.paused;
  const open = (to: string) => onView({ at: 'chat', id: to, since: Date.now() / 1000 });
  const items = (list?.threads ?? []).map((t) => ({ id: t.id, label: t.title, when: ago(t.updated_at), working: t.working }));

  return (
    <>
      <PanelBar
        title={chat?.title ?? list?.threads.find((t) => t.id === id)?.title ?? 'Edits'}
        windowed={windowed}
        onMinimize={onMinimize}
        onSettings={onSettings}
        onNew={() => onView({ at: 'home' })}
        onBack={view.at === 'home' ? undefined : () => onView({ at: 'home' })}
        onTitle={id && chat?.current ? () => void toggleVersions() : undefined}
        titleOpen={!!versions}
      />
      {versions ? (
        <section className="ca-chat__versions" aria-label="Versions of this edit" onKeyDown={(e) => e.key === 'Escape' && setVersions(undefined)}>
          <VersionList versions={versions.map((v) => ({ id: `v${v.n}`, note: v.note, time: ago(Date.parse(v.time) / 1000), current: v.current }))} onRevert={(v) => void useVersion(v)} />
        </section>
      ) : null}
      {view.at === 'home' ? (
        <main className="ca-panel__view" key="home">
          <EditList items={items} limit={RECENT} onPick={open} onAll={() => onView({ at: 'all' })} />
          <div className="ca-panel__empty">
            <h1 className="display">What do you want to edit?</h1>
          </div>
        </main>
      ) : view.at === 'all' ? (
        <main className="ca-panel__view" key="all">
          <div className="ca-chat__all">
            <EditList items={items} onPick={open} />
          </div>
        </main>
      ) : (
        <main className="ca-panel__view" key={view.id}>
          {/* laid out from the bottom up, so it stays at the newest line unless you scroll away */}
          <div className="ca-panel__scroll" tabIndex={0} role="log" aria-label="Conversation">
            <div className="ca-panel__chat">
              {chat?.messages.map((m, i) => (
                <Message
                  key={m.id}
                  m={m}
                  last={i === chat.messages.length - 1}
                  fresh={m.created_at >= view.since}
                  planning={planning}
                  choosing={choosing}
                  current={now}
                  onSay={(text) => void send(text)}
                  onAct={(message, action, args) =>
                    client.call('chat.act', { message, action, args: action === 'build' && draft.style !== undefined ? { ...args, style: draft.style } : args }).catch((e: Error) => setProblem(`Couldn’t do that: ${plainError(e.message)}`))
                  }
                />
              ))}
              {chat && unanswered(chat.messages) ? <Thinking text="Thinking" /> : null}
              {picking && shown && duration ? (
                <PartPicker
                  duration={duration}
                  aspect={shown.view.aspect}
                  video={shown.view.video}
                  thumbnail={shown.view.thumbnail}
                  added={ranges.length}
                  onAdd={(r) => {
                    const { job, deliverable } = shown.part;
                    const part = { ...r, job, deliverable, version: now?.version };
                    // one without a note is what the message is about, so it's the only one
                    setRanges((all) => (part.note ? [...all.filter((x) => x.note), part] : [part]));
                  }}
                  onClose={closePicker}
                />
              ) : null}
              {error ? <p className="ca-chat__gone">Couldn’t open this chat. It may have been deleted.</p> : null}
            </div>
          </div>
        </main>
      )}
      <div className="ca-panel__dock" ref={dock}>
        {lost ? (
          <Alert icon="alert" tone="warn">
            Lost the connection to the engine. Reconnecting…
          </Alert>
        ) : problem ? (
          <Alert icon="alert" tone="danger">
            {problem}
          </Alert>
        ) : paused ? (
          <Alert icon="pause" title={engine.data?.reason === 'hand' ? 'Paused while you’re streaming' : 'Paused while you’re live'}>
            It picks up again when you stop streaming.
          </Alert>
        ) : closed && shown ? (
          <Alert title="Resolve is closed">
            {shown.view.video ? 'Your edit is saved as a video.' : 'Your edit is safe. Press Play to make a video of it.'} Open Resolve to see it on a timeline.
          </Alert>
        ) : null}
        <ContextStrip
          source={added ?? (chat?.current ? 'This edit' : (source?.label ?? ' '))}
          icon={added || chat?.current ? 'film' : source?.icon}
          range={rangesLabel(ranges)}
          onClearRange={() => setRanges(() => [])}
          styles={styles}
          onStyle={(style) => change(key, (d) => ({ ...d, style }))}
        />
        <Composer
          placeholder={ranges.length && !rows.length ? 'What to change there' : chat?.current ? 'Ask for a change' : id ? 'Say what you want' : 'A short of the funniest moment'}
          value={draft.text}
          maxLength={MAX_TEXT}
          onChange={(text) => {
            change(key, (d) => ({ ...d, text }));
            if (text) void host()?.typing?.(true);
          }}
          onSend={sendDraft}
          onPasteText={(text) => {
            const got = fromPaste(text);
            if (got) add([got]);
            return !!got;
          }}
          menu={menu}
          onMenu={onMenu}
          attachments={[...draft.added.map(asAttachment), ...rows]}
          onRemoveAttachment={(i) =>
            i < draft.added.length ? change(key, (d) => ({ ...d, added: d.added.filter((_, j) => j !== i) }))
            : setRanges((all) => all.filter((_, j) => j !== i - draft.added.length))
          }
          working={working}
          onStop={() => id && void client.call('chat.stop', { thread: id }).catch((e: Error) => setProblem(`Couldn’t stop it: ${plainError(e.message)}`))}
          disabled={lost}
        />
      </div>
      {over ? (
        <div className="ca-chat__drop" aria-hidden>
          <span className="title">Drop to add</span>
        </div>
      ) : null}
    </>
  );
}

function Alert(p: Parameters<typeof Banner>[0]) {
  return (
    <div className="ca-panel__alert">
      <Banner {...p} />
    </div>
  );
}
