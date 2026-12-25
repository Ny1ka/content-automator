import { cx } from './cx';
import { Badge } from './Badge';
import './MetricRow.css';

export interface MetricRowProps {
  label: string;
  value: number;
  min: number;
  max: number;
  unit?: string;
  scaleMin?: number;
  scaleMax?: number;
}

/** One measured style metric against the references' range. Status is a word and an icon, not color only. */
export function MetricRow({ label, value: v, min: lo, max: hi, unit = '', scaleMin, scaleMax }: MetricRowProps) {
  const pad = (hi - lo) * 0.6 || 1;
  const a = scaleMin ?? Math.min(lo, v) - pad;
  const b = scaleMax ?? Math.max(hi, v) + pad;
  const pc = (x: number) => Math.max(0, Math.min(100, ((x - a) / (b - a)) * 100));
  const ok = v >= lo && v <= hi;
  return (
    <div className="ca-metric">
      <div className="ca-metric__row">
        <span className="ca-metric__label">{label}</span>
        <span className="ca-metric__value ca-tc caption">{`${v}${unit}`}</span>
        <Badge tone={ok ? 'signal' : 'danger'} icon={ok ? 'check' : 'alert'}>
          {ok ? 'In range' : v < lo ? 'Low' : 'High'}
        </Badge>
      </div>
      <div className="ca-metric__bar" aria-hidden>
        <span className="ca-metric__band" style={{ left: `${pc(lo)}%`, width: `${pc(hi) - pc(lo)}%` }} />
        <span className={cx('ca-metric__mark', !ok && 'is-off')} style={{ left: `${pc(v)}%` }} />
      </div>
      <div className="caption ca-faint">{`References ${lo}–${hi}${unit}`}</div>
    </div>
  );
}
