import { useState } from 'react';
import './Toggle.css';

export interface ToggleProps {
  label?: string;
  checked?: boolean;
  defaultChecked?: boolean;
  onChange?: (checked: boolean) => void;
  disabled?: boolean;
  /** Id of the element that names the switch when there's no visible label (SettingRow does this). */
  labelledBy?: string;
  describedBy?: string;
}

export function Toggle({ label, checked, defaultChecked, onChange, disabled, labelledBy, describedBy }: ToggleProps) {
  const [internal, setInternal] = useState(!!defaultChecked);
  const on = checked !== undefined ? checked : internal;
  function flip() {
    if (checked === undefined) setInternal(!on);
    onChange?.(!on);
  }
  return (
    <label className="ca-toggle">
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-labelledby={labelledBy}
        aria-describedby={describedBy}
        disabled={disabled}
        className="ca-toggle__track"
        onClick={flip}
      >
        <span className="ca-toggle__thumb" />
      </button>
      {label ? <span>{label}</span> : null}
    </label>
  );
}
