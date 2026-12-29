import { cx } from './cx';
import { Icon } from './Icon';
import { Thumb } from './Thumb';
import './ClipCard.css';

export interface ClipCardProps {
  title: string;
  why: string;
  duration?: string;
  thumbnail?: string;
  status?: 'approved' | 'none';
  enter?: boolean;
  onToggle?: () => void;
  /** Clicking the picture plays the moment (spec §8). Without it the picture is part of the card. */
  onPlay?: () => void;
}

/** One moment to pick. The whole card picks it; the picture plays it. */
export function ClipCard({ title, why, duration, thumbnail, status, enter, onToggle, onPlay }: ClipCardProps) {
  const on = status === 'approved';
  return (
    <div className={cx('ca-clip', on && 'is-approved', enter && 'is-entering')}>
      {onPlay ? (
        <button type="button" className="ca-clip__play" aria-label={duration ? `Play ${title}, ${duration}` : `Play ${title}`} onClick={onPlay}>
          <Thumb duration={duration} src={thumbnail} />
        </button>
      ) : (
        <Thumb duration={duration} src={thumbnail} />
      )}
      <button type="button" className="ca-clip__pick" aria-pressed={on} onClick={onToggle}>
        <span className="ca-clip__body">
          <span className="ca-clip__title">{title}</span>
          <span className="caption ca-muted">{why}</span>
        </span>
        <span className="ca-clip__tick" aria-hidden>
          <Icon name="check" size={14} />
        </span>
      </button>
    </div>
  );
}
