import { useEffect } from 'react';
import { host } from '../api/host';
import type { EdgeTabProps } from '../ui';
import { useDaemon, useRpc } from './daemon';

/**
 * Keep what lives outside the panel in step with the engine: the menu-bar icon, "I'm streaming" in its
 * menu, and what the tab on Resolve's edge shows (returned).
 */
export function useMenuBarIcon(): EdgeTabProps['state'] {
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
  return state === 'open' && working && !paused ? 'working' : 'idle';
}
