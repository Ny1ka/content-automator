import type { ReactNode } from 'react';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import './Banner.css';

export interface BannerProps {
  tone?: 'neutral' | 'signal' | 'warn' | 'danger';
  title?: string;
  icon?: IconName;
  compact?: boolean;
  action?: ReactNode;
  children?: ReactNode;
}

export function Banner({ tone = 'neutral', title, icon, compact, action, children }: BannerProps) {
  const glyph = icon ?? (tone === 'danger' || tone === 'warn' ? 'alert' : tone === 'signal' ? 'check' : 'info');
  return (
    <div className={cx('ca-banner', `ca-banner--${tone}`, compact && 'is-compact')} role={tone === 'danger' ? 'alert' : 'status'}>
      <Icon name={glyph} size={compact ? 14 : 16} className="ca-banner__icon" />
      <div className="ca-banner__text">
        {title ? <div className="ca-banner__title">{title}</div> : null}
        {children ? <div className="ca-banner__body">{children}</div> : null}
      </div>
      {action ? <div className="ca-banner__action">{action}</div> : null}
    </div>
  );
}
