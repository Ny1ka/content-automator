import { cx } from '../ui/cx';
import { Badge } from '../ui/Badge';
import { Icon, type IconName } from '../ui/Icon';
import { IconButton } from '../ui/IconButton';
import './ClipCard.css';

export interface ThumbProps {
  src?: string;
  alt?: string;
  duration?: string;
  aspect?: string;
}

export function Thumb({ src, alt, duration, aspect = '16 / 9' }: ThumbProps) {
  return (
    <div className="ca1-thumb" style={{ aspectRatio: aspect }}>
      {src ? <img src={src} alt={alt ?? ''} className="ca1-thumb__img" /> : <Icon name="film" size={18} />}
      {duration ? <span className="ca1-thumb__dur ca-tc">{duration}</span> : null}
    </div>
  );
}

export interface ClipSignal {
  icon: IconName;
  label: string;
}

export interface ClipCardProps {
  title: string;
  type: string;
  preset?: string;
  score?: string;
  start: string;
  end: string;
  duration?: string;
  thumbnail?: string;
  signals?: ClipSignal[];
  status?: 'approved' | 'rejected';
  selected?: boolean;
  onApprove?: () => void;
  onReject?: () => void;
}

export function ClipCard(p: ClipCardProps) {
  return (
    <article className={cx('ca-card', 'ca1-clip', p.selected && 'is-selected', p.status === 'rejected' && 'is-rejected')}>
      <Thumb duration={p.duration} src={p.thumbnail} />
      <div className="ca1-clip__body">
        <div className="ca1-clip__top">
          <Badge dot={false}>{p.type}</Badge>
          {p.preset ? <span className="caption ca-faint ca-truncate">{p.preset}</span> : null}
          {p.score != null ? (
            <span className="ca1-clip__score ca-tc caption" title="Detection score">
              {p.score}
            </span>
          ) : null}
        </div>
        <div className="heading ca1-clip__title">{p.title}</div>
        <div className="ca1-clip__range ca-tc caption">{`${p.start} → ${p.end}`}</div>
        {p.signals ? (
          <ul className="ca1-signals" aria-label="Why it was picked">
            {p.signals.map((s, i) => (
              <li key={i}>
                <Icon name={s.icon} size={12} />
                {s.label}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div className="ca1-clip__actions">
        <IconButton icon="check" label="Approve clip" size="sm" variant="secondary" active={p.status === 'approved'} onClick={p.onApprove} />
        <IconButton icon="x" label="Reject clip" size="sm" onClick={p.onReject} />
      </div>
    </article>
  );
}
