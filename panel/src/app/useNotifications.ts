import { useEffect, useRef } from 'react';
import { host } from '../api/host';
import { useDaemon } from './daemon';

/**
 * In the Mac app: show the engine's notifications, so that a click opens the chat they're about. `looking`: the
 * chat that's on screen, which needs none. macOS is asked for permission the first time something is being made,
 * when it's clear what for. Without it, the engine keeps showing its own plain ones.
 */
export function useNotifications(onOpen: (thread: string) => void, looking: string | null): void {
  const { client, state } = useDaemon();
  const h = host();
  const seen = useRef(looking);
  seen.current = looking;

  useEffect(() => h?.onOpenChat?.(onOpen), [h, onOpen]);
  useEffect(() => {
    if (state !== 'open' || !h?.canNotify || !h.notify) return;
    let gone = false;
    let asked = false;
    const claim = (ask: boolean) =>
      void h.canNotify!(ask)
        .then((on) => (on && !gone ? client.call('notify.here', { on }) : undefined))
        .catch(() => undefined); // the engine shows them then
    claim(false);
    const offChat = client.onChat((e) => {
      if (asked || e.type !== 'message' || !e.message.parts.some((p) => p.type === 'work')) return;
      asked = true;
      claim(true);
    });
    const offNotice = client.onNotice((n) => {
      if (n.thread && n.thread === seen.current && !document.hidden) return;
      void h.notify!(n).catch(() => undefined);
    });
    return () => {
      gone = true;
      offChat();
      offNotice();
    };
  }, [client, state, h]);
}
