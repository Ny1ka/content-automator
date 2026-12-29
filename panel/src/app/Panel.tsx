import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { host, type ShellState } from '../api/host';
import { EdgeTab, type EdgeTabProps } from '../ui';
import { applyTheme, type ThemeMode } from './theme';
import '../ui/Panel.css';
import './Panel.css';

interface PanelCtx {
  attached: boolean;
  /** Only the tab on Resolve's edge is showing. */
  minimized: boolean;
  /** Draw the bar with room for the Mac's window buttons. */
  windowed: boolean;
  onMinimize?: () => void;
}

const Ctx = createContext<PanelCtx>({ attached: true, minimized: false, windowed: false });
export const usePanel = () => useContext(Ctx);

/** Resolve's own plugin window counts as attached; a browser tab (dev, tests) as free on `#/window`. */
function firstShell(): ShellState {
  const h = host();
  const free = h ? h.kind === 'menubar' : window.location.hash.startsWith('#/window');
  return { mode: free ? 'free' : 'attached', minimized: false, width: window.innerWidth };
}

const STEP = 16;

/**
 * The window's own surface (design/system-v2, "Attached or free"). The shell moves and sizes the window;
 * this draws what's in it: the tint, the grip over Resolve, and the tab when it's minimized. The content
 * stays mounted throughout, so the chat, the scroll and a half-typed message survive every move.
 */
export function Panel({ tab = 'idle', appearance = 'system', onMinimized, children }: { tab?: EdgeTabProps['state']; appearance?: ThemeMode; onMinimized?: (on: boolean) => void; children: ReactNode }) {
  const h = host();
  const [shell, setShell] = useState(firstShell);
  // While it slides to the edge the window narrows; the content keeps its width and is cut off instead.
  const [held, setHeld] = useState<number>();
  useEffect(() => h?.onShell?.(setShell), [h]);
  const attached = shell.mode === 'attached';
  useEffect(() => onMinimized?.(shell.minimized), [onMinimized, shell.minimized]);

  useEffect(() => applyTheme(attached ? 'dark' : appearance), [attached, appearance]);
  useEffect(() => {
    if (h?.onShell || h?.kind === 'resolve') document.documentElement.dataset.window = 'vibrant';
  }, [h]);
  useEffect(() => {
    if (shell.minimized) {
      setHeld((w) => w ?? shell.width);
      return;
    }
    if (held === undefined) return;
    if (!attached) return setHeld(undefined); // its own window, with a width of its own
    const back = () => window.innerWidth >= held - 1 && setHeld(undefined);
    back();
    window.addEventListener('resize', back);
    return () => window.removeEventListener('resize', back);
  }, [shell.minimized, shell.width, held, attached]);

  const minimize = useCallback(() => {
    setHeld(window.innerWidth);
    void h?.minimize?.(true);
  }, [h]);
  const canMinimize = attached && !!h?.minimize;
  const ctx = useMemo(
    () => ({ attached, minimized: shell.minimized, windowed: h?.kind === 'resolve' || (!attached && !!h?.onShell), onMinimize: canMinimize ? minimize : undefined }),
    [attached, shell.minimized, h, canMinimize, minimize],
  );

  const grab = useRef<{ x: number; width: number }>();
  return (
    <Ctx.Provider value={ctx}>
      <div className={`ca-window ${attached ? 'is-attached' : 'is-free'}`} hidden={shell.minimized} style={held ? { width: `${held}px` } : undefined}>
        <span className="ca-panel__glass" aria-hidden />
        {attached && h?.setWidth ? (
          <button
            type="button"
            className="ca-panel__grip"
            aria-label="Resize the panel"
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              grab.current = { x: e.screenX, width: window.innerWidth };
            }}
            onPointerMove={(e) => {
              if (grab.current) void h.setWidth?.(grab.current.width + grab.current.x - e.screenX);
            }}
            onPointerUp={() => (grab.current = undefined)}
            onPointerCancel={() => (grab.current = undefined)}
            onKeyDown={(e) => {
              const by = { ArrowLeft: STEP, ArrowRight: -STEP }[e.key];
              if (by) void h.setWidth?.(window.innerWidth + by);
            }}
          />
        ) : null}
        {children}
      </div>
      {shell.minimized ? <EdgeTab open state={tab} onClick={() => void h?.minimize?.(false)} /> : null}
    </Ctx.Provider>
  );
}
