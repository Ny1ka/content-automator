import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import { KIND_ICON, type ItemKind } from './kinds';
import './Chip.css';

export interface ChipProps {
  label: string;
  kind?: ItemKind;
  icon?: IconName;
  onRemove?: () => void;
  onClick?: () => void;
}

export function Chip({ label, kind, icon, onRemove, onClick }: ChipProps) {
  const glyph = icon ?? (kind ? KIND_ICON[kind] : undefined);
  const cls = cx('ca-chip', kind === 'range' && 'is-range');
  const inner = (
    <>
      {glyph ? <Icon name={glyph} size={14} /> : null}
      <span className="ca-truncate">{label}</span>
    </>
  );
  if (onClick) {
    return (
      <button type="button" className={cls} onClick={onClick}>
        {inner}
      </button>
    );
  }
  return (
    <span className={cls}>
      {inner}
      {onRemove ? (
        <button type="button" className="ca-chip__x" aria-label={`Remove ${label}`} onClick={onRemove}>
          <Icon name="x" size={12} />
        </button>
      ) : null}
    </span>
  );
}
