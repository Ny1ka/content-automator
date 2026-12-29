import type { PolishSelection } from '../api/types';
import type { AttachmentProps } from '../ui';
import type { ChatRange } from './types';

/** 0:08, 1:12:40. */
export function clock(s: number): string {
  const n = Math.max(0, Math.round(s));
  const [h, m, sec] = [Math.floor(n / 3600), Math.floor((n % 3600) / 60), n % 60];
  const two = (x: number) => String(x).padStart(2, '0');
  return h ? `${h}:${two(m)}:${two(sec)}` : `${m}:${two(sec)}`;
}

export function rangeLabel(r: ChatRange): string {
  const [a, b] = [clock(r.in_s), clock(r.out_s)];
  return a === b ? a : `${a}–${b}`;
}

/** What the strip says about the parts the next message is for. */
export function rangesLabel(ranges: ChatRange[]): string | undefined {
  if (!ranges.length) return undefined;
  return ranges.length === 1 ? `Only ${rangeLabel(ranges[0]!)}` : `${ranges.length} parts of this edit`;
}

/** The parts with a note, a row for each. One without is what the message is about: the strip shows it. */
export function rangeRows(ranges: ChatRange[]): AttachmentProps[] {
  return ranges.flatMap((r) => (r.note ? [{ name: rangeLabel(r), meta: r.note, icon: 'flag' as const }] : []));
}

/** Resolve's In and Out, or without them the notes on its markers ("do my notes" reads those either way). */
export function fromResolve(got: PolishSelection): ChatRange[] {
  if (got.state !== 'ok') return [];
  const edit = { job: got.job, deliverable: got.deliverable, version: got.version };
  const { fps } = got;
  const notes = (got.reviews ?? []).filter((r) => r.note.trim());
  if (notes.length && !got.in_out) return notes.map((r) => ({ in_s: r.in / fps, out_s: r.out / fps, note: r.note.trim(), ...edit }));
  return [{ in_s: got.range.in_s, out_s: got.range.out_s, ...edit }];
}

export const NO_RANGE: Record<Exclude<PolishSelection['state'], 'ok'>, string> = {
  no_range: 'Set In and Out in Resolve around the part you mean, or add a marker with a note. Then try again.',
  no_timeline: 'Open the edit’s timeline in Resolve, then try again.',
  not_ours: 'The timeline open in Resolve isn’t one I made, so I can’t change it from here.',
  offline: 'Resolve isn’t open anymore.',
};
