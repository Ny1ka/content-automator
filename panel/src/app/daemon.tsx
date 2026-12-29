import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { RpcClient, type ConnState } from '../api/rpc';
import type { Method, Methods } from '../api/types';

interface DaemonCtx {
  client: RpcClient;
  state: ConnState;
}

const Ctx = createContext<DaemonCtx | null>(null);

export function DaemonProvider({ client, children }: { client: RpcClient; children: ReactNode }) {
  const [state, setState] = useState<ConnState>(client.state);
  useEffect(() => {
    const off = client.onState(setState);
    client.start();
    return () => {
      off();
      client.stop();
    };
  }, [client]);
  return <Ctx.Provider value={{ client, state }}>{children}</Ctx.Provider>;
}

export function useDaemon(): DaemonCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error('useDaemon outside DaemonProvider');
  return v;
}

export interface RpcResult<T> {
  data: T | undefined;
  error: Error | undefined;
  loading: boolean;
  reload: () => void;
  /** Replace the data locally (after a mutation returned the new value). */
  set: (v: T) => void;
}

/** Call `method` whenever the connection opens, on job events (throttled), when settings or styles
 * change, and/or on an interval. */
export function useRpc<M extends Method>(
  method: M,
  params?: Methods[M][0],
  opts: { onEvents?: boolean; onSettings?: boolean; intervalMs?: number; skip?: boolean } = {},
): RpcResult<Methods[M][1]> {
  const { client, state } = useDaemon();
  const [data, setData] = useState<Methods[M][1]>();
  const [error, setError] = useState<Error>();
  const [loading, setLoading] = useState(false);
  const key = JSON.stringify(params ?? {});
  const seq = useRef(0);

  const reload = useCallback(() => {
    if (state !== 'open' || opts.skip) return;
    const mine = ++seq.current;
    setLoading(true);
    client
      .call(method, JSON.parse(key) as Methods[M][0])
      .then((v) => {
        if (mine !== seq.current) return;
        setData(v);
        setError(undefined);
      })
      .catch((e: unknown) => {
        if (mine === seq.current) setError(e instanceof Error ? e : new Error(String(e)));
      })
      .finally(() => {
        if (mine === seq.current) setLoading(false);
      });
  }, [client, state, method, key, opts.skip]);

  useEffect(reload, [reload]);

  useEffect(() => {
    if (!opts.onEvents || state !== 'open') return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const off = client.onEvent(() => {
      if (timer) return;
      timer = setTimeout(() => {
        timer = null;
        reload();
      }, 250);
    });
    return () => {
      off();
      if (timer) clearTimeout(timer);
    };
  }, [client, state, opts.onEvents, reload]);

  useEffect(() => (opts.onSettings ? client.onSettings(reload) : undefined), [client, opts.onSettings, reload]);

  useEffect(() => {
    if (!opts.intervalMs || state !== 'open') return;
    const t = setInterval(reload, opts.intervalMs);
    return () => clearInterval(t);
  }, [state, opts.intervalMs, reload]);

  const set = useCallback((v: Methods[M][1]) => {
    seq.current++; // what's still on its way is older than this
    setLoading(false);
    setData(v);
  }, []);
  return { data, error, loading, reload, set };
}
