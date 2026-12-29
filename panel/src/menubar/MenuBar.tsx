import { useCallback, useEffect, useMemo, useState } from 'react';
import type { CaHost } from '../api/host';
import { discoverDaemon, host } from '../api/host';
import { RpcClient } from '../api/rpc';
import type { Deliverable, Job } from '../api/types';
import { DaemonProvider, useDaemon, useRpc } from '../app/daemon';
import { basename, plainError } from '../app/format';
import { jobTitle, mapJob } from '../jobs/mapJob';
import { Banner, Button, EmptyState, IconButton, JobRow, PanelHeader, Toggle, type Connection } from '../legacy';
import './MenuBar.css';

/** The menu-bar app's popover (M7.2, design/proposals/MenuBar.md): start work, watch it, get the results. */
export function MenuBarApp({ client }: { client?: RpcClient }) {
  const c = useMemo(() => client ?? new RpcClient(discoverDaemon), [client]);
  return (
    <DaemonProvider client={c}>
      <MenuBar />
    </DaemonProvider>
  );
}

const SHOWN_READY = 3;

/**
 * The popover fits its content, like a native one: report the header and body's height whenever they
 * change. (The page itself is at least the window's height, so the document can't be measured.)
 */
function useFitHeight(h: CaHost | undefined): (el: HTMLDivElement | null) => void {
  const [el, setEl] = useState<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!el || !h?.fitHeight || typeof ResizeObserver === 'undefined') return;
    const report = () => {
      const total = Array.from(el.children).reduce((sum, c) => sum + c.getBoundingClientRect().height, 0);
      void h.fitHeight?.(Math.ceil(total)).catch(() => undefined);
    };
    const ro = new ResizeObserver(report);
    Array.from(el.children).forEach((c) => ro.observe(c));
    report();
    return () => ro.disconnect();
  }, [el, h]);
  return setEl;
}

export function MenuBar() {
  const { client, state } = useDaemon();
  const settings = useRpc('settings.get');
  const engine = useRpc('engine.status', undefined, { onEvents: true, intervalMs: 5000 });
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 10000 });
  const jobs = useRpc('jobs.list', { limit: 30 }, { onEvents: true, intervalMs: 5000 });
  const [error, setError] = useState<string>();
  const h = host();
  const fit = useFitHeight(h);

  const act = useCallback(async (what: string, fn: () => Promise<unknown>) => {
    setError(undefined);
    try {
      await fn();
      jobs.reload();
      engine.reload();
    } catch (e) {
      setError(`Couldn’t ${what}: ${plainError(e instanceof Error ? e.message : String(e))}`);
    }
  }, [jobs, engine]);

  const s = settings.data;
  const paused = engine.data?.paused ?? false;
  const working = (jobs.data ?? []).some((j) => j.state === 'running');
  const tray = state !== 'open' ? 'idle' : paused ? 'paused' : working ? 'working' : 'idle';
  useEffect(() => {
    void h?.setStatus?.(tray).catch(() => undefined);
  }, [h, tray]);
  const connection: Connection = resolve.data?.state === 'connected' ? 'connected' : 'headless';
  const header = (
    <PanelHeader
      connection={state === 'open' ? connection : null}
      actions={h?.openWindow ? <IconButton icon="layers" label="Open the full window" onClick={() => void h.openWindow?.()} /> : undefined}
    />
  );

  if (state !== 'open' && !s) {
    return (
      <div className="ca-app ca-menubar" ref={fit}>
        {header}
        <main className="ca-app__body">
          <EmptyState title={state === 'connecting' ? 'Connecting to the engine' : 'The engine isn’t running'} icon="alert">
            It starts at login. To start it now, run “content-automator daemon start” in Terminal.
          </EmptyState>
        </main>
      </div>
    );
  }

  const all = jobs.data ?? [];
  const active = all.filter((j) => j.state === 'running' || j.state === 'queued');
  const now = active.filter((j) => j.state === 'running');
  const next = active.filter((j) => j.state === 'queued');
  const ready = all.filter((j) => j.state === 'done' && (j.kind === 'build' || j.kind === 'edit' || j.kind === 'polish.apply' || j.kind === 'index')).slice(0, SHOWN_READY);

  async function indexVod() {
    const path = await h?.chooseFile?.();
    if (!path) return;
    await act('start the index', () => client.call('index.submit', { vod: path }));
  }

  return (
    <div className="ca-app ca-menubar" ref={fit}>
      {header}
      <main className="ca-app__body">
        {paused ? (
          <Banner
            tone="warn"
            icon="pause"
            compact
            action={engine.data?.reason === 'hand' ? <Button size="sm" onClick={() => void act('resume', () => client.call('settings.set', { paused_by_hand: false }))}>Resume</Button> : undefined}
          >
            {engine.data?.reason === 'hand' ? 'Paused. Jobs wait until you resume.' : 'Paused while you’re live. Jobs pick up when the stream ends.'}
          </Banner>
        ) : null}
        {connection === 'headless' && state === 'open' ? (
          <Banner tone="neutral" icon="info" compact>
            Resolve is closed: builds render straight to files.
          </Banner>
        ) : null}
        {error ? <Banner tone="danger" icon="alert" compact>{error}</Banner> : null}

        <div className="ca-actions">
          {h?.openWindow ? (
            <Button variant="primary" size="lg" icon="scissors" onClick={() => void h.openWindow?.('edit')}>
              New edit
            </Button>
          ) : null}
          {h?.chooseFile ? (
            <Button variant={h.openWindow ? 'secondary' : 'primary'} size="lg" icon="plus" onClick={() => void indexVod()}>
              Index a VOD
            </Button>
          ) : null}
          {h?.openWindow ? (
            <Button size="lg" icon="search" onClick={() => void h.openWindow?.('clips')}>
              Review clips
            </Button>
          ) : null}
        </div>

        <section className="ca-stack ca-menubar__section" aria-label="Now">
          <span className="heading">Now</span>
          {now.length ? (
            now.map((j) => (
              <JobRow key={j.id} {...mapJob(j, Date.now(), paused)} stages={undefined}
                actions={<Button size="sm" variant="ghost" onClick={() => void act('cancel', () => client.call('jobs.cancel', { id: j.id }))}>Cancel</Button>} />
            ))
          ) : (
            <p className="caption ca-muted ca-menubar__note">Nothing running.</p>
          )}
          {next.length ? <p className="caption ca-muted ca-menubar__note">{`Then: ${next.map(jobTitle).slice(0, 2).join('; ')}${next.length > 2 ? `; and ${next.length - 2} more` : ''}.`}</p> : null}
        </section>

        {ready.length ? (
          <section className="ca-stack ca-menubar__section" aria-label="Ready">
            <span className="heading">Ready</span>
            {ready.map((j) => (
              <ReadyRow key={j.id} job={j} act={act} />
            ))}
          </section>
        ) : null}

        <div className="ca-stack ca-menubar__switch">
          <Toggle
            label="I’m streaming"
            checked={!!s?.paused_by_hand}
            onChange={(on) => void act(on ? 'pause' : 'resume', async () => settings.set(await client.call('settings.set', { paused_by_hand: on })))}
          />
          <span className="caption ca-muted">Pauses jobs so the stream gets the whole Mac. Going live in OBS pauses them too.</span>
        </div>

        {h?.quit ? (
          <div className="ca-row">
            <span className="ca-spacer" />
            <Button size="sm" variant="ghost" onClick={() => void h.quit?.()}>
              Quit the menu-bar app
            </Button>
          </div>
        ) : null}
      </main>
    </div>
  );
}

function ReadyRow({ job, act }: { job: Job; act: (what: string, fn: () => Promise<unknown>) => Promise<void> }) {
  const { client } = useDaemon();
  const h = host();
  if (job.kind === 'index') {
    return (
      <JobRow {...mapJob(job)}
        actions={
          <Button size="sm" icon="film" onClick={() => void act('start the build', () => client.call('build.submit', { vod: String(job.params.vod), candidate: 1, target: 'auto' }))}>
            Build the best moment
          </Button>
        } />
    );
  }
  const result = job.result as { deliverables?: Deliverable[]; video?: string } | null;
  const video = result?.deliverables?.find((d) => d.video)?.video ?? result?.video ?? null;
  return (
    <JobRow {...mapJob(job)}
      actions={video ? (
        <div className="ca-row">
          <Button size="sm" variant="ghost" onClick={() => void act('show it', () => client.call('files.reveal', { path: video }))}>
            Show in Finder
          </Button>
          {h?.openPath ? (
            <Button size="sm" icon="play" onClick={() => void h.openPath?.(video)} aria-label={`Play ${basename(video)}`}>
              Play
            </Button>
          ) : null}
        </div>
      ) : undefined} />
  );
}
