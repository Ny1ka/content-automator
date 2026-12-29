import type { ReactNode } from 'react';
import { Icon, type IconName } from '../ui/Icon';
import './EmptyState.css';

export interface EmptyStateProps {
  title: string;
  icon?: IconName;
  action?: ReactNode;
  children?: ReactNode;
}

export function EmptyState({ title, icon = 'film', action, children }: EmptyStateProps) {
  return (
    <div className="ca-empty">
      <span className="ca-empty__icon" aria-hidden>
        <Icon name={icon} size={20} />
      </span>
      <div className="title">{title}</div>
      {children ? <p className="ca-empty__body">{children}</p> : null}
      {action ?? null}
    </div>
  );
}
