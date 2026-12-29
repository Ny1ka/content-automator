import { useEffect, useRef, useState } from 'react';
import { host } from '../api/host';
import { usePanel } from '../app/Panel';
import './Player.css';

export interface PlayerProps {
  video: string;
  title: string;
  /** "9 / 16" */
  aspect: string;
  /** It can't be played here. */
  onFail: () => void;
}

/** A finished edit, playing in the chat. It stops when the panel is out of sight, and when another one starts. */
export function Player({ video, title, aspect, onFail }: PlayerProps) {
  const { minimized } = usePanel();
  const [src, setSrc] = useState<string>();
  const player = useRef<HTMLVideoElement>(null);
  const failed = useRef(onFail);
  failed.current = onFail;
  const out = useRef(minimized);
  out.current = minimized;

  useEffect(() => {
    let gone = false;
    const url = host()?.videoUrl;
    if (!url) return failed.current();
    url(video).then((u) => gone || setSrc(u), () => gone || failed.current());
    return () => {
      gone = true;
    };
  }, [video]);
  useEffect(() => {
    if (src) player.current?.scrollIntoView?.({ block: 'nearest' });
  }, [src]);
  useEffect(() => {
    if (minimized) player.current?.pause();
    const away = () => document.hidden && player.current?.pause();
    document.addEventListener('visibilitychange', away);
    return () => document.removeEventListener('visibilitychange', away);
  }, [minimized]);

  if (!src) return null;
  return (
    <video
      ref={player}
      className="ca-player"
      style={{ aspectRatio: aspect }}
      src={src}
      aria-label={title}
      controls
      autoPlay={!minimized && !document.hidden}
      playsInline
      onPlay={(e) => {
        if (out.current || document.hidden) return e.currentTarget.pause(); // it was made while nobody was looking
        for (const v of document.querySelectorAll('video')) if (v !== e.currentTarget) v.pause();
      }}
      onError={() => failed.current()}
    />
  );
}
