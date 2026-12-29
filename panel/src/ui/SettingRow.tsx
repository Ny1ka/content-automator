import { cloneElement, isValidElement, useId, type ReactElement, type ReactNode } from 'react';
import { AspectGlyph } from './AspectGlyph';
import { Button } from './Button';
import { Icon, type IconName } from './Icon';
import { IconButton } from './IconButton';
import { Toggle } from './Toggle';
import './SettingRow.css';

export interface SettingRowProps {
  /** link opens a page, pick is one of a list, toggle/button/text as named. Default: `control`, else link. */
  kind?: 'link' | 'toggle' | 'pick' | 'button' | 'text';
  label: ReactNode;
  hint?: ReactNode;
  value?: string;
  icon?: IconName;
  aspect?: string;
  /** `button`: what the button says */
  action?: string;
  checked?: boolean;
  disabled?: boolean;
  busy?: boolean;
  onClick?: () => void;
  onChange?: (checked: boolean) => void;
  /** `pick`: opens the thing's own page, from a chevron of its own beside the row */
  onMore?: () => void;
  moreLabel?: string;
  /** Any other control on the right (a badge, two buttons, a segmented control). */
  control?: ReactNode;
}

/** One setting: label and quiet hint on the left, the value or control on the right. */
export function SettingRow({ kind, label, hint, value, icon, aspect, action, checked, disabled, busy, onClick, onChange, onMore, moreLabel, control }: SettingRowProps) {
  const id = useId();
  const labelId = `${id}-label`;
  const hintId = hint ? `${id}-hint` : undefined;
  const text = (
    <>
      {aspect ? <AspectGlyph aspect={aspect} size={18} /> : icon ? <Icon name={icon} size={18} /> : null}
      <span className="ca-setting__text">
        <span id={labelId}>{label}</span>
        {hint ? (
          <span id={hintId} className="caption ca-muted">
            {hint}
          </span>
        ) : null}
      </span>
    </>
  );
  const what = kind ?? (control !== undefined ? 'text' : 'link');
  if (what === 'link' || what === 'pick') {
    const row = (
      <button type="button" className="ca-setting is-link" onClick={onClick} disabled={disabled} aria-pressed={what === 'pick' ? !!checked : undefined}>
        {text}
        {value ? <span className="ca-setting__value ca-truncate">{value}</span> : null}
        {what === 'link' ? <Icon name="chevron-right" size={14} /> : checked ? <Icon name="check" size={16} /> : null}
      </button>
    );
    if (!onMore) return row;
    return (
      <div className="ca-setting-pair">
        {row}
        <IconButton icon="chevron-right" size="sm" label={moreLabel ?? 'Open'} onClick={onMore} />
      </div>
    );
  }
  const wired =
    isValidElement(control) && control.type === Toggle
      ? cloneElement(control as ReactElement<{ labelledBy?: string; describedBy?: string }>, { labelledBy: labelId, describedBy: hintId })
      : control;
  return (
    <div className="ca-setting">
      {text}
      {what === 'toggle' ? <Toggle checked={!!checked} disabled={disabled} onChange={onChange} labelledBy={labelId} describedBy={hintId} /> : null}
      {what === 'button' ? (
        <Button size="sm" onClick={onClick} disabled={disabled} loading={busy} aria-describedby={labelId}>
          {action}
        </Button>
      ) : null}
      {value && what === 'text' ? <span className="ca-setting__value ca-truncate">{value}</span> : null}
      {wired ?? null}
    </div>
  );
}

export interface SettingsSectionProps {
  title?: string;
  hint?: ReactNode;
  children: ReactNode;
}

/** A card of SettingRows separated by hairlines, with an optional heading above and a quiet note below. */
export function SettingsSection({ title, hint, children }: SettingsSectionProps) {
  const id = useId();
  return (
    <section className="ca-settings-section" aria-labelledby={title ? id : undefined}>
      {title ? (
        <h3 id={id} className="heading ca-settings-section__title">
          {title}
        </h3>
      ) : null}
      <div className="ca-settings">{children}</div>
      {hint ? <p className="caption ca-panel__note">{hint}</p> : null}
    </section>
  );
}
