import type { PolishOutcome, PolishVersion } from '../api/types';
import type { Version } from '../ui';
import { fmtClock } from '../app/format';

type Plan = Extract<PolishOutcome, { kind: 'plan' }>;

/** Who understood the request, in the chat message's meta line. */
export function fromModel(source: string): string {
  return { rule: 'rule', tier1: 'on-device model', tier2: 'local model', tier3: 'cloud model' }[source] ?? source;
}

/** The editor's reply to a plan: the model's sentence if it gave one, else a count. */
export function planSay(p: Plan): string {
  if (p.say) return p.say;
  const n = p.lines.length;
  return `${n === 1 ? 'One change' : `${n} changes`}, all inside the range. Nothing else in the edit moves.`;
}

/** Resolve has no scriptable clip volume (ADR 0033): say so before a gain change is applied there. */
export function gainWarning(p: Plan, resolveConnected: boolean): string {
  if (!resolveConnected) return '';
  const gain = p.ops.some((o) => o.op === 'set_volume' || (o.op === 'set_param' && o.key === 'gain_db'));
  return gain ? 'Resolve can’t change clip volume from a script: the volume change shows in renders, not on the Resolve timeline.' : '';
}

/** "2026-12-22T22:02:00-0500" → epoch seconds (the engine's offset has no colon). */
export function parseTs(ts: string): number | null {
  if (!ts) return null;
  const t = Date.parse(ts.replace(/([+-]\d{2})(\d{2})$/, '$1:$2'));
  return Number.isNaN(t) ? null : t / 1000;
}

export function versionRows(versions: PolishVersion[], now = Date.now()): Version[] {
  return versions.map((v) => {
    const t = parseTs(v.time);
    return { id: v.id, note: v.note || 'Saved version', time: t == null ? '' : fmtClock(t, now), current: v.current };
  });
}
