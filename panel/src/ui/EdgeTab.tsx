import { cx } from './cx';
import { Icon } from './Icon';
import './EdgeTab.css';

export interface EdgeTabProps {
  open: boolean;
  state?: 'idle' | 'working' | 'done';
  onClick?: () => void;
}

/** What the panel leaves on Resolve's edge while it's minimized. */
export function EdgeTab({ open, state = 'idle', onClick }: EdgeTabProps) {
  const say = state === 'working' ? ', working' : state === 'done' ? ', edit ready' : '';
  if (!open) return null;
  return (
    <button type="button" className={cx('ca-edge', 'is-open')} aria-label={`Open Content Automator${say}`} onClick={onClick}>
      <span className="ca-panel__glass" />
      <Icon name="chat" size={18} />
      {state === 'working' ? <span className="ca-spinner" aria-hidden /> : state === 'done' ? <span className="ca-edge__dot" aria-hidden /> : null}
    </button>
  );
}
