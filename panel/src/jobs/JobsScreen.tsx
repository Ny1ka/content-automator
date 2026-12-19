import { useState } from 'react';
import { host } from '../api/host';
import type { Job, Settings, SettingsPatch } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, fmtBytes, fmtClock, plainError } from '../app/format';
import { Banner, Button, EmptyState, JobRow, SettingRow, TextField, Toggle } from '../ui';
import { mapJob, sortJobs } from './mapJob';

export interface JobsScreenProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => void;
}

export function JobsScreen({ settings, onSettings }: JobsScreenProps) {
  const { client } = useDaemon();
  const jobs = useRpc('jobs.list', { limit: 50 }, { onEvents: true, intervalMs: 5000 });
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState<string>();

  async function act(fn: () => Promise<unknown>) {
    setError(undefined);
    try {
      await fn();
      jobs.reload();
    } catch (e) {
      setError(plainError(e instanceof Error ? e.message : String(e)));
    }
  }
  const index = (vod: string) =>
    act(async () => {
      await client.call('index.submit', { vod });
      setPicking(false);
    });

  const list = sortJobs(jobs.data ?? []);
  return (
    <>
      <div className="ca-app__bar">
        <Toggle label="Pause while I’m live" checked={settings.pause_while_live} onChange={(v) => onSettings({ pause_while_live: v })} />
        <Button size="sm" icon="plus" onClick={() => setPicking((p) => !p)} aria-expanded={picking}>
          New job
        </Button>
      </div>
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
      {picking ? <NewJob folder={settings.folders.vods} onIndex={index} onCancel={() => setPicking(false)} /> : null}
      {jobs.data && list.length === 0 && !picking ? (
        <EmptyState title="No jobs yet" icon="list" action={<Button icon="plus" onClick={() => setPicking(true)}>Index a VOD</Button>}>
          Index a VOD and its progress shows up here. Clips and builds follow once it’s indexed.
        </EmptyState>
      ) : null}
      <div className="ca-list" aria-live="polite">
        {list.map((j) => (
          <JobRow key={j.id} {...mapJob(j)} actions={<JobActions job={j} act={act} onIndex={index} />} />
        ))}
      </div>
    </>
  );
}

function JobActions({ job, act, onIndex }: { job: Job; act: (fn: () => Promise<unknown>) => void; onIndex: (vod: string) => void }) {
  const { client } = useDaemon();
  if ((job.state === 'running' || job.state === 'queued') && !job.cancel_requested) {
    return (
      <Button size="sm" variant="ghost" icon="x" onClick={() => act(() => client.call('jobs.cancel', { id: job.id }))}>
        Cancel
      </Button>
    );
  }
  if (job.state === 'failed' && job.kind === 'index' && typeof job.params.vod === 'string') {
    const vod = job.params.vod;
    return (
      <Button size="sm" icon="refresh" onClick={() => onIndex(vod)}>
        Try again
      </Button>
    );
  }
  if (job.state === 'failed' && job.kind === 'tier2.install') {
    return (
      <Button size="sm" icon="refresh" onClick={() => act(() => client.call('ai.installTier2'))}>
        Try again
      </Button>
    );
  }
  return null;
}

function NewJob({ folder, onIndex, onCancel }: { folder: string; onIndex: (vod: string) => void; onCancel: () => void }) {
  const vods = useRpc('vods.list', { limit: 6 });
  const chooseFile = host()?.chooseFile;
  const [path, setPath] = useState('');
  return (
    <section className="ca-card ca-cardpad" aria-label="Index a VOD">
      <div className="ca-row">
        <h2 className="heading" style={{ margin: 0, flex: '1 1 auto' }}>
          Index a VOD
        </h2>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Close
        </Button>
      </div>
      {vods.data && vods.data.length > 0 ? (
        vods.data.map((v) => (
          <SettingRow
            key={v.path}
            label={<span className="ca-truncate" style={{ display: 'block' }}>{v.name}</span>}
            hint={`${fmtBytes(v.bytes)} · ${fmtClock(v.mtime)}`}
            control={
              <Button size="sm" onClick={() => onIndex(v.path)}>
                Index
              </Button>
            }
          />
        ))
      ) : (
        <p className="caption ca-muted" style={{ margin: 0 }}>
          No recordings in {basename(folder)}. Change the VODs folder in Settings, or pick a file.
        </p>
      )}
      {chooseFile ? (
        <Button
          icon="film"
          onClick={async () => {
            const p = await chooseFile(folder);
            if (p) onIndex(p);
          }}
        >
          Choose file
        </Button>
      ) : (
        <div className="ca-row ca-folder">
          <TextField
            mono
            aria-label="VOD path"
            placeholder="/Users/you/Movies/stream.mp4"
            value={path}
            onChange={(e) => setPath(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && path.trim() && onIndex(path.trim())}
          />
          <Button size="sm" disabled={!path.trim()} onClick={() => onIndex(path.trim())}>
            Index
          </Button>
        </div>
      )}
    </section>
  );
}
