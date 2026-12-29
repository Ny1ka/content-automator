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
    let claimed = false;
    // Asked again each time: it can be allowed or taken away in System Settings any time.
    const claim = async (ask: boolean, missed = false): Promise<boolean> => {
      const on = await h.canNotify!(ask).catch(() => false);
      if (gone || on === claimed) return on;
      claimed = on;
      await client.call('notify.here', missed && !on ? { on, missed } : { on }).catch(() => undefined);
      return on;
    };
    void claim(false);
    const offChat = client.onChat((e) => {
      if (e.type === 'message' && e.message.parts.some((p) => p.type === 'work' && !p.view.over)) void claim(true);
    });
    const offNotice = client.onNotice((n) => {
      if (n.thread && n.thread === seen.current && !document.hidden) return;
      void claim(false, true).then((on) => (on ? h.notify!(n) : undefined)).catch(() => undefined);
    });
    return () => {
      gone = true;
      offChat();
      offNotice();
    };
  }, [client, state, h]);
}
