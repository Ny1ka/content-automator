import type { ButtonHTMLAttributes } from 'react';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import './IconButton.css';

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: IconName;
  label: string;
  size?: 'sm' | 'md';
  variant?: 'secondary' | 'primary';
  active?: boolean;
}

export function IconButton({ icon, label, size = 'md', variant, className, active, ...rest }: IconButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={cx('ca-iconbtn', `ca-iconbtn--${size}`, variant && `ca-iconbtn--${variant}`, active && 'is-active', className)}
      aria-label={label}
      title={label}
      aria-pressed={active === undefined ? undefined : !!active}
    >
      <Icon name={icon} size={size === 'sm' ? 14 : 16} />
    </button>
  );
}
