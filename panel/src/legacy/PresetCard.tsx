import { cx } from '../ui/cx';
import './PresetCard.css';

export type Aspect = '16:9' | '9:16' | '1:1' | '4:5';

function AspectGlyph({ aspect = '16:9' }: { aspect?: string }) {
  const [w = 16, h = 9] = aspect.split(':').map(Number);
  const max = 26;
  const [W, H] = w >= h ? [max, Math.round((max * h) / w)] : [Math.round((max * w) / h), max];
  return (
    <span className="ca-aspect" aria-hidden>
      <span className="ca-aspect__frame" style={{ width: `${W}px`, height: `${H}px` }} />
    </span>
  );
}

export interface PresetCardProps {
  name: string;
  aspect: Aspect;
  refs: number;
  learned?: string;
  score?: number;
  selected?: boolean;
  onClick?: () => void;
}

export function PresetCard({ name, aspect, refs, learned, score, selected, onClick }: PresetCardProps) {
  return (
    <button type="button" className={cx('ca-card', 'ca-preset', selected && 'is-selected')} aria-pressed={!!selected} onClick={onClick}>
      <AspectGlyph aspect={aspect} />
      <span className="ca-preset__text">
        <span className="heading ca-truncate">{name}</span>
        <span className="caption ca-muted ca-truncate">
          {`${aspect} · ${refs} reference${refs === 1 ? '' : 's'}${learned ? ` · ${learned}` : ''}`}
        </span>
      </span>
      {score != null ? (
        <span className="ca-preset__score">
          <span className="ca-tc">{score}</span>
          <span className="caption ca-faint">match</span>
        </span>
      ) : null}
    </button>
  );
}
