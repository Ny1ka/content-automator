import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { host } from '../api/host';
import { Button, Icon, Thumb, TextField } from '../ui';
import { cx } from '../ui/cx';
import { clock, rangeLabel } from './ranges';
import type { ChatRange } from './types';
import './PartPicker.css';

export interface PartPickerProps {
  duration: number;
  aspect: string;
  video?: string | null;
  thumbnail?: string | null;
  /** How many parts the next message has already. */
  added: number;
  onAdd: (r: ChatRange) => void;
  onClose: () => void;
}

const STEP = 0.1;
const LEAST = 0.5; // the shortest part

/** Pick a part of the edit: its video, and a bar with a start and an end handle (design/proposals/PartPicker.md). */
export function PartPicker({ duration, aspect, video, thumbnail, added, onAdd, onClose }: PartPickerProps) {
  const first = { in_s: 0, out_s: Math.min(duration, 3) };
  const [part, setPart] = useState<ChatRange>(first);
  const [note, setNote] = useState('');
  const [src, setSrc] = useState<string>();
  const [playing, setPlaying] = useState(false);
  const player = useRef<HTMLVideoElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLElement>(null);

  useEffect(() => {
    let gone = false;
    setSrc(undefined);
    if (video) void host()?.videoUrl?.(video).then((u) => gone || setSrc(u), () => undefined);
    return () => {
      gone = true;
    };
  }, [video]);
  useEffect(() => {
    box.current?.scrollIntoView?.({ block: 'nearest' });
    bar.current?.querySelector<HTMLElement>('[role="slider"]')?.focus({ preventScroll: true });
  }, []);

  const move = (end: 'in_s' | 'out_s', to: number) => {
    const at = Math.round(to * 10) / 10;
    const next =
      end === 'in_s' ? { ...part, in_s: Math.max(0, Math.min(at, part.out_s - LEAST)) } : { ...part, out_s: Math.min(duration, Math.max(at, part.in_s + LEAST)) };
    setPart(next);
    if (!player.current) return;
    player.current.pause();
    player.current.currentTime = next[end]; // the picture under the handle
  };
  const play = () => {
    const v = player.current!;
    if (!v.paused) return v.pause();
    v.currentTime = part.in_s;
    void v.play().catch(() => undefined); // moving a handle right away stops it, which isn't a problem
  };
  const drag = (end: 'in_s' | 'out_s') => (e: PointerEvent<HTMLDivElement>) => {
    if (e.type === 'pointerdown') {
      e.currentTarget.setPointerCapture?.(e.pointerId);
      e.currentTarget.focus();
    } else if (!e.buttons) return;
    const r = bar.current!.getBoundingClientRect();
    if (r.width) move(end, ((e.clientX - r.left) / r.width) * duration);
  };
  const keys = (end: 'in_s' | 'out_s') => (e: KeyboardEvent) => {
    const by = { ArrowLeft: -STEP, ArrowDown: -STEP, ArrowRight: STEP, ArrowUp: STEP, PageDown: -1, PageUp: 1 }[e.key];
    const to = e.key === 'Home' ? 0 : e.key === 'End' ? duration : by !== undefined ? part[end] + (e.shiftKey ? by * 10 : by) : null;
    if (to === null) return;
    e.preventDefault();
    move(end, to);
  };
  const handle = (end: 'in_s' | 'out_s') => (
    <div
      className="ca-part__handle"
      style={{ left: `${(part[end] / duration) * 100}%` }}
      role="slider"
      tabIndex={0}
      aria-label={end === 'in_s' ? 'Start' : 'End'}
      aria-valuemin={0}
      aria-valuemax={duration}
      aria-valuenow={part[end]}
      aria-valuetext={clock(part[end])}
      onPointerDown={drag(end)}
      onPointerMove={drag(end)}
      onKeyDown={keys(end)}
    />
  );
  const add = () => {
    const said = note.trim();
    onAdd(said ? { ...part, note: said } : part);
    if (!said) return onClose(); // the message says what to change
    setNote('');
  };
  const [w = 16, h = 9] = aspect.split('/').map(Number);
  return (
    <section ref={box} className={cx('ca-card', 'ca-part', w <= h && 'is-tall')} aria-label="Pick a part" onKeyDown={(e) => e.key === 'Escape' && onClose()}>
      <div className="ca-part__picture" style={{ aspectRatio: aspect }}>
        {src ? (
          <>
            <video
              ref={player}
              src={src}
              playsInline
              preload="auto"
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onTimeUpdate={(e) => !e.currentTarget.paused && e.currentTarget.currentTime >= part.out_s && e.currentTarget.pause()}
              onError={() => setSrc(undefined)}
            />
            <button type="button" className={cx('ca-thumb__play', playing && 'is-playing')} aria-label={playing ? 'Pause' : 'Play this part'} onClick={play}>
              <Icon name={playing ? 'pause' : 'play'} size={18} />
            </button>
          </>
        ) : (
          <Thumb src={thumbnail ?? undefined} aspect={aspect} />
        )}
      </div>
      <div className="ca-part__bar" ref={bar}>
        <span className="ca-part__range" style={{ left: `${(part.in_s / duration) * 100}%`, right: `${100 - (part.out_s / duration) * 100}%` }} />
        {handle('in_s')}
        {handle('out_s')}
      </div>
      <div className="ca-part__times ca-tc">
        <span>{rangeLabel(part)}</span>
        <span className="ca-muted">{clock(duration)}</span>
      </div>
      <TextField
        aria-label="What to change here"
        placeholder="What to change here"
        value={note}
        maxLength={300}
        onChange={(e) => setNote(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Enter' || e.nativeEvent.isComposing) return;
          e.preventDefault();
          add();
        }}
      />
      <footer className="ca-part__foot">
        <Button variant="ghost" size="sm" onClick={onClose}>
          {added ? 'Done' : 'Cancel'}
        </Button>
        <Button variant="primary" size="sm" onClick={add}>
          {note.trim() ? 'Add this part' : 'Use this part'}
        </Button>
      </footer>
    </section>
  );
}
