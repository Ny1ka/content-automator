import type { ReactNode } from 'react';
import { cx } from '../ui/cx';
import './ChatMessage.css';

export interface ChatMessageProps {
  role: 'user' | 'editor';
  meta?: string;
  children: ReactNode;
}

export function ChatMessage({ role, meta, children }: ChatMessageProps) {
  const user = role === 'user';
  return (
    <div className={cx('ca1-msg', user ? 'ca-msg--user' : 'ca-msg--editor')}>
      {user ? null : <div className="label ca-faint">{`Editor${meta ? ` · ${meta}` : ''}`}</div>}
      <div className="ca1-msg__body">{children}</div>
    </div>
  );
}
