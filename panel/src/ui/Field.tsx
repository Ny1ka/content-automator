import type { InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import './Field.css';

export interface FieldProps {
  id: string;
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}

export function Field({ id, label, hint, error, children }: FieldProps) {
  return (
    <div className="ca-field">
      <label className="ca-field__label" htmlFor={id}>
        {label}
      </label>
      {children}
      {error ? (
        <div className="ca-field__error" role="alert">
          <Icon name="alert" size={14} />
          {error}
        </div>
      ) : hint ? (
        <div className="ca-field__hint">{hint}</div>
      ) : null}
    </div>
  );
}

export interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  mono?: boolean;
  invalid?: boolean;
}

export function TextField({ mono, className, invalid, ...rest }: TextFieldProps) {
  return <input type="text" {...rest} className={cx('ca-input', mono && 'is-mono', className)} aria-invalid={invalid || undefined} />;
}

export interface TextAreaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
}

export function TextArea({ className, invalid, ...rest }: TextAreaProps) {
  return <textarea rows={3} {...rest} className={cx('ca-input', 'ca-textarea', className)} aria-invalid={invalid || undefined} />;
}
