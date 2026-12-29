import type { JobRowProps, JobStatus, Stage } from '../legacy';
import type { Job } from '../api/types';
import { basename, fmtClock, fmtEta, plainError } from '../app/format';

/** The index's ten engine stages, in four steps a person can follow. */
const INDEX_STAGES: [string, string][] = [
  ['prepare', 'Prepare'],
  ['listen', 'Listen'],
  ['watch', 'Watch'],
  ['understand', 'Understand'],
];
const INDEX_GROUP: Record<string, string> = {
  proxy: 'prepare',
  audio: 'prepare',
  transcript: 'listen',
  silences: 'listen',
  loudness: 'listen',
  sounds: 'listen',
  shots: 'watch',
  vision: 'watch',
  layout: 'watch',
  twitch: 'understand',
  context: 'understand',
};
/** What the index is doing right now, in words (the progress line under the four steps). */
const INDEX_DETAIL: Record<string, string> = {
  proxy: 'Making a small copy',
  audio: 'Reading the audio',
  transcript: 'Transcribing',
  silences: 'Finding pauses',
  loudness: 'Measuring loudness',
  sounds: 'Hearing laughs and screams',
  shots: 'Finding cuts',
  vision: 'Looking at frames',
  layout: 'Finding the facecam',
  twitch: 'Reading chat',
  context: 'Working out what happens when',
};
const BUILD_STAGES: [string, string][] = [
  ['plan', 'Plan'],
  ['timeline', 'Timeline'],
  ['render', 'Render'],
];
const DETECT_STAGES: [string, string][] = [
  ['score', 'Score'],
  ['label', 'Label'],
];
export const LEARN_STAGES: [string, string][] = [
  ['measure', 'Measure references'],
  ['combine', 'Combine'],
  ['effects', 'Effects across references'],
  ['notes', 'Write style notes'],
  ['report', 'Report'],
];
/** The New edit job (engine/edit.py), in the mockup's words. */
export const EDIT_STAGES: [string, string][] = [
  ['learn', 'Learn the style'],
  ['index', 'Read the footage'],
  ['find', 'Find the moment'],
  ['build', 'Edit'],
  ['check', 'Check it matches the style'],
];
const TIER2_STAGES: [string, string][] = [
  ['env', 'Runtime'],
  ['packages', 'Packages'],
  ['model', 'Model'],
];

function stagesFor(job: Job): [string, string][] | null {
  if (job.kind === 'index') return INDEX_STAGES;
  if (job.kind === 'tier2.install') return TIER2_STAGES;
  if (job.kind === 'build') return BUILD_STAGES;
  if (job.kind === 'detect') return DETECT_STAGES;
  if (job.kind === 'learn') return LEARN_STAGES;
  if (job.kind === 'edit') return job.params.refs ? EDIT_STAGES : EDIT_STAGES.slice(1);
  return null;
}

/** compile/resolve.py reports bins, import, captions, timeline, V4 captions… : all of that is "Timeline". */
function stageKey(job: Job): string | null {
  const s = job.stage?.split(':')[1] ?? null;
  if (job.kind === 'index' && s !== null) return INDEX_GROUP[s] ?? s;
  if (job.kind === 'edit') return editStageKey(job.stage);
  if (job.kind !== 'build' || s === null) return s;
  if (s === 'plan' || s === 'render') return s;
  return 'timeline';
}

/** "edit:build:check" -> "check"; the rest by their second part. */
export function editStageKey(stage: string | null | undefined): string | null {
  const [, s, sub] = stage?.split(':') ?? [];
  if (!s) return null;
  return s === 'build' && sub === 'check' ? 'check' : s;
}

export function jobTitle(job: Job): string {
  if (job.kind === 'index') return `Index · ${basename(String(job.params.vod ?? 'VOD'))}`;
  if (job.kind === 'tier2.install') return 'Download · Qwen3.5 2B';
  if (job.kind === 'speech.install') return 'Download · speech model';
  if (job.kind === 'polish.apply') return 'Polish · new version';
  if (job.kind === 'library.scan') return 'Scan · media library';
  if (job.kind === 'clip.install') return 'Download · picture search';
  if (job.kind === 'library.link') return `Download · ${String(job.params.url ?? 'link')}`;
  if (job.kind === 'detect') return `Detect clips · ${basename(String(job.params.vod ?? 'VOD'))}`;
  if (job.kind === 'learn') return `Learn style · ${String(job.params.name ?? job.params.slug ?? 'preset')}`;
  if (job.kind === 'edit') {
    const f = job.params.footage;
    const all = Array.isArray(f) ? f.map(String) : [String(f ?? 'video')];
    return `New edit · ${all.length === 1 ? basename(all[0]!) : `${all.length} videos`}`;
  }
  if (job.kind === 'edit.resolve') return 'Open in Resolve';
  if (job.kind === 'build') {
    const what =
      typeof job.params.title === 'string' && job.params.title
        ? `“${job.params.title}”`
        : typeof job.params.candidate === 'number'
          ? `clip ${job.params.candidate}`
          : job.params.clip
            ? 'a detected clip'
            : 'a short';
    return `Build · ${what} · ${basename(String(job.params.vod ?? 'VOD'))}`;
  }
  return job.kind;
}

/** JobRow props (minus actions) for an engine job. Cancelled jobs aren't shown, so they never map. */
export function mapJob(job: Job, now = Date.now(), paused = false): Omit<JobRowProps, 'actions'> {
  const defs = stagesFor(job);
  const cur = stageKey(job);
  const curIdx = defs ? defs.findIndex(([k]) => k === cur) : -1;
  const held = paused && job.state === 'running';
  const status: JobStatus = held ? 'paused' : job.state === 'cancelled' ? 'failed' : job.state;
  let stages: Stage[] | undefined;
  // Steps only while a job runs, or where it stopped; queued and finished jobs stay one line (JobRow).
  if (defs && (job.state === 'running' || job.state === 'failed')) {
    stages = defs.map(([, name], i) => {
      if (job.state === 'done') return { name, status: 'done' };
      if (i < curIdx) return { name, status: 'done' };
      if (i === curIdx) return { name, status: job.state === 'failed' ? 'failed' : job.state === 'running' ? 'active' : 'pending' };
      return { name, status: 'pending' };
    });
  }
  const raw = job.stage?.split(':')[1] ?? '';
  const stageName = job.kind === 'index' && INDEX_DETAIL[raw] ? INDEX_DETAIL[raw] : curIdx >= 0 ? defs?.[curIdx]?.[1] : undefined;
  const base = { title: jobTitle(job), status, stages };
  switch (job.state) {
    case 'queued':
      return { ...base, meta: job.cancel_requested ? 'Cancelling' : paused ? 'Starts when you’re done streaming' : 'Queued' };
    case 'running':
      return {
        ...base,
        meta: job.cancel_requested ? 'Cancelling' : held ? 'Paused while you’re live' : undefined,
        progress: Math.round(job.progress * 100),
        stage: stageName ?? 'Starting',
        eta: fmtEta(job.eta_s),
      };
    case 'done':
      return { ...base, meta: doneMeta(job, now) };
    default:
      return { ...base, meta: plainError(job.error) };
  }
}

/** Running first, then queued, then failed, then done; newest first within each. */
export function sortJobs(jobs: Job[]): Job[] {
  const rank: Record<string, number> = { running: 0, queued: 1, failed: 2, done: 3 };
  return jobs
    .filter((j) => j.state !== 'cancelled')
    .sort((a, b) => (rank[a.state] ?? 9) - (rank[b.state] ?? 9) || b.created_at - a.created_at);
}

function doneMeta(job: Job, now: number): string {
  const when = `Finished ${fmtClock(job.updated_at, now)}`;
  if (job.kind === 'detect') {
    const n = (job.result as { clips?: number } | null)?.clips ?? 0;
    return `${when} · ${n} moment${n === 1 ? '' : 's'} to review`;
  }
  if (job.kind !== 'build') return when;
  const r = job.result as { target?: string; deliverables?: { timeline: string | null; headless: boolean; style?: StyleSummary | null; inserts?: InsertBrief | null }[] } | null;
  const d = r?.deliverables?.[0];
  const style = styleMeta(d?.style) + insertMeta(r?.deliverables ?? []);
  if (d?.timeline) return `${when} · timeline ${d.timeline}${d.headless ? ' (built headless)' : ''}${style}`;
  return `${when} · rendered with FFmpeg${style}`;
}

/** engine/panel_api.py `insert_brief`. */
export interface InsertBrief {
  placed: number;
  slots: { query: string | null; line: string | null; start_s: number | null }[];
  credits_file: string | null;
}

/** " · 2 slots to fill · credits saved" over all deliverables of a build. */
function insertMeta(ds: { inserts?: InsertBrief | null }[]): string {
  const slots = ds.reduce((n, d) => n + (d.inserts?.slots.length ?? 0), 0);
  const credits = ds.some((d) => d.inserts?.credits_file);
  const parts: string[] = [];
  if (slots) parts.push(`${slots} slot${slots === 1 ? '' : 's'} to fill`);
  if (credits) parts.push('credits saved');
  return parts.length ? ` · ${parts.join(' · ')}` : '';
}

/** engine/panel_api.py `style_summary`. */
interface StyleSummary {
  score: number | null;
  measured: boolean;
  off: string[];
  issues: string[];
  warnings: string[];
  retries: number;
}

/** " · style 87 · zooms per minute low" : the score in words, then what to look at. */
function styleMeta(s: StyleSummary | null | undefined): string {
  if (!s || s.score == null) return '';
  const parts = [`style ${s.score}${s.measured ? '' : ' (plan)'}`];
  if (s.issues.length) parts.push(`${s.issues.length} problem${s.issues.length === 1 ? '' : 's'} to fix`);
  else if (s.off.length) parts.push(`${s.off[0]?.toLowerCase()} out of range${s.off.length > 1 ? ` (+${s.off.length - 1})` : ''}`);
  return ` · ${parts.join(' · ')}`;
}
