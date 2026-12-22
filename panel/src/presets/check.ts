import type { CheckMetric } from '../api/types';
import type { MetricRowProps } from '../ui';

// Style-check metrics as MetricRow shows them: shares as percentages, everything rounded for reading.

const AS_PERCENT: Record<string, string> = { caption_y: '% down', caption_size: '% of height' };
const PLACES: Record<string, number> = { zoom_scale: 2, loudness: 1, words_per_card: 0 };

/** MetricRow props for a measured metric, or null when it wasn't measured. */
export function metricRow(m: CheckMetric): MetricRowProps | null {
  if (m.value == null || m.status === 'na') return null;
  const pct = AS_PERCENT[m.name];
  const k = pct ? 100 : 1;
  const places = pct ? (m.name === 'caption_size' ? 1 : 0) : (PLACES[m.name] ?? 1);
  const r = (v: number) => Number((v * k).toFixed(places));
  return { label: m.label, value: r(m.value), min: r(m.lo), max: r(m.hi), unit: pct ?? m.unit };
}

/** Failures first (the check already sorts them), measured only. */
export function metricRows(ms: CheckMetric[]): (MetricRowProps & { key: string })[] {
  return ms.flatMap((m) => {
    const row = metricRow(m);
    return row ? [{ ...row, key: m.name }] : [];
  });
}
