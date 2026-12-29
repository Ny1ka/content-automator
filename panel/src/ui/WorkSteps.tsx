import { useState } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import './Thinking.css';
import './WorkSteps.css';

export interface WorkStep {
  label: string;
  status: 'pending' | 'active' | 'done' | 'failed';
}

export interface WorkStepsProps {
  steps: WorkStep[];
  eta?: string;
  paused?: boolean;
  summary?: string;
  defaultOpen?: boolean;
}

/** One line: the step it's on and the time left. Click it for every step. */
export function WorkSteps({ steps, eta, paused, summary, defaultOpen }: WorkStepsProps) {
  const [open, setOpen] = useState(!!defaultOpen);
  const now = steps.find((s) => s.status === 'active' || s.status === 'failed');
  const line =
    !now ? <span>{summary}</span>
    : paused ? <span>{now.label}</span>
    : now.status === 'failed' ? <span className="ca-work__failed">{now.label}</span>
    : <span key={now.label} className="ca-thinking">{now.label}</span>;
  const inner = (
    <>
      {line}
      {now && (paused || eta) ? <span className="ca-tc caption">{paused ? 'Paused' : eta}</span> : null}
    </>
  );
  // Said when it changes. It can't be inside the button: a live region there drops out of the button's name.
  const spoken = now && !paused ? (
    <span className="ca-visually-hidden" role="status">
      {now.label}
    </span>
  ) : null;
  if (!steps.length) return <div className="ca-work"><span className="ca-work__line">{inner}</span></div>;
  return (
    <div className="ca-work">
      <button type="button" className={cx('ca-work__line', open && 'is-open')} aria-expanded={open} onClick={() => setOpen(!open)}>
        {inner}
        <Icon name="chevron-right" size={14} />
      </button>
      {spoken}
      {open ? (
        <ol className="ca-steps">
          {steps.map((s, i) => (
            <li key={`${i}:${s.label}`} className={cx('ca-step', `is-${s.status}`)}>
              <span className="ca-step__mark" aria-hidden>
                {s.status === 'done' ? <Icon name="check" size={14} /> : s.status === 'failed' ? <Icon name="alert" size={14} /> : <span className="ca-step__dot" />}
              </span>
              <span>{s.label}</span>
              <span className="ca-visually-hidden">{`, ${s.status}`}</span>
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}
