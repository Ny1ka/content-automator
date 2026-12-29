import { useLayoutEffect, useRef, useState, type ClipboardEvent, type FormEvent } from 'react';
import { cx } from './cx';
import { Attachment, type AttachmentProps } from './Attachment';
import { Icon } from './Icon';
import { PlusMenu, type PlusMenuItem } from './PlusMenu';
import './Composer.css';

export interface ComposerProps {
  placeholder?: string;
  value?: string;
  defaultValue?: string;
  onChange?: (text: string) => void;
  onSend?: (text: string) => void;
  menu?: PlusMenuItem[];
  onMenu?: (id: string) => void;
  menuOpen?: boolean;
  attachments?: AttachmentProps[];
  onRemoveAttachment?: (index: number) => void;
  working?: boolean;
  onStop?: () => void;
  maxHeight?: number;
  /** At most this many characters (the engine's limit). */
  maxLength?: number;
  /** Text pasted into the box; return true if it was handled (a link that became an attachment). */
  onPasteText?: (text: string) => boolean;
  disabled?: boolean;
  label?: string;
}

const LINE = 20;

function SendButton({ working, ready, onStop }: { working?: boolean; ready: boolean; onStop?: () => void }) {
  // While it works, Stop is what the button does, until there's something typed to send.
  const stop = !!working && !ready;
  return (
    <button
      type={stop ? 'button' : 'submit'}
      className={cx('ca-send', stop ? 'is-working' : ready ? 'is-ready' : 'is-empty')}
      disabled={!stop && !ready}
      aria-label={stop ? 'Stop' : 'Send'}
      onClick={stop ? onStop : undefined}
    >
      <span className="ca-send__arrow" aria-hidden>
        <Icon name="send" size={18} />
      </span>
      <span className="ca-send__stop" aria-hidden>
        <Icon name="stop" size={18} />
      </span>
    </button>
  );
}

/** The one box, always at the bottom. Enter sends, Shift+Enter adds a line, and it grows upward as you type. */
export function Composer(p: ComposerProps) {
  const [internal, setInternal] = useState(p.defaultValue ?? '');
  const text = p.value !== undefined ? p.value : internal;
  const area = useRef<HTMLTextAreaElement>(null);
  const last = useRef(0);
  const max = p.maxHeight ?? 160;
  const files = p.attachments ?? [];
  const ready = !p.disabled && (!!text.trim() || files.length > 0);
  const set = (v: string) => {
    if (p.value === undefined) setInternal(v);
    p.onChange?.(v);
  };
  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.transition = 'none';
    el.style.height = '0px';
    const next = Math.min(Math.max(el.scrollHeight, LINE), max);
    el.style.overflowY = el.scrollHeight > max ? 'auto' : 'hidden';
    el.style.height = `${last.current || next}px`;
    void el.offsetHeight; // so the height animates from where it was
    el.style.transition = '';
    el.style.height = `${next}px`;
    last.current = next;
  }, [text, max]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    p.onSend?.(text.trim());
    set('');
  };
  return (
    <form className="ca-composer" onSubmit={submit}>
      {files.length ? (
        <div className="ca-composer__files">
          {files.map((f, i) => (
            <Attachment key={`${i}:${f.name}`} {...f} onRemove={p.onRemoveAttachment ? () => p.onRemoveAttachment?.(i) : undefined} />
          ))}
        </div>
      ) : null}
      <textarea
        ref={area}
        className="ca-composer__input"
        rows={1}
        value={text}
        maxLength={p.maxLength}
        placeholder={p.placeholder ?? 'Say what you want'}
        aria-label={p.label ?? 'Message the editor'}
        onChange={(e) => set(e.target.value)}
        onPaste={(e: ClipboardEvent) => {
          if (p.onPasteText?.(e.clipboardData.getData('text'))) e.preventDefault();
        }}
        onKeyDown={(e) => {
          // Enter that ends an input-method composition (Japanese, accents) must not send.
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
        }}
      />
      <div className="ca-composer__bar">
        <PlusMenu items={p.menu ?? []} onPick={p.onMenu} defaultOpen={p.menuOpen} />
        <span className="ca-spacer" />
        <SendButton working={p.working} ready={ready} onStop={p.onStop} />
      </div>
    </form>
  );
}
