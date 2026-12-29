import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { host } from '../api/host';
import { useDaemon, useRpc } from '../app/daemon';
import { plainError } from '../app/format';
import { Button, ClipCard } from '../ui';
import { Player } from './Player';
import type { ClipCardData, ClipsPart } from './types';

export interface ClipsProps {
  part: ClipsPart;
  enter: boolean;
  /** Something newer has the main button. */
  quiet?: boolean;
  onAct: (action: string, args?: Record<string, unknown>) => void;
}

/** Moments to pick from: up and down move, space picks, enter builds. Each one plays from its picture. */
export function Clips({ part, enter, quiet, onAct }: ClipsProps) {
  const { client } = useDaemon();
  const connected = useRpc('resolve.status', undefined, { intervalMs: 5000 }).data?.state === 'connected';
  const list = useRef<HTMLDivElement>(null);
  const [ticked, setTicked] = useState<Record<string, boolean>>({}); // shown at once, until the engine says the same
  useEffect(() => setTicked({}), [part]);
  const [playing, setPlaying] = useState<{ key: string; video?: string }>();
  const [said, setSaid] = useState<{ key: string; text: string }>();
  const on = (c: ClipCardData) => ticked[c.key] ?? c.picked;
  const n = part.clips.filter(on).length;
  const h = host();

  const toggle = (c: ClipCardData) => {
    setTicked((t) => ({ ...t, [c.key]: !on(c) }));
    onAct('pick', { key: c.key, on: !on(c) });
  };
  const build = () => n > 0 && onAct('build');
  const play = async (c: ClipCardData) => {
    setSaid(undefined);
    if (playing?.key === c.key) return setPlaying(undefined);
    setPlaying(undefined);
    const which = { vod: c.vod, id: c.id };
    try {
      if (connected) {
        const at = await client.call('clips.preview', which);
        return setSaid({ key: c.key, text: `It’s on the timeline ${at.timeline} in Resolve. Press play there.` });
      }
      setPlaying({ key: c.key });
      const { path } = await client.call('clips.video', which);
      if (h?.videoUrl) return setPlaying((p) => (p?.key === c.key ? { key: c.key, video: path } : p));
      setPlaying(undefined);
      await h?.openPath?.(path);
    } catch (e) {
      setPlaying((p) => (p?.key === c.key ? undefined : p));
      setSaid({ key: c.key, text: `Couldn’t play it: ${plainError(e instanceof Error ? e.message : String(e))}` });
    }
  };
  const keys = (e: KeyboardEvent) => {
    const cards = [...(list.current?.querySelectorAll<HTMLElement>('.ca-clip__pick') ?? [])];
    const at = cards.indexOf(e.target as HTMLElement);
    if (at < 0) return; // on a picture, enter plays it
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') cards[at + (e.key === 'ArrowDown' ? 1 : -1)]?.focus();
    else if (e.key === 'Enter') build();
    else return;
    e.preventDefault();
  };

  const canPlay = connected || !!h?.videoUrl || !!h?.openPath;
  return (
    <div className="ca-chat__clips">
      <div ref={list} role="group" aria-label="Clips to pick from" onKeyDown={keys}>
        {part.clips.map((c) => (
          <div key={c.key}>
            <ClipCard
              enter={enter}
              title={c.title}
              why={c.made ? `Made. ${c.why}` : c.why}
              duration={c.duration}
              thumbnail={c.thumbnail ?? undefined}
              status={on(c) ? 'approved' : 'none'}
              onToggle={() => toggle(c)}
              onPlay={canPlay && !c.gone ? () => void play(c) : undefined}
            />
            {playing?.key === c.key && playing.video ? (
              <Player
                video={playing.video}
                title={c.title}
                aspect="16 / 9"
                onFail={() => {
                  setPlaying(undefined);
                  setSaid({ key: c.key, text: 'Couldn’t play it here.' });
                }}
              />
            ) : null}
            {playing?.key === c.key && !playing.video ? <Note text="Getting that part ready." /> : null}
            {said?.key === c.key ? <Note text={said.text} /> : null}
          </div>
        ))}
      </div>
      <div className="ca-chat__buttons">
        <Button variant={quiet ? 'secondary' : 'primary'} disabled={!n} onClick={build}>
          {n ? `Build ${n} short${n === 1 ? '' : 's'}` : 'Pick one to build'}
        </Button>
        {part.more ? <Button onClick={() => onAct('more')}>Show more</Button> : null}
      </div>
    </div>
  );
}

function Note({ text }: { text: string }) {
  return (
    <p className="caption ca-muted" role="status">
      {text}
    </p>
  );
}
