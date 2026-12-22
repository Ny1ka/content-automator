import type { ReactNode } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import './Disclosure.css';

export interface DisclosureProps {
  /** what's inside, as a noun phrase: "Fine-tune", "More settings" */
  title: string;
  /** one line saying what's in it, shown while closed and open */
  hint?: string;
  defaultOpen?: boolean;
  className?: string;
  children: ReactNode;
}

/** A closed-by-default section for finer settings (design/proposals/SimplerPanel.md). Native
 *  details/summary: keyboard and screen readers get the expanded state for free. */
export function Disclosure({ title, hint, defaultOpen, className, children }: DisclosureProps) {
  return (
    <details className={cx('ca-disclosure', className)} open={defaultOpen}>
      <summary className="ca-disclosure__summary">
        <Icon name="chevron-right" size={16} className="ca-disclosure__chevron" />
        <span className="ca-disclosure__text">
          <span className="heading">{title}</span>
          {hint ? <span className="caption ca-muted">{hint}</span> : null}
        </span>
      </summary>
      <div className="ca-disclosure__body">{children}</div>
    </details>
  );
}
