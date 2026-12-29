import { cx } from './cx';
import { Badge } from './Badge';
import { Banner } from './Banner';
import { Button } from './Button';
import { Icon } from './Icon';
import { IconButton } from './IconButton';
import { KIND_ICON, type ItemKind } from './kinds';
import './PlanPreview.css';

export interface PlanOp {
  kind: ItemKind;
  label: string;
  detail?: string;
  /** The user's own words, when this line is a guess at what they meant. */
  said?: string;
}

export interface PlanPreviewProps {
  ops: PlanOp[];
  version: string;
  warning?: string;
  /** closed: it was dropped or is out of date; `note` says which (design/proposals/PlanPreview-closed.md). */
  status?: 'open' | 'applied' | 'closed';
  note?: string;
  enter?: boolean;
  /** Apply was pressed and the change is being made (design/proposals/PlanPreview-applying.md). */
  applying?: boolean;
  onApply?: () => void;
  onDiscard?: () => void;
  onUndo?: () => void;
  /** Leaves out one line, by its place in `ops` (design/proposals/PlanPreview-leave-out.md). */
  onLeaveOut?: (index: number) => void;
}

export function PlanPreview({ ops, version, warning, status = 'open', note, enter, applying, onApply, onDiscard, onUndo, onLeaveOut }: PlanPreviewProps) {
  return (
    <section className={cx('ca-card', 'ca-plan', enter && 'is-entering', status === 'closed' && 'is-closed')} aria-label="Plan">
      <ol className="ca-plan__ops">
        {ops.map((o, i) => (
          <li key={i} className="ca-op">
            <Icon name={KIND_ICON[o.kind] ?? 'edit'} size={16} />
            <span className="ca-op__text">
              <span>{o.label}</span>
              {o.detail ? <span className="caption ca-muted">{o.detail}</span> : null}
              {o.said ? <span className="caption ca-muted">{`You said “${o.said}”`}</span> : null}
            </span>
            {onLeaveOut && status === 'open' ? (
              <IconButton icon="x" size="sm" label={`Leave out: ${o.label}`} disabled={applying} onClick={() => onLeaveOut(i)} />
            ) : null}
          </li>
        ))}
      </ol>
      {warning ? <Banner tone="warn" compact title={warning} /> : null}
      <footer className="ca-plan__foot">
        {status === 'closed' ? (
          <span className="caption ca-muted">{note}</span>
        ) : status === 'applied' ? (
          <>
            <Badge tone="signal" icon="check">{`Applied as ${version}`}</Badge>
            <span className="ca-spacer" />
            {onUndo ? (
              <Button variant="ghost" size="sm" icon="undo" onClick={onUndo}>
                Undo
              </Button>
            ) : null}
          </>
        ) : (
          <>
            <span className="ca-spacer" />
            {onDiscard ? (
              <Button variant="ghost" size="sm" onClick={onDiscard} disabled={applying}>
                Discard
              </Button>
            ) : null}
            <Button variant="primary" size="sm" onClick={onApply} loading={applying}>
              Apply
            </Button>
          </>
        )}
      </footer>
    </section>
  );
}
