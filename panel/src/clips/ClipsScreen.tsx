import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import type { ClipStatus, DetectedClip, DetectResult, Job, Settings } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, plainError } from '../app/format';
import { Banner, Button, ClipCard, EmptyState, Progress, SegmentedControl, SettingRow } from '../ui';
import { SegmentsView, useIndexedVods } from './SegmentsView';
import './ClipsScreen.css';

type Filter = 'all' | 'approved' | 'rejected';

const PRESET_LABEL: Record<Settings['default_preset'], string> = { shorts_9x16: 'Shorts 9:16', shorts_1x1: 'Shorts 1:1' };

export function hms(s: number): string {
  const t = Math.max(0, Math.floor(s));
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const sec = t % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`;
}

export function mss(s: number): string {
  const t = Math.max(0, Math.round(s));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
}

export function took(s: number): string {
  if (s < 60) return `${Math.max(1, Math.round(s))} s`;
  return `${Math.floor(s / 60)} m ${Math.round(s % 60)} s`;
}

export function typeLabel(t: string): string {
  const words = t.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "From chat, loud reactions and viewer clips. Ran on this Mac." */
export function sourcesLine(r: DetectResult): string {
  const s = r.sources;
  const list = s.length > 1 ? `${s.slice(0, -1).join(', ')} and ${s[s.length - 1]}` : (s[0] ?? 'the VOD');
  const where = r.tiers.tier3 ? 'Some labels came from the cloud model.' : 'Ran on this Mac.';
  return `From ${list}. ${where}`;
}

export interface ClipsScreenProps {
  settings: Settings;
  onShowJobs: () => void;
}

export function ClipsScreen({ settings, onShowJobs }: ClipsScreenProps) {
  const result = useRpc('clips.list', {}, { onEvents: true });
  const active = useRpc('jobs.list', { states: ['queued', 'running'] }, { onEvents: true });
  const detecting = (active.data ?? []).find((j) => j.kind === 'detect');
  const [view, setView] = useState<'clips' | 'segments'>('clips');
  return (
    <>
      <SegmentedControl
        label="View"
        value={view}
        onChange={(v) => setView(v as 'clips' | 'segments')}
        options={[
          { value: 'clips', label: 'Clips' },
          { value: 'segments', label: 'Segments' },
        ]}
      />
      {view === 'segments' ? (
        <SegmentsView defaultVod={result.data ? (result.data.vod ?? result.data.vod_hash) : undefined} onShowJobs={onShowJobs} />
      ) : null}
      {view === 'clips' && detecting ? <Detecting job={detecting} /> : null}
      {view !== 'clips' ? null : result.data ? (
        <Review key={result.data.vod_hash + result.data.created} result={result.data} settings={settings} onShowJobs={onShowJobs} />
      ) : result.data === null && !detecting ? (
        <NoClips />
      ) : null}
    </>
  );
}

function Detecting({ job }: { job: Job }) {
  const stage = job.stage?.endsWith('label') ? 'Labeling moments' : 'Scoring the VOD';
  return (
    <Banner icon="search" title={`Detecting clips in ${basename(String(job.params.vod ?? 'the VOD'))}`}>
      <Progress value={Math.round(job.progress * 100)} label={job.state === 'queued' ? 'Queued' : stage} />
    </Banner>
  );
}

function NoClips() {
  const { client } = useDaemon();
  const vods = useIndexedVods();
  const [error, setError] = useState<string>();
  return (
    <>
      <EmptyState title="No clips detected" icon="search">
        {vods.length ? 'Pick an indexed VOD. Detect clips finds the moments worth a short and labels each one on this Mac.' : 'Index a VOD in Jobs first, then detect clips here.'}
      </EmptyState>
      {vods.length ? (
        <section className="ca-card ca-cardpad" aria-label="Indexed VODs">
          {vods.map((v) => (
            <SettingRow
              key={v}
              label={<span className="ca-truncate" style={{ display: 'block' }}>{basename(v)}</span>}
              control={
                <Button
                  size="sm"
                  icon="search"
                  onClick={async () => {
                    setError(undefined);
                    try {
                      await client.call('clips.detect', { vod: v });
                    } catch (e) {
                      setError(plainError(e instanceof Error ? e.message : String(e)));
                    }
                  }}
                >
                  Detect clips
                </Button>
              }
            />
          ))}
        </section>
      ) : null}
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
    </>
  );
}

function Review({ result, settings, onShowJobs }: { result: DetectResult; settings: Settings; onShowJobs: () => void }) {
  const { client } = useDaemon();
  const [status, setStatus] = useState<Record<string, ClipStatus | null>>(() => Object.fromEntries(result.clips.map((c) => [c.id, c.status])));
  const [filter, setFilter] = useState<Filter>('all');
  // the filter is applied when it changes, not on every review, so the list doesn't jump mid-review
  const [shownIds, setShownIds] = useState<string[]>(() => result.clips.map((c) => c.id));
  const [sel, setSel] = useState(0);
  const [note, setNote] = useState<{ tone: 'danger' | 'signal'; text: string; jobs?: boolean }>();
  const refs = useRef<Array<HTMLDivElement | null>>([]);

  const byId = useMemo(() => new Map(result.clips.map((c) => [c.id, c])), [result]);
  const sorted = useMemo(() => [...result.clips].sort((a, b) => b.score - a.score), [result]);
  const shown = shownIds.map((id) => byId.get(id)).filter((c): c is DetectedClip => !!c);
  const ordered = sorted.filter((c) => shown.includes(c));
  const counts = {
    approved: result.clips.filter((c) => status[c.id] === 'approved').length,
    rejected: result.clips.filter((c) => status[c.id] === 'rejected').length,
  };

  useEffect(() => {
    setShownIds(result.clips.filter((c) => filter === 'all' || status[c.id] === filter).map((c) => c.id));
    setSel(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const fail = (e: unknown) => setNote({ tone: 'danger', text: plainError(e instanceof Error ? e.message : String(e)) });

  async function review(c: DetectedClip, want: ClipStatus) {
    const next = status[c.id] === want ? null : want;
    setStatus((s) => ({ ...s, [c.id]: next }));
    try {
      await client.call('clips.review', { vod: result.vod_hash, id: c.id, status: next });
    } catch (e) {
      setStatus((s) => ({ ...s, [c.id]: status[c.id] ?? null }));
      fail(e);
    }
  }

  async function preview(c: DetectedClip) {
    try {
      await client.call('clips.preview', { vod: result.vod_hash, id: c.id });
      setNote(undefined);
    } catch (e) {
      fail(e);
    }
  }

  async function buildApproved() {
    const ids = sorted.filter((c) => status[c.id] === 'approved').map((c) => c.id);
    try {
      const vod = result.vod ?? result.vod_hash; // the path gives the build job a readable name
      for (const id of ids) await client.call('build.submit', { vod, clip: id, target: 'auto' });
      setNote({ tone: 'signal', text: `Building ${ids.length} short${ids.length === 1 ? '' : 's'}. Follow ${ids.length === 1 ? 'it' : 'them'} in Jobs.`, jobs: true });
    } catch (e) {
      fail(e);
    }
  }

  function focus(i: number) {
    const k = Math.max(0, Math.min(ordered.length - 1, i));
    setSel(k);
    refs.current[k]?.focus();
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest('input, textarea')) return;
    const c = ordered[sel];
    const key = e.key.toLowerCase();
    if (key === 'j') focus(sel + 1);
    else if (key === 'k') focus(sel - 1);
    else if (key === 'a' && c) void review(c, 'approved');
    else if (key === 'r' && c) void review(c, 'rejected');
    else if (e.key === ' ' && c && !(e.target as HTMLElement).closest('button')) void preview(c);
    else return;
    e.preventDefault();
  }

  const n = result.clips.length;
  return (
    <>
      <Banner title={`${n} moment${n === 1 ? '' : 's'} found in ${took(result.seconds)}`}>{`${result.name}. ${sourcesLine(result)}`}</Banner>
      <div className="ca-row" style={{ justifyContent: 'space-between' }}>
        <SegmentedControl
          label="Filter"
          value={filter}
          onChange={(v) => setFilter(v as Filter)}
          options={[
            { value: 'all', label: `All ${n}` },
            { value: 'approved', label: `Approved ${counts.approved}` },
            { value: 'rejected', label: `Rejected ${counts.rejected}` },
          ]}
        />
        <Button variant="primary" size="sm" icon="play" disabled={counts.approved === 0} onClick={buildApproved}>
          {`Build ${counts.approved}`}
        </Button>
      </div>
      {note ? (
        <Banner
          tone={note.tone}
          icon={note.tone === 'danger' ? 'alert' : 'check'}
          compact
          action={
            note.jobs ? (
              <Button size="sm" variant="ghost" onClick={onShowJobs}>
                Show jobs
              </Button>
            ) : undefined
          }
        >
          {note.text}
        </Banner>
      ) : null}
      {ordered.length === 0 ? (
        <p className="caption ca-muted" style={{ margin: 0 }}>
          {filter === 'approved' ? 'No approved clips yet. Press A on a clip to approve it.' : 'No rejected clips.'}
        </p>
      ) : null}
      <div className="ca-stack ca-cliplist" role="list" aria-label="Detected clips" onKeyDown={onKey}>
        {ordered.map((c, i) => (
          <div
            key={c.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            role="listitem"
            tabIndex={i === sel ? 0 : -1}
            aria-current={i === sel ? 'true' : undefined}
            aria-label={`${c.title}, ${typeLabel(c.type)}, ${hms(c.start)} to ${hms(c.end)}${status[c.id] ? `, ${status[c.id]}` : ''}`}
            className="ca-cliplist__item"
            onClick={(e) => {
              setSel(i);
              if (!(e.target as HTMLElement).closest('button')) void preview(c);
            }}
          >
            <ClipCard
              title={c.title}
              type={typeLabel(c.type)}
              preset={PRESET_LABEL[c.preset ?? settings.default_preset]}
              score={c.score.toFixed(2)}
              start={hms(c.start)}
              end={hms(c.end)}
              duration={mss(c.end - c.start)}
              thumbnail={c.thumb ?? undefined}
              signals={c.signals}
              status={status[c.id] ?? undefined}
              selected={i === sel}
              onApprove={() => void review(c, 'approved')}
              onReject={() => void review(c, 'rejected')}
            />
          </div>
        ))}
      </div>
      {ordered.length ? (
        <p className="caption ca-faint" style={{ margin: 0 }}>
          Keys: J and K move, A approves, R rejects, Space previews in Resolve.
        </p>
      ) : null}
    </>
  );
}
