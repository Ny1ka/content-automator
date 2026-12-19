import { cx } from './cx';
import './Progress.css';

export interface ProgressProps {
  value?: number;
  label?: string;
  detail?: string;
  tone?: 'danger';
}

/** Determinate when `value` (0–100) is given, indeterminate otherwise. */
export function Progress({ value, label, detail, tone }: ProgressProps) {
  const indeterminate = value == null;
  const pct = indeterminate ? null : Math.max(0, Math.min(100, value));
  return (
    <div className="ca-progress">
      {label || detail ? (
        <div className="ca-progress__row">
          <span>{label}</span>
          <span className="ca-progress__detail">{detail != null ? detail : pct == null ? '' : `${Math.round(pct)}%`}</span>
        </div>
      ) : null}
      <div
        className={cx('ca-progress__track', indeterminate && 'is-indeterminate', tone === 'danger' && 'is-danger')}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
        aria-label={label || 'Progress'}
      >
        <div className="ca-progress__fill" style={pct == null ? undefined : { width: `${pct}%` }} />
      </div>
    </div>
  );
}
