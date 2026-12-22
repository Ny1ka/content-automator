import type { LastCheck } from '../api/types';
import { basename } from '../app/format';
import { Banner, MetricRow, StyleScore } from '../ui';
import { metricRows } from './check';
import { shortDate } from './format';

/** The latest style check of an edit made with this preset: the score, and the metrics that explain it
 * (StyleScore is never shown alone). Problems the render had come after. */
export function StyleCheck({ check }: { check: LastCheck }) {
  if (check.score == null) return null;
  const rows = metricRows(check.metrics);
  const notes = check.metrics.filter((m) => m.status === 'na' && m.note).map((m) => m.note);
  const problems = check.qc.filter((q) => q.severity === 'fail');
  const warnings = check.qc.filter((q) => q.severity === 'warn');
  return (
    <section className="ca-stack ca-check" aria-label="Style check">
      <StyleScore score={check.score} />
      <p className="caption ca-muted">{`Last edit with this preset: ${basename(check.video)}, ${shortDate(check.checked)}. Measured like a reference.`}</p>
      <div className="ca-stack ca-check__rows">
        {rows.map(({ key, ...r }) => (
          <MetricRow key={key} {...r} />
        ))}
      </div>
      {notes.length ? <p className="caption ca-muted">{notes.join(' ')}</p> : null}
      {problems.length ? (
        <Banner tone="danger" icon="alert" compact title="Fix before posting">
          {problems.map((q) => q.message).join(' · ')}
        </Banner>
      ) : null}
      {warnings.length ? (
        <Banner tone="warn" icon="alert" compact>
          {warnings.map((q) => q.message).join(' · ')}
        </Banner>
      ) : null}
    </section>
  );
}
