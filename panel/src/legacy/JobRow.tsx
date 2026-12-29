import type { ReactNode } from 'react';
import { StatusBadge, type JobStatus } from '../ui/Badge';
import { Icon } from '../ui/Icon';
import { Progress } from '../ui/Progress';
import './JobRow.css';

export interface Stage {
  name: string;
  status: 'done' | 'active' | 'pending' | 'failed';
}

export function Stages({ stages }: { stages: Stage[] }) {
  return (
    <ol className="ca-stages">
      {stages.map((s, i) => {
        const mark = s.status === 'done' ? 'check' : s.status === 'failed' ? 'x' : null;
        return (
          <li key={i} className={`ca-stage is-${s.status}`}>
            <span className="ca-stage__mark" aria-hidden>
              {mark ? <Icon name={mark} size={9} /> : null}
            </span>
            <span>{s.name}</span>
            <span className="ca-visually-hidden">{`, ${s.status}`}</span>
          </li>
        );
      })}
    </ol>
  );
}

export interface JobRowProps {
  title: string;
  meta?: string;
  status: JobStatus;
  stages?: Stage[];
  progress?: number;
  stage?: string;
  eta?: string;
  actions?: ReactNode;
  children?: ReactNode;
}

export function JobRow({ title, meta, status, stages, progress, stage, eta, actions, children }: JobRowProps) {
  return (
    <article className="ca-card ca-job">
      <header className="ca-job__head">
        <div className="ca-job__titles">
          <div className="heading ca-truncate">{title}</div>
          {meta ? <div className="caption ca-muted ca-truncate">{meta}</div> : null}
        </div>
        <StatusBadge status={status} />
      </header>
      {stages ? <Stages stages={stages} /> : null}
      {progress !== undefined ? (
        <Progress value={progress} label={stage} detail={eta} tone={status === 'failed' ? 'danger' : undefined} />
      ) : null}
      {children ?? null}
      {actions ? <footer className="ca-job__actions">{actions}</footer> : null}
    </article>
  );
}
