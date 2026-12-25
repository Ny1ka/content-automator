import type { ReactNode } from 'react';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import './Badge.css';

export type Tone = 'neutral' | 'signal' | 'range' | 'danger' | 'warn';
export type JobStatus = 'queued' | 'running' | 'done' | 'review' | 'failed' | 'paused';

export interface BadgeProps {
  tone?: Tone;
  icon?: IconName;
  dot?: boolean;
  className?: string;
  children?: ReactNode;
}

export function Badge({ tone = 'neutral', icon, dot, className, children }: BadgeProps) {
  const mark = icon ? <Icon name={icon} size={12} /> : dot === false ? null : <span className="ca-badge__dot" aria-hidden />;
  return (
    <span className={cx('ca-badge', `ca-badge--${tone}`, className)}>
      {mark}
      {children}
    </span>
  );
}

const STATUS: Record<JobStatus, { tone: Tone; label: string; icon?: IconName }> = {
  queued: { tone: 'neutral', label: 'Queued' },
  running: { tone: 'signal', label: 'Running' },
  done: { tone: 'signal', label: 'Done', icon: 'check' },
  failed: { tone: 'danger', label: 'Failed', icon: 'alert' },
  review: { tone: 'warn', label: 'Needs review', icon: 'alert' },
  paused: { tone: 'neutral', label: 'Paused', icon: 'pause' },
};

export interface StatusBadgeProps {
  status: JobStatus;
  children?: ReactNode;
}

/** Status is always a word (and usually an icon), never color alone. */
export function StatusBadge({ status, children }: StatusBadgeProps) {
  const s = STATUS[status] ?? STATUS.queued;
  return (
    <Badge tone={s.tone} icon={s.icon}>
      {children ?? s.label}
    </Badge>
  );
}
