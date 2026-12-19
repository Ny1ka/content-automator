import type { JobRowProps, JobStatus, Stage } from '../ui';
import type { Job } from '../api/types';
import { basename, fmtClock, fmtEta, plainError } from '../app/format';

const INDEX_STAGES: [string, string][] = [
  ['proxy', 'Proxy'],
  ['audio', 'Audio'],
  ['transcript', 'Transcript'],
  ['silences', 'Silences'],
  ['loudness', 'Loudness'],
  ['shots', 'Shots'],
  ['vision', 'Vision'],
  ['layout', 'Layout'],
];
const TIER2_STAGES: [string, string][] = [
  ['env', 'Runtime'],
  ['packages', 'Packages'],
  ['model', 'Model'],
];

function stagesFor(job: Job): [string, string][] | null {
  if (job.kind === 'index') return INDEX_STAGES;
  if (job.kind === 'tier2.install') return TIER2_STAGES;
  return null;
}

export function jobTitle(job: Job): string {
  if (job.kind === 'index') return `Index · ${basename(String(job.params.vod ?? 'VOD'))}`;
  if (job.kind === 'tier2.install') return 'Download · Qwen3.5 2B';
  if (job.kind === 'build') return 'Build';
  return job.kind;
}

/** JobRow props (minus actions) for an engine job. Cancelled jobs aren't shown, so they never map. */
export function mapJob(job: Job, now = Date.now()): Omit<JobRowProps, 'actions'> {
  const defs = stagesFor(job);
  const cur = job.stage?.split(':')[1] ?? null;
  const curIdx = defs ? defs.findIndex(([k]) => k === cur) : -1;
  const status: JobStatus = job.state === 'cancelled' ? 'failed' : job.state;
  let stages: Stage[] | undefined;
  if (defs) {
    stages = defs.map(([, name], i) => {
      if (job.state === 'done') return { name, status: 'done' };
      if (i < curIdx) return { name, status: 'done' };
      if (i === curIdx) return { name, status: job.state === 'failed' ? 'failed' : job.state === 'running' ? 'active' : 'pending' };
      return { name, status: 'pending' };
    });
  }
  const stageName = curIdx >= 0 ? defs?.[curIdx]?.[1] : undefined;
  const base = { title: jobTitle(job), status, stages };
  switch (job.state) {
    case 'queued':
      return { ...base, meta: job.cancel_requested ? 'Cancelling' : 'Queued' };
    case 'running':
      return {
        ...base,
        meta: job.cancel_requested ? 'Cancelling' : undefined,
        progress: Math.round(job.progress * 100),
        stage: stageName ?? 'Starting',
        eta: fmtEta(job.eta_s),
      };
    case 'done':
      return { ...base, meta: `Finished ${fmtClock(job.updated_at, now)}` };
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
