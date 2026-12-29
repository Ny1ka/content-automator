import { useEffect, useRef, useState } from 'react';
import { Attachment, Button, ChatMessage, PlanPreview, TextField, WorkSteps } from '../ui';
import { Clips } from './Clips';
import { rangeLabel } from './ranges';
import { Result } from './Result';
import type { ChatAction, ChatMessageData, ChatPart, ChatSummary, PlanPart, ResultPart, TextPart } from './types';

export interface MessageProps {
  m: ChatMessageData;
  /** Nothing has been said after it: its question can still be answered, its suggestions still fit. */
  last: boolean;
  /** It arrived while the chat was open, so it comes in word by word. History never moves. */
  fresh: boolean;
  /** A plan is waiting: its Apply is the main button, not a result's. */
  planning?: boolean;
  /** The newest thing is a list of clips: building them is the main button. */
  choosing?: boolean;
  /** The edit the chat is on. Only its card has a main button. */
  current?: ChatSummary['current'];
  onSay: (text: string) => void;
  onAct: (message: string, action: string, args?: Record<string, unknown>) => void;
}

/** Longer than any reply takes to come in. */
const COMING_IN_MS = 4000;

/** True for a moment, then never again: hiding and showing the panel must not play a reply twice. */
function useOnce(on: boolean): boolean {
  const [now, setNow] = useState(on);
  useEffect(() => {
    if (!now) return;
    const t = setTimeout(() => setNow(false), COMING_IN_MS);
    return () => clearTimeout(t);
  }, [now]);
  return now;
}

/** One message: its parts, top to bottom, exactly as the engine lists them. */
export function Message(p: MessageProps) {
  const fresh = useOnce(p.fresh);
  return (
    <>
      {p.m.parts.map((part, i) => (
        <Part key={i} {...p} part={part} fresh={fresh} />
      ))}
    </>
  );
}

function Part({ m, part, last, fresh, planning, choosing, current, onSay, onAct }: MessageProps & { part: ChatPart }) {
  switch (part.type) {
    case 'text':
      return (
        <>
          <ChatMessage role={m.role} text={part.text} stream={fresh && m.role === 'editor'} enter={fresh && m.role === 'user'} />
          <Buttons part={part} last={last} onSay={onSay} onAct={(a, args) => onAct(m.id, a, args)} />
        </>
      );
    case 'files':
      return (
        <div className="ca-chat__files">
          {part.files.map((f, i) => (
            <Attachment key={i} name={f.name} meta={f.meta || undefined} icon={f.meta === 'Folder' ? 'folder' : 'film'} />
          ))}
        </div>
      );
    case 'work':
      return <WorkSteps {...part.view} />;
    case 'result':
      return part.view ? <Result part={part} view={part.view} enter={fresh} quiet={planning || choosing || !isOpen(part, current)} onRender={() => onAct(m.id, 'render', { job: part.job, deliverable: part.deliverable, version: part.version })} /> : <p className="ca-chat__gone">This edit’s files are gone.</p>;
    case 'plan':
      return <Plan part={part} enter={fresh} onAct={(a, args) => onAct(m.id, a, args)} />;
    case 'clips':
      return <Clips part={part} enter={fresh} quiet={!last || planning} onAct={(a, args) => onAct(m.id, a, args)} />;
    case 'range':
      return (
        <div className="ca-chat__files">
          {part.ranges.map((r, i) => (
            <Attachment key={i} name={rangeLabel(r)} meta={r.note ?? 'Part of the edit'} icon="flag" />
          ))}
        </div>
      );
    default:
      return null;
  }
}

const CLOSED = { discarded: 'Discarded. Nothing was changed.', expired: 'Out of date. Ask again and I’ll redo it.' };

function Plan({ part, enter, onAct }: { part: PlanPart; enter: boolean; onAct: (action: string, args?: Record<string, unknown>) => void }) {
  const { status } = part;
  if (status === 'discarded' || status === 'expired') return <PlanPreview ops={part.ops} version="" status="closed" note={CLOSED[status]} />;
  return (
    <PlanPreview
      enter={enter}
      ops={part.ops}
      version={`version ${part.n ?? ''}`}
      status={status === 'applied' ? 'applied' : 'open'}
      applying={status === 'applying'}
      onApply={() => onAct('apply')}
      // it was made once already: there's nothing to throw away, only to bring back
      onDiscard={status === 'undone' ? undefined : () => onAct('discard')}
      onUndo={part.undo ? () => onAct('undo') : undefined}
      // with one line left, Discard is the same thing
      onLeaveOut={status === 'open' && part.ops.length > 1 && part.ops.every((o) => o.ask !== undefined) ? (i) => onAct('leave_out', { ask: part.ops[i]!.ask, plan_id: part.plan_id }) : undefined}
    />
  );
}

/** This card is the edit, and the version of it, that the chat is on. */
export function isOpen(part: ResultPart, current: ChatSummary['current'] = null): boolean {
  return !!part.view?.current && (!current || (part.job === current.job && part.deliverable === current.deliverable));
}

/** Its last plan still needs an answer. */
export function planOpen(messages: ChatMessageData[]): boolean {
  return messages.some((m) => m.parts.some((p) => p.type === 'plan' && (p.status === 'open' || p.status === 'applying')));
}

function Buttons({ part, last, onSay, onAct }: { part: TextPart; last: boolean; onSay: (text: string) => void; onAct: (action: string, args?: Record<string, unknown>) => void }) {
  const [renaming, setRenaming] = useState<ChatAction>();
  const say = last ? [...(part.options ?? []), ...(part.suggest ?? [])] : [];
  // Trying again only makes sense for what just failed. A style's name can change any time.
  const actions = (part.actions ?? []).filter((a) => last || a.id === 'rename_style');
  if (renaming) {
    return (
      <Rename
        name={String(renaming.args?.name ?? '')}
        onSave={(name) => {
          onAct(renaming.id, { name });
          setRenaming(undefined);
        }}
        onCancel={() => setRenaming(undefined)}
      />
    );
  }
  if (!say.length && !actions.length) return null;
  return (
    <div className="ca-chat__buttons">
      {say.map((s) => (
        <Button key={s} size="sm" onClick={() => onSay(s)}>
          {s}
        </Button>
      ))}
      {actions.map((a) => (
        <Button key={a.id} size="sm" onClick={() => (a.id === 'rename_style' ? setRenaming(a) : onAct(a.id, a.args))}>
          {a.label}
        </Button>
      ))}
    </div>
  );
}

function Rename({ name, onSave, onCancel }: { name: string; onSave: (name: string) => void; onCancel: () => void }) {
  const [text, setText] = useState(name);
  const box = useRef<HTMLFormElement>(null);
  useEffect(() => box.current?.querySelector('input')?.select(), []);
  return (
    <form
      ref={box}
      className="ca-chat__rename"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) onSave(text.trim());
      }}
      onKeyDown={(e) => e.key === 'Escape' && onCancel()}
    >
      <TextField aria-label="Style name" value={text} maxLength={60} onChange={(e) => setText(e.target.value)} />
      <Button type="submit" size="sm" variant="primary" disabled={!text.trim()}>
        Save
      </Button>
      <Button size="sm" onClick={onCancel}>
        Cancel
      </Button>
    </form>
  );
}

/** The engine hasn't said anything back yet. */
export function unanswered(messages: ChatMessageData[]): boolean {
  return messages.at(-1)?.role === 'user';
}
