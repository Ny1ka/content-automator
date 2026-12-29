import { useState, type FormEvent, type ReactNode } from 'react';
import { IconButton } from '../ui/IconButton';
import './Composer.css';

export interface ComposerProps {
  context?: ReactNode;
  onSend?: (text: string) => void;
  placeholder?: string;
  disabled?: boolean;
  defaultValue?: string;
}

/** Enter sends, Shift+Enter adds a line. Empty or whitespace-only text is never sent. */
export function Composer({ context, onSend, placeholder = 'Describe the change for this range…', disabled, defaultValue = '' }: ComposerProps) {
  const [text, setText] = useState(defaultValue);
  function submit(e?: FormEvent) {
    e?.preventDefault();
    if (!text.trim() || disabled) return;
    onSend?.(text);
    setText('');
  }
  return (
    <form className="ca1-composer" onSubmit={submit}>
      {context ? <div className="ca1-composer__ctx">{context}</div> : null}
      <div className="ca1-composer__row">
        <textarea
          className="ca1-composer__input"
          rows={2}
          value={text}
          disabled={disabled}
          placeholder={placeholder}
          aria-label="Polish request"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
        />
        <IconButton icon="send" label="Send request" type="submit" variant="primary" disabled={disabled} />
      </div>
    </form>
  );
}
