import { useState } from 'react';
import './Toggle.css';

export interface ToggleProps {
  label?: string;
  checked?: boolean;
  defaultChecked?: boolean;
  onChange?: (checked: boolean) => void;
  disabled?: boolean;
}

export function Toggle({ label, checked, defaultChecked, onChange, disabled }: ToggleProps) {
  const [internal, setInternal] = useState(!!defaultChecked);
  const on = checked !== undefined ? checked : internal;
  function flip() {
    if (checked === undefined) setInternal(!on);
    onChange?.(!on);
  }
  return (
    <label className="ca-toggle">
      <button type="button" role="switch" aria-checked={on} disabled={disabled} className="ca-toggle__track" onClick={flip}>
        <span className="ca-toggle__thumb" />
      </button>
      {label ? <span>{label}</span> : null}
    </label>
  );
}
