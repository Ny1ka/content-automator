import { useEffect, useState } from 'react';
import { host } from '../api/host';
import type { EdgeTabProps } from '../ui';
import { useDaemon, useRpc } from './daemon';

/**
 * Keep what lives outside the panel in step with the engine: the menu-bar icon, "I'm streaming" in its
 * menu, and what the tab on Resolve's edge shows (returned), with the chat of an edit that got ready there.
 */
export function useMenuBarIcon(minimized: boolean): { tab: EdgeTabProps['state']; ready: string | null } {
  const { client, state } = useDaemon();
  const h = host();
  const outside = !!h?.setStatus;
  const engine = useRpc('engine.status', undefined, { onEvents: true, intervalMs: 5000, skip: !outside });
  const jobs = useRpc('jobs.list', { limit: 30 }, { onEvents: true, intervalMs: 5000, skip: !outside });
  const working = (jobs.data ?? []).some((j) => j.state === 'running');
  const paused = engine.data?.paused ?? false;
  const icon = state !== 'open' ? 'idle' : paused ? 'paused' : working ? 'working' : 'idle';
  const byHand = engine.data?.reason === 'hand';
  useEffect(() => {
    void h?.setStatus?.(icon).catch(() => undefined);
  }, [h, icon]);
  useEffect(() => {
    if (state === 'open' && engine.data) void h?.setStreaming?.(byHand).catch(() => undefined);
  }, [h, state, engine.data, byHand]);
  useEffect(
    () =>
      h?.onStreaming?.((on) => {
        client
          .call('settings.set', { paused_by_hand: on })
          .then(engine.reload)
          .catch(() => h.setStreaming?.(!on)); // the menu ticked itself: put it back
      }),
    [h, client, engine.reload],
  );
  const [ready, setReady] = useState<string | null>(null);
  useEffect(() => {
    if (!minimized) return;
    setReady(null); // what was ready before has been seen
    return client.onChat((e) => {
      if (e.type === 'message' && e.message.role === 'editor' && e.message.parts.some((p) => p.type === 'result')) setReady(e.thread);
    });
  }, [client, minimized]);
  return { tab: state === 'open' && working && !paused ? 'working' : ready ? 'done' : 'idle', ready };
}
