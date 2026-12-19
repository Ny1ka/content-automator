import { useState } from 'react';
import './Slider.css';

export interface SliderProps {
  id?: string;
  label?: string;
  min: number;
  max: number;
  step?: number;
  value?: number;
  defaultValue?: number;
  onChange?: (value: number) => void;
  format?: (value: number) => string;
}

export function Slider({ id, label, min, max, step, value, defaultValue, onChange, format = String }: SliderProps) {
  const [internal, setInternal] = useState(defaultValue ?? min);
  const current = value !== undefined ? value : internal;
  return (
    <div className="ca-slider">
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={current}
        aria-label={label}
        id={id}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (value === undefined) setInternal(n);
          onChange?.(n);
        }}
      />
      <output className="ca-slider__value ca-tc">{format(current)}</output>
    </div>
  );
}
