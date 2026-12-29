import { Badge } from '../ui/Badge';
import { Banner } from '../ui/Banner';
import { Button } from '../ui/Button';
import './PlanPreview.css';

export interface PlanOp {
  verb: string;
  target: string;
  detail?: string;
}

export interface PlanPreviewProps {
  ops: PlanOp[];
  range?: string;
  version: string;
  warning?: string;
  status?: 'pending' | 'applied';
  /** Apply was pressed and the change is being made: Apply shows progress, Discard is off. */
  applying?: boolean;
  onApply?: () => void;
  onDiscard?: () => void;
}

export function PlanPreview({ ops, range, version, warning, status, applying, onApply, onDiscard }: PlanPreviewProps) {
  const n = ops.length;
  return (
    <section className="ca-card ca1-plan" aria-label="Plan preview">
      <header className="ca1-plan__head">
        <span className="heading">{`Plan · ${n} change${n === 1 ? '' : 's'}`}</span>
        {range ? <span className="ca1-plan__range ca-tc caption">{range}</span> : null}
      </header>
      <ol className="ca1-plan__ops">
        {ops.map((o, i) => (
          <li key={i} className="ca1-op">
            <span className="ca1-op__verb">{o.verb}</span>
            <span className="ca1-op__target code">{o.target}</span>
            {o.detail ? <span className="ca1-op__detail caption ca-muted">{o.detail}</span> : null}
          </li>
        ))}
      </ol>
      {warning ? <Banner tone="warn" compact title={warning} /> : null}
      <footer className="ca1-plan__foot">
        {status === 'applied' ? (
          <Badge tone="signal" icon="check">{`Applied as ${version}`}</Badge>
        ) : (
          <>
            <span className="caption ca-faint">Outside the range stays as is</span>
            <span className="ca-spacer" />
            <Button variant="ghost" size="sm" onClick={onDiscard} disabled={applying}>
              Discard
            </Button>
            <Button variant="primary" size="sm" onClick={onApply} loading={applying}>
              {`Apply as ${version}`}
            </Button>
          </>
        )}
      </footer>
    </section>
  );
}
