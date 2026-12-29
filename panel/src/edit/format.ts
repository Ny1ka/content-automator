import type { EditFootage, EditResult, Job } from '../api/types';
import { basename } from '../app/format';
import { EDIT_STAGES, editStageKey } from '../jobs/mapJob';
import type { Stage } from '../legacy';

/** 1:12:40 past an hour, else 0:48. */
export function fmtHMS(seconds: number): string {
  const t = Math.max(0, Math.round(seconds));
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const s = String(t % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

export function footageMeta(f: EditFootage): string {
  const parts: string[] = [];
  if (f.duration_s != null) parts.push(fmtHMS(f.duration_s));
  if (f.height) parts.push(`${f.height}p`);
  return parts.join(' · ') || 'video';
}

export const isLink = (s: string) => /^https?:\/\//i.test(s.trim());

/** A reference as one short line: the file's name, or the link without its scheme. */
export function refLabel(ref: string): string {
  if (!isLink(ref)) return basename(ref);
  const bare = ref.trim().replace(/^https?:\/\/(www\.)?/i, '');
  return bare.length > 32 ? `${bare.slice(0, 31)}…` : bare;
}

/** "Where I lose to the bot" -> "Find where I lose to the bot"; no part named -> "Find the moment". */
export function findStageName(whichLabel: string | undefined): string {
  if (!whichLabel) return 'Find the moment';
  const w = whichLabel.replace(/^Where\b/, 'where').replace(/^The\b/, 'the').replace(/^About\b/, 'the part about');
  return `Find ${w}`;
}

/** The job's steps as the mockup draws them; the step running now is `active`. */
export function editStages(job: Job, whichLabel?: string): Stage[] {
  const defs = job.params.refs ? EDIT_STAGES : EDIT_STAGES.slice(1);
  const cur = editStageKey(job.stage);
  const at = cur ? defs.findIndex(([k]) => k === cur) : -1;
  const doneAll = job.state === 'done';
  const failed = job.state === 'failed' || job.state === 'cancelled';
  return defs.map(([k, name], i) => {
    const label = k === 'find' ? findStageName(whichLabel) : name;
    if (doneAll || i < at) return { name: label, status: 'done' };
    if (i === at || (at < 0 && i === 0 && job.state === 'running')) return { name: label, status: failed ? 'failed' : 'active' };
    return { name: label, status: 'pending' };
  });
}

/** The editor's message under the result: what it did with your words, then the other moments. */
export function editorSay(r: EditResult): string {
  const out: string[] = [];
  const d = r.deliverables;
  const applied = d.flatMap((x) => x.applied ?? []);
  const skipped = d.flatMap((x) => x.skipped ?? []);
  if (applied.length) out.push(`Made ${applied.length === 1 ? 'this change' : 'these changes'}: ${[...new Set(applied)].join(', ')}.`);
  for (const s of skipped.filter((x, i) => skipped.findIndex((y) => y.ask === x.ask) === i)) {
    out.push(`Didn’t do “${s.ask}”: ${s.why || 'polish couldn’t make that change'}`.replace(/([^.!?])$/, '$1.'));
  }
  const many = (r.searched ?? 1) > 1;
  if (r.unreadable?.length) {
    const names = r.unreadable.map((u) => basename(u.path));
    out.push(`Couldn’t read ${names.length === 1 ? names[0] : `${names.length} videos (${names.slice(0, 3).join(', ')}${names.length > 3 ? '…' : ''})`}, so I skipped ${names.length === 1 ? 'it' : 'them'}.`);
  }
  if (d[0]?.moment.label === 'the part you picked') out.push('This is the part you picked.');
  else if (r.alternatives.length) {
    const n = r.alternatives.length + d.length;
    const where = many ? ` in ${r.searched} videos` : '';
    out.push(`Found ${n} matching moments${where} and used the best ${d.length === 1 ? 'one' : d.length}. The others are here if you’d rather:`);
  } else if (many) {
    out.push(`Looked through ${r.searched} videos. ${d.length === 1 ? 'This was the best match.' : `These ${d.length} were the best matches.`}`);
  } else if (!applied.length && !skipped.length) out.push(d.length === 1 ? 'Here’s the edit.' : `Here are ${d.length} edits.`);
  return out.join(' ');
}

/** What the start button's caption says, so the wait isn't a surprise. */
export function startHint(ready: boolean, refs: string[], videos: EditFootage[]): string {
  if (!ready) return 'Pick a style and some footage to start.';
  const parts: string[] = [];
  const unread = videos.filter((v) => !v.indexed).length;
  if (refs.length) parts.push(`Learns the style (about 2 min a reference), then edits.`);
  if (videos.length > 1) {
    parts.push(unread ? `Reads the ${unread} new video${unread === 1 ? '' : 's'} first (a few minutes an hour of footage), then looks through all ${videos.length}.` : `Looks through all ${videos.length} videos.`);
  } else if (!refs.length) {
    parts.push(unread ? 'The first edit of a video reads it first: about 10 minutes an hour of footage.' : 'Takes a minute or two.');
  }
  parts.push(refs.some(isLink) ? 'Nothing leaves this Mac but the link downloads.' : 'Everything stays on this Mac.');
  return parts.join(' ');
}

/** "12 videos · 4 indexed" (or one video's own length and size). */
export function footageSummary(videos: EditFootage[], more = 0): string {
  const n = videos.length;
  const indexed = videos.filter((v) => v.indexed).length;
  const parts = [`${n} video${n === 1 ? '' : 's'}`];
  if (indexed) parts.push(indexed === n ? 'all indexed' : `${indexed} indexed`);
  if (more) parts.push(`the newest ${n} of ${n + more}`);
  return parts.join(' · ');
}

/** "Use 48:12 instead", or with several videos "Use stream.mp4 at 48:12 instead". */
export function altLabel(a: { start: number; footage?: string }, several: boolean): string {
  return several && a.footage ? `Use ${basename(a.footage)} at ${fmtHMS(a.start)} instead` : `Use ${fmtHMS(a.start)} instead`;
}

/** The progress line while it reads several videos: "edit:index:3/12:transcript" -> "Reading video 3 of 12". */
export function readingLabel(stage: string | null | undefined): string | undefined {
  const m = /^edit:index:(\d+)\/(\d+)/.exec(stage ?? '');
  return m ? `Reading video ${m[1]} of ${m[2]}` : undefined;
}

/** The job's videos, whether it was sent one or several. */
export function footageOf(params: Record<string, unknown>): string[] {
  const f = params.footage;
  return Array.isArray(f) ? f.map(String) : f ? [String(f)] : [];
}
