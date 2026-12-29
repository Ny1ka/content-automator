import { useState } from 'react';
import { host } from '../api/host';
import type { Deliverable, Job, Settings, SettingsPatch } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, fmtBytes, fmtClock, plainError } from '../app/format';
import { fmtMMSS } from '../legacy';
import { Banner, Button, EmptyState, Field, JobRow, SettingRow, TextField, Toggle } from '../legacy';
import { usePresetNames } from '../presets/names';
import { mapJob, sortJobs, type InsertBrief } from './mapJob';

export interface JobsScreenProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => void;
  onOpenClips?: () => void;
}

export function JobsScreen({ settings, onSettings, onOpenClips }: JobsScreenProps) {
  const { client } = useDaemon();
  const jobs = useRpc('jobs.list', { limit: 50 }, { onEvents: true, intervalMs: 5000 });
  const engine = useRpc('engine.status', undefined, { onEvents: true, intervalMs: 5000 });
  const paused = !!engine.data?.paused;
  const [picking, setPicking] = useState(false);
  const [buildFor, setBuildFor] = useState<string | null>(null);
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
  const index = (vod: string, extra: TwitchExtra = {}) =>
    act(async () => {
      await client.call('index.submit', { vod, ...extra });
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
      {paused ? (
        <Banner tone="warn" icon="pause" title="Paused while you’re live">
          {`OBS is ${engine.data?.obs.streaming ? 'streaming' : 'recording'}. Jobs pick up where they left off when you stop.`}
        </Banner>
      ) : null}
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
          <JobRow
            key={j.id}
            {...mapJob(j, Date.now(), paused)}
            actions={
              <JobActions
                job={j}
                act={act}
                onIndex={index}
                building={buildFor === j.id}
                onBuild={() => setBuildFor((b) => (b === j.id ? null : j.id))}
                onOpenClips={onOpenClips}
              />
            }
          >
            {buildFor === j.id && typeof j.params.vod === 'string' ? (
              <BuildPicker
                vod={j.params.vod}
                preset={settings.default_preset}
                onBuild={(rank) =>
                  act(async () => {
                    await client.call('build.submit', { vod: String(j.params.vod), candidate: rank, target: 'auto' });
                    setBuildFor(null);
                  })
                }
              />
            ) : null}
          </JobRow>
        ))}
      </div>
    </>
  );
}

interface JobActionsProps {
  job: Job;
  act: (fn: () => Promise<unknown>) => void;
  onIndex: (vod: string) => void;
  building: boolean;
  onBuild: () => void;
  onOpenClips?: () => void;
}

function JobActions({ job, act, onIndex, building, onBuild, onOpenClips }: JobActionsProps) {
  const { client } = useDaemon();
  if (job.state === 'done' && job.kind === 'index') {
    const vod = String(job.params.vod ?? '');
    return (
      <div className="ca-row">
        {building ? null : (
          <Button
            size="sm"
            icon="search"
            onClick={() =>
              act(async () => {
                await client.call('clips.detect', { vod });
                onOpenClips?.();
              })
            }
          >
            Detect clips
          </Button>
        )}
        <Button size="sm" icon={building ? 'x' : 'film'} variant={building ? 'ghost' : 'secondary'} aria-expanded={building} onClick={onBuild}>
          {building ? 'Close' : 'Build shorts'}
        </Button>
      </div>
    );
  }
  if (job.state === 'done' && job.kind === 'detect') {
    return onOpenClips ? (
      <Button size="sm" icon="check" onClick={onOpenClips}>
        Review clips
      </Button>
    ) : null;
  }
  if (job.state === 'failed' && job.kind === 'detect') {
    const vod = String(job.params.vod ?? '');
    return (
      <Button size="sm" icon="refresh" onClick={() => act(() => client.call('clips.detect', { vod }))}>
        Try again
      </Button>
    );
  }
  if (job.state === 'done' && job.kind === 'build') {
    const ds = (job.result as { deliverables?: (Deliverable & { inserts?: InsertBrief | null })[] } | null)?.deliverables ?? [];
    const d = ds.find((x) => x.video);
    const credits = ds.find((x) => x.inserts?.credits_file)?.inserts?.credits_file;
    if (!d?.video) return null;
    return (
      <>
        {credits ? (
          <Button size="sm" variant="ghost" icon="list" onClick={() => act(() => client.call('files.reveal', { path: credits }))}>
            Show credits
          </Button>
        ) : null}
        <Button size="sm" icon="search" onClick={() => act(() => client.call('files.reveal', { path: d.video! }))}>
          Show in Finder
        </Button>
      </>
    );
  }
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

type TwitchExtra = { twitch_vod?: string; chat_path?: string };

function NewJob({ folder, onIndex: submit, onCancel }: { folder: string; onIndex: (vod: string, extra?: TwitchExtra) => void; onCancel: () => void }) {
  const vods = useRpc('vods.list', { limit: 6 });
  const chooseFile = host()?.chooseFile;
  const [path, setPath] = useState('');
  const [more, setMore] = useState(false);
  const [twitchVod, setTwitchVod] = useState('');
  const [chat, setChat] = useState('');
  const onIndex = (vod: string) => {
    const extra: TwitchExtra = {};
    if (twitchVod.trim()) extra.twitch_vod = twitchVod.trim();
    if (chat.trim()) extra.chat_path = chat.trim();
    submit(vod, extra);
  };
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
      <div className="ca-row">
        <Button size="sm" variant="ghost" icon={more ? 'chevron-down' : 'chevron-right'} aria-expanded={more} onClick={() => setMore((m) => !m)}>
          Add Twitch link or chat
        </Button>
      </div>
      {more ? (
        <div className="ca-stack">
          <Field id="nj-twitch" label="Twitch VOD link" hint="Reads markers and viewer clips. Needs Twitch connected in Settings.">
            <TextField id="nj-twitch" mono placeholder="https://www.twitch.tv/videos/…" value={twitchVod} onChange={(e) => setTwitchVod(e.target.value)} />
          </Field>
          <Field id="nj-chat" label="Chat replay file" hint="A TwitchDownloader chat export (.json). Chat spikes and laughs help find clips.">
            <div className="ca-row ca-folder">
              <TextField id="nj-chat" mono placeholder="/Users/you/Movies/chat.json" value={chat} onChange={(e) => setChat(e.target.value)} />
              {chooseFile ? (
                <Button
                  size="sm"
                  onClick={async () => {
                    const p = await chooseFile(folder);
                    if (p) setChat(p);
                  }}
                >
                  Choose
                </Button>
              ) : null}
            </div>
          </Field>
        </div>
      ) : null}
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

function BuildPicker({ vod, preset, onBuild }: { vod: string; preset: Settings['default_preset']; onBuild: (rank: number) => void }) {
  const found = useRpc('find.candidates', { vod, k: 5 });
  const presetName = usePresetNames();
  const resolve = useRpc('resolve.status');
  const where =
    resolve.data?.state === 'connected'
      ? `Builds a timeline in ${resolve.data.project ?? 'the open project'} and renders it in Resolve.`
      : 'Resolve isn’t open, so it renders with FFmpeg.';
  return (
    <div className="ca-stack ca-build-picker">
      <p className="caption ca-muted">{`Best moments first. Uses your “${presetName(preset)}” preset. ${where}`}</p>
      {found.error ? (
        <Banner tone="danger" icon="alert" compact>
          {`Couldn’t find moments: ${plainError(found.error.message)}`}
        </Banner>
      ) : null}
      {found.data?.candidates.map((c) => (
        <SettingRow
          key={c.rank}
          label={<span className="timecode">{`${c.rank}. ${fmtMMSS(c.start)}–${fmtMMSS(c.end)}`}</span>}
          hint={<span className="ca-clamp">{`“${c.snippet.slice(0, 90)}${c.snippet.length > 90 ? '…' : ''}”`}</span>}
          control={
            <Button size="sm" onClick={() => onBuild(c.rank)}>
              Build
            </Button>
          }
        />
      ))}
      {found.loading && !found.data ? <p className="caption ca-muted">Finding the best moments…</p> : null}
    </div>
  );
}
