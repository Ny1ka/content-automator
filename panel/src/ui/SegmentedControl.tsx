import { useState } from 'react';
import './SegmentedControl.css';

export interface SegmentedControlProps {
  options: { value: string; label: string }[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  label: string;
}

export function SegmentedControl({ options, value, defaultValue, onChange, label }: SegmentedControlProps) {
  const [internal, setInternal] = useState(defaultValue ?? options[0]?.value);
  const current = value !== undefined ? value : internal;
  function pick(v: string) {
    if (value === undefined) setInternal(v);
    onChange?.(v);
  }
  return (
    <div className="ca-seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === current} className="ca-seg__opt" onClick={() => pick(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
