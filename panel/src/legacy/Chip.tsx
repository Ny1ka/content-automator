import type { ReactNode } from 'react';
import { cx } from '../ui/cx';
import { Icon, type IconName } from '../ui/Icon';
import './Chip.css';

export type ItemKind = 'zoom' | 'caption' | 'media' | 'sfx' | 'music' | 'cut' | 'effect' | 'clip' | 'range';

export const KIND_ICON: Record<ItemKind, IconName> = {
  zoom: 'zoom',
  caption: 'type',
  sfx: 'sfx',
  media: 'image',
  music: 'music',
  cut: 'scissors',
  effect: 'contrast',
  clip: 'film',
  range: 'flag',
};

export interface ChipProps {
  kind?: ItemKind;
  icon?: IconName;
  meta?: string;
  selected?: boolean;
  locked?: boolean;
  onClick?: () => void;
  className?: string;
  children: ReactNode;
}

export function Chip({ kind, icon, meta, selected, locked, onClick, className, children }: ChipProps) {
  const glyph = icon ?? (kind ? KIND_ICON[kind] : undefined);
  const cls = cx('ca1-chip', selected && 'is-selected', locked && 'is-locked', className);
  const inner = (
    <>
      {glyph ? <Icon name={glyph} size={14} /> : null}
      <span>{children}</span>
      {meta ? <span className="ca1-chip__meta">{meta}</span> : null}
      {locked ? <Icon name="lock" size={12} label="Locked, outside range" /> : null}
    </>
  );
  return onClick ? (
    <button type="button" onClick={onClick} className={cls} aria-pressed={!!selected}>
      {inner}
    </button>
  ) : (
    <span className={cls}>{inner}</span>
  );
}
