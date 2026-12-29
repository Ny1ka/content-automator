import { Fragment, type ReactNode } from 'react';
import { cx } from './cx';
import './ChatMessage.css';

export interface ChatMessageProps {
  role: 'user' | 'editor';
  text?: string;
  children?: ReactNode;
  enter?: boolean;
  /** Fade the words in one after another. Only for a reply that has just arrived. */
  stream?: boolean;
}

/** After this many words the rest arrive together, so a long answer isn't slow to read. */
const STAGGERED = 60;

export function ChatMessage({ role, text, children, enter, stream }: ChatMessageProps) {
  let body: ReactNode = text ?? children;
  if (stream && typeof body === 'string') {
    body = body.split(' ').map((w, i) => (
      <Fragment key={i}>
        {i ? ' ' : null}
        <span className="ca-word" style={{ animationDelay: `calc(var(--stagger-word) * ${Math.min(i, STAGGERED)})` }}>
          {w}
        </span>
      </Fragment>
    ));
  }
  return (
    <div className={cx('ca-msg', role === 'user' ? 'ca-msg--user' : 'ca-msg--editor', enter && 'is-entering')}>
      <span className="ca-visually-hidden">{role === 'user' ? 'You: ' : 'Editor: '}</span>
      <div className="ca-msg__body">{body}</div>
    </div>
  );
}
