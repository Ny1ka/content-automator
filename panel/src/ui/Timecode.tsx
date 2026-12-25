import type { ReactNode } from 'react';
import { cx } from './cx';

export interface TimecodeProps {
  className?: string;
  children: ReactNode;
}

export function Timecode({ className, children }: TimecodeProps) {
  return <span className={cx('ca-tc', 'timecode', className)}>{children}</span>;
}
