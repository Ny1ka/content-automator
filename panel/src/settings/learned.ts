import type { Learning, LearnedValue, PresetRef } from '../api/types';
import type { Tone } from '../ui';
import { basename } from '../app/format';

// How Learn Style's measured fields read in the panel. Fields not listed here stay in the style report.

interface Field {
  label: string;
  fmt: (v: number) => string;
  /** a value of 0 here means "doesn't", which the rows leave out */
  hideZero?: boolean;
}

const num = (unit = '', places = 1) => (v: number) => `${trim(v, places)}${unit}`;
const pct = (v: number) => `${Math.round(v * 100)}%`;

const FIELDS: Record<string, Field> = {
  'zoom.punch_scale': { label: 'Punch zoom', fmt: num('×', 2), hideZero: true },
  'zoom.scale': { label: 'Smooth zoom', fmt: num('×', 2), hideZero: true },
  'zoom.per_min': { label: 'Zooms per minute', fmt: num(), hideZero: true },
  'zoom.hold_s': { label: 'Zoom hold', fmt: num(' s'), hideZero: true },
  'pacing.per_min': { label: 'Cuts per minute', fmt: num() },
  'pauses.p90_s': { label: 'Longest pause', fmt: num(' s', 2) },
  'captions.words_per_card': { label: 'Words per caption', fmt: num('', 0) },
  'captions.size_px': { label: 'Caption size', fmt: num('px', 0) },
  'captions.position_y': { label: 'Caption height', fmt: (v) => `${Math.round(v * 100)}% down` },
  'inserts.per_min': { label: 'Media inserts per minute', fmt: num() },
  'triggers.sfx': { label: 'Zooms with a sound effect', fmt: pct, hideZero: true },
  'audio.lufs': { label: 'Loudness', fmt: num(' LUFS') },
  'layout.duration_s': { label: 'Length', fmt: num(' s', 0) },
};

const CHOICES: Record<string, (v: string) => string> = {
  'captions.font': (v) => `${basename(v).replace(/\.[a-z]+$/i, '')} captions`,
  'audio.sfx.repeated.asset': (v) => `${v} on every zoom`,
  'layout.layout': (v) => ({ pip: 'Picture-in-picture facecam', facecam_top: 'Facecam on top', stacked: 'Facecam and gameplay stacked', full: 'Full frame' })[v] ?? v,
  'pacing.transitions.kind': (v) => (v === 'cut' ? 'Straight cuts' : `${v[0]?.toUpperCase()}${v.slice(1)} transitions`),
};

const TRIGGERS: Record<string, string> = {
  says_what_it_shows: 'Says what it shows',
  names: 'Names something',
  reaction: 'A laugh or scream',
  loud: 'A loud moment',
  pause: 'A pause',
  line: 'Any other line',
};
const MEDIA: Record<string, string> = { text_card: 'text card', screenshot: 'screenshot', meme: 'meme', photo: 'photo', clip: 'clip' };

export interface LearnedRow {
  path: string;
  label: string;
  value: string;
  range: string;
}

function trim(v: number, places: number): string {
  return String(Number(v.toFixed(places)));
}

function row(path: string, f: Field, v: LearnedValue): LearnedRow {
  const hi = f.fmt(v.max);
  const unit = hi.replace(/^[\d.-]+/, '');
  const low = f.fmt(v.min);
  const lo = unit && low.endsWith(unit) ? low.slice(0, -unit.length) : low;
  const range = v.n < 2 ? 'One reference' : v.min === v.max ? `All ${v.n} references` : `References ${lo}–${hi}`;
  return { path, label: f.label, value: f.fmt(v.median), range };
}

/** "Always the same" (the signature), "Changes from video to video", and the choices everyone made. */
export function learnedRows(l: Learning): { always: LearnedRow[]; varies: LearnedRow[]; choices: string[] } {
  const sig = new Set(l.signature);
  const always: LearnedRow[] = [];
  const varies: LearnedRow[] = [];
  for (const [path, f] of Object.entries(FIELDS)) {
    const v = l.values[path];
    if (!v || (f.hideZero && v.median === 0)) continue;
    (sig.has(path) || v.n < 2 ? always : varies).push(row(path, f, v));
  }
  const choices = Object.entries(CHOICES)
    .filter(([path]) => l.choices[path] && (sig.has(path) || l.references < 2))
    .map(([path, fmt]) => fmt(l.choices[path] ?? ''));
  return { always, varies, choices };
}

/** The strongest rule per trigger, most seen first. */
export function insertRules(l: Learning, max = 3): { trigger: string; media: string; share: string }[] {
  const best = new Map<string, Learning['rules'][number]>();
  for (const r of l.rules) {
    const b = best.get(r.trigger);
    if (!b || r.share > b.share) best.set(r.trigger, r);
  }
  return [...best.values()]
    .sort((a, b) => b.count - a.count || b.share - a.share)
    .slice(0, max)
    .map((r) => ({ trigger: TRIGGERS[r.trigger] ?? r.trigger, media: MEDIA[r.media] ?? r.media, share: pct(r.share) }));
}

/** A reference's Learn Style status, in words (never color alone). */
export function refStatus(r: PresetRef): { label: string; tone: Tone } {
  switch (r.status) {
    case 'measured':
      return { label: 'Measured', tone: 'signal' };
    case 'failed':
      return { label: 'Failed', tone: 'danger' };
    case 'missing':
      return { label: 'File missing', tone: 'warn' };
    case 'needs_download': // set before links were downloaded (Phase 4); they download now
    default:
      return r.kind === 'link' ? { label: 'Downloads when learned', tone: 'neutral' } : { label: 'New', tone: 'neutral' };
  }
}
