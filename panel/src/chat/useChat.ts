import { useCallback, useEffect, useRef, useState } from 'react';
import { useDaemon } from '../app/daemon';
import type { ChatEvent, ChatMessageData, ChatSource, ChatSummary, ChatThread } from './types';

export interface ChatList {
  threads: ChatSummary[];
  source: ChatSource;
}

/** Every chat, newest first, kept in step with the engine. */
export function useChatList(): ChatList | undefined {
  const { client, state } = useDaemon();
  const [data, setData] = useState<ChatList>();
  useEffect(() => {
    if (state !== 'open') return;
    let gone = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      timer = undefined;
      client.call('chat.list', {}).then((v) => gone || setData(v), () => undefined);
    };
    load();
    const off = client.onChat((e) => {
      if (e.type !== 'work') timer ??= setTimeout(load, 150);
    });
    return () => {
      gone = true;
      off();
      clearTimeout(timer);
    };
  }, [client, state]);
  return data;
}

/** One event on top of what's shown. A message is replaced where it stands, or added at the end. */
export function applyEvent(t: ChatThread, e: ChatEvent): ChatThread {
  if (e.type === 'message') {
    const at = t.messages.findIndex((m) => m.id === e.message.id);
    return { ...t, messages: at < 0 ? [...t.messages, e.message] : t.messages.map((m, i) => (i === at ? e.message : m)) };
  }
  if (e.type === 'work') {
    const messages = t.messages.map((m): ChatMessageData =>
      m.id === e.message ? { ...m, parts: m.parts.map((p, i) => (i === e.index && p.type === 'work' ? { ...p, view: e.view } : p)) } : m,
    );
    return { ...t, messages };
  }
  return e.type === 'thread' ? { ...t, ...e.summary } : t;
}

/**
 * The chat that's open. Events that arrive while it loads are kept and put on top, so a quick reply is
 * never lost; after a dropped connection it's read again.
 */
export function useChat(id: string | null, onGone: () => void): { chat?: ChatThread; error?: Error } {
  const { client, state } = useDaemon();
  const [got, setGot] = useState<{ id: string; chat?: ChatThread; error?: Error }>();
  const goneRef = useRef(onGone);
  goneRef.current = onGone;
  const load = useCallback(() => {
    if (!id || state !== 'open') return;
    let left = false;
    let early: ChatEvent[] | null = [];
    let late: ReturnType<typeof setTimeout> | undefined;
    const read = () =>
      client.call('chat.get', { id }).then(
        (t) => {
          if (left) return;
          const waited = early ?? [];
          early = null;
          setGot({ id, chat: waited.reduce(applyEvent, t) });
        },
        (error: Error) => {
          if (left) return;
          const waited = early ?? [];
          early = null;
          setGot((g) => (g?.id === id && g.chat ? { id, chat: waited.reduce(applyEvent, g.chat) } : { id, error }));
        },
      );
    const off = client.onChat((e) => {
      if (e.thread !== id) return;
      if (e.type === 'deleted') return goneRef.current();
      if (early) return void early.push(e);
      setGot((g) => (g?.id === id && g.chat ? { id, chat: applyEvent(g.chat, e) } : g));
      // what the next message will use, and the pause, come with the whole chat
      if (e.type === 'thread') {
        clearTimeout(late);
        late = setTimeout(() => {
          early = [];
          void read();
        }, 100);
      }
    });
    void read();
    return () => {
      left = true;
      clearTimeout(late);
      off();
    };
  }, [client, id, state]);
  useEffect(load, [load]);
  return got && got.id === id ? got : {};
}
