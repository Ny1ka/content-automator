import { Icon } from './Icon';
import './Thumb.css';

export interface ThumbProps {
  src?: string;
  alt?: string;
  duration?: string;
  aspect?: string;
  play?: boolean;
  onPlay?: () => void;
}

export function Thumb({ src, alt, duration, aspect = '16 / 9', play, onPlay }: ThumbProps) {
  return (
    <div className="ca-thumb" style={{ aspectRatio: aspect }}>
      {src ? <img src={src} alt={alt ?? ''} className="ca-thumb__img" /> : <Icon name="film" size={18} />}
      {play ? (
        <button type="button" className="ca-thumb__play" aria-label="Play" onClick={onPlay}>
          <Icon name="play" size={18} />
        </button>
      ) : null}
      {duration ? <span className="ca-thumb__dur ca-tc">{duration}</span> : null}
    </div>
  );
}
