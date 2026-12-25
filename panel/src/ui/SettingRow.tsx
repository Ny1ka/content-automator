import { cloneElement, isValidElement, useId, type ReactElement, type ReactNode } from 'react';
import { Toggle } from './Toggle';
import './SettingRow.css';

export interface SettingRowProps {
  label: ReactNode;
  hint?: ReactNode;
  /** Shown before the label in mono (the AI model order). */
  num?: string;
  /** The control on the right. A Toggle gets labelledBy/describedBy wired to this row. */
  control?: ReactNode;
}

/** One setting: label and muted hint on the left, the control on the right (proposal, CHECKPOINT 2a). */
export function SettingRow({ label, hint, num, control }: SettingRowProps) {
  const id = useId();
  const labelId = `${id}-label`;
  const hintId = hint ? `${id}-hint` : undefined;
  const wired =
    isValidElement(control) && control.type === Toggle
      ? cloneElement(control as ReactElement<{ labelledBy?: string; describedBy?: string }>, { labelledBy: labelId, describedBy: hintId })
      : control;
  return (
    <div className="ca-setting">
      {num ? (
        <span className="timecode ca-setting__num" aria-hidden>
          {num}
        </span>
      ) : null}
      <div className="ca-setting__text">
        <span id={labelId} className="body">
          {label}
        </span>
        {hint ? (
          <span id={hintId} className="caption ca-muted">
            {hint}
          </span>
        ) : null}
      </div>
      {wired ?? null}
    </div>
  );
}

export interface SettingsSectionProps {
  title: string;
  hint?: ReactNode;
  children: ReactNode;
}

/** A heading, an optional caption, then a card of SettingRows separated by hairlines. */
export function SettingsSection({ title, hint, children }: SettingsSectionProps) {
  const id = useId();
  return (
    <section className="ca-settings-section" aria-labelledby={id}>
      <h2 id={id} className="heading">
        {title}
      </h2>
      {hint ? <p className="caption ca-muted">{hint}</p> : null}
      <div className="ca-card ca-settings-section__card">{children}</div>
    </section>
  );
}
