import { useState } from 'react';
import type { BuildPreset, Segment, SegmentSource } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, plainError } from '../app/format';
import { Badge, Banner, Button, EmptyState, Field, SegmentedControl, SettingRow, TextArea, TextField } from '../legacy';
import { hms, mss, typeLabel } from './ClipsScreen';

const SOURCES: { value: SegmentSource; label: string }[] = [
  { value: 'detected', label: 'Detected' },
  { value: 'markers', label: 'Markers' },
  { value: 'timestamps', label: 'Timestamps' },
  { value: 'find', label: 'Find' },
];

const PRESETS: { value: BuildPreset; label: string }[] = [
  { value: 'longform_16x9', label: 'Long-form' },
  { value: 'shorts_9x16', label: '9:16' },
  { value: 'shorts_1x1', label: '1:1' },
];

const EMPTY: Record<SegmentSource, string> = {
  detected: 'No activity changes found in this VOD. Index it again to detect segments, or paste timestamps.',
  markers: 'No stream markers for this VOD. Add its Twitch link when indexing, or paste timestamps.',
  timestamps: 'No segments in those lines.',
  find: 'Nothing said or shown matches that. Try other words, like a game or a name.',
};

/** Indexed VODs from finished index jobs, most recent first. */
export function useIndexedVods(): string[] {
  const done = useRpc('jobs.list', { states: ['done'], limit: 50 });
  const seen = new Set<string>();
  return (done.data ?? [])
    .filter((j) => j.kind === 'index' && typeof j.params.vod === 'string')
    .map((j) => String(j.params.vod))
    .filter((v) => (seen.has(v) ? false : (seen.add(v), true)))
    .slice(0, 6);
}

export interface SegmentsViewProps {
  /** the VOD of the latest Detect Clips run, if any */
  defaultVod?: string;
  onShowJobs: () => void;
}

export function SegmentsView({ defaultVod, onShowJobs }: SegmentsViewProps) {
  const vods = useIndexedVods();
  const [picked, setPicked] = useState<string>();
  const [choosing, setChoosing] = useState(false);
  const vod = picked ?? defaultVod ?? vods[0];
  const [source, setSource] = useState<SegmentSource>('detected');
  const [draft, setDraft] = useState<Record<SegmentSource, string>>({ detected: '', markers: '', timestamps: '', find: '' });
  const [asked, setAsked] = useState<Record<SegmentSource, string>>({ detected: '', markers: '', timestamps: '', find: '' });
  const typed = source === 'timestamps' || source === 'find';
  const list = useRpc('segments.list', vod ? { vod, source, ...(typed ? { text: asked[source] } : {}) } : undefined, {
    skip: !vod || (typed && !asked[source].trim()),
  });

  if (!vod || choosing) {
    return (
      <>
        <EmptyState title={vod ? 'Pick a VOD' : 'No indexed VODs'} icon="film">
          {vods.length ? 'Segments come from an indexed VOD.' : 'Index a VOD in Jobs first, then find its segments here.'}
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
                    onClick={() => {
                      setPicked(v);
                      setChoosing(false);
                    }}
                  >
                    Use this VOD
                  </Button>
                }
              />
            ))}
          </section>
        ) : null}
      </>
    );
  }

  const segs = typed && !asked[source].trim() ? undefined : list.data?.segments;
  const err = list.error ? plainError(list.error.message) : undefined;
  return (
    <>
      <div className="ca-row" style={{ justifyContent: 'space-between', flexWrap: 'nowrap' }}>
        <span className="body ca-truncate">{basename(list.data?.vod ?? vod)}</span>
        {vods.length > 1 ? (
          <Button size="sm" variant="ghost" onClick={() => setChoosing(true)}>
            Change VOD
          </Button>
        ) : null}
      </div>
      <SegmentedControl label="Find segments by" value={source} onChange={(v) => setSource(v as SegmentSource)} options={SOURCES} />
      {source === 'detected' ? <p className="caption ca-muted" style={{ margin: 0 }}>Where the stream changes activity, found when it was indexed.</p> : null}
      {source === 'markers' ? <p className="caption ca-muted" style={{ margin: 0 }}>Stream markers you placed live. Each runs to the next one.</p> : null}
      {typed ? (
        <form
          className="ca-stack"
          onSubmit={(e) => {
            e.preventDefault();
            setAsked((a) => ({ ...a, [source]: draft[source] }));
          }}
        >
          {source === 'timestamps' ? (
            <>
              <Field id="seg-ts" label="Chapter lines" hint="One per line, like “1:02:15 Ranked games”. Each runs to the next.">
                <TextArea id="seg-ts" rows={4} value={draft.timestamps} onChange={(e) => setDraft((d) => ({ ...d, timestamps: e.target.value }))} placeholder={'0:00 Intro\n12:30 Ranked games'} />
              </Field>
              <div className="ca-row">
                <Button type="submit" size="sm" icon="list" disabled={!draft.timestamps.trim()}>
                  Use timestamps
                </Button>
              </div>
            </>
          ) : (
            <Field id="seg-q" label="Describe the part">
              <div className="ca-row" style={{ flexWrap: 'nowrap' }}>
                <TextField id="seg-q" value={draft.find} onChange={(e) => setDraft((d) => ({ ...d, find: e.target.value }))} placeholder="the Door Dash wrapped part" style={{ flex: '1 1 auto', minWidth: 0 }} />
                <Button type="submit" size="sm" icon="search" disabled={!draft.find.trim()}>
                  Find
                </Button>
              </div>
            </Field>
          )}
        </form>
      ) : null}
      {err ? (
        <Banner tone="danger" icon="alert" compact>
          {err}
        </Banner>
      ) : null}
      {segs && !err ? <SegmentList key={`${vod}|${source}|${asked[source]}`} vod={list.data?.vod ?? vod} segs={segs} empty={EMPTY[source]} onShowJobs={onShowJobs} /> : null}
    </>
  );
}

function SegmentList({ vod, segs, empty, onShowJobs }: { vod: string; segs: Segment[]; empty: string; onShowJobs: () => void }) {
  const { client } = useDaemon();
  const [preset, setPreset] = useState<Record<string, BuildPreset>>({});
  const [building, setBuilding] = useState<Set<string>>(new Set());
  const [note, setNote] = useState<{ tone: 'danger' | 'signal'; text: string }>();

  async function build(s: Segment) {
    try {
      await client.call('build.submit', {
        vod,
        window: [s.start, s.end],
        presets: [preset[s.id] ?? 'longform_16x9'],
        target: 'auto',
        title: s.title,
        ...(s.activity ? { kind: s.activity } : {}),
      });
      setBuilding((b) => new Set(b).add(s.id));
      setNote({ tone: 'signal', text: `Building “${s.title}”. Follow it in Jobs.` });
    } catch (e) {
      setNote({ tone: 'danger', text: plainError(e instanceof Error ? e.message : String(e)) });
    }
  }

  if (!segs.length) {
    return (
      <p className="caption ca-muted" style={{ margin: 0 }}>
        {empty}
      </p>
    );
  }
  return (
    <>
      {note ? (
        <Banner
          tone={note.tone}
          icon={note.tone === 'danger' ? 'alert' : 'check'}
          compact
          action={
            note.tone === 'signal' ? (
              <Button size="sm" variant="ghost" onClick={onShowJobs}>
                Show jobs
              </Button>
            ) : undefined
          }
        >
          {note.text}
        </Banner>
      ) : null}
      <div className="ca-stack ca-seglist" role="list" aria-label="Segments">
        {segs.map((s) => (
          <div key={s.id} role="listitem" className="ca-card ca-segrow" aria-label={`${s.title}, ${hms(s.start)} to ${hms(s.end)}`}>
            <div className="ca-segrow__head">
              <span className="body ca-truncate ca-segrow__title">{s.title}</span>
              {s.activity ? <Badge tone="neutral">{typeLabel(s.activity)}</Badge> : null}
            </div>
            <span className="timecode ca-muted">{`${hms(s.start)} – ${hms(s.end)} · ${mss(s.end - s.start)}`}</span>
            {s.hit !== undefined ? (
              <span className="caption ca-muted">{`Best match at ${hms(s.hit)}${s.snippet ? `: “${s.snippet}…”` : ''}`}</span>
            ) : null}
            <div className="ca-row" style={{ justifyContent: 'space-between' }}>
              <SegmentedControl label={`Preset for ${s.title}`} value={preset[s.id] ?? 'longform_16x9'} onChange={(v) => setPreset((p) => ({ ...p, [s.id]: v as BuildPreset }))} options={PRESETS} />
              {building.has(s.id) ? (
                <Badge tone="signal" icon="check">
                  Building
                </Badge>
              ) : (
                <Button size="sm" icon="play" onClick={() => void build(s)}>
                  Build
                </Button>
              )}
            </div>
          </div>
        ))}
      </div>
      <p className="caption ca-faint" style={{ margin: 0 }}>
        Long-form cuts breaks and setup, and adds rare zooms and music from your library’s music folder.
      </p>
    </>
  );
}
