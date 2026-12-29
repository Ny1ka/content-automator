import type { ReactNode } from 'react';
import { cx } from './cx';
import { Button } from './Button';
import { Icon } from './Icon';
import { Thumb } from './Thumb';
import './EditResult.css';

export interface EditResultProps {
  title: string;
  range: string;
  duration?: string;
  aspect?: string;
  thumbnail?: string;
  match?: string;
  openLabel?: string;
  /** Something else on screen has the main button (an open plan). */
  quiet?: boolean;
  enter?: boolean;
  opening?: boolean;
  onPlay?: () => void;
  onOpen?: () => void;
  onReveal?: () => void;
  /** Under the buttons: the player, when it's open. */
  children?: ReactNode;
}

export function EditResult(p: EditResultProps) {
  return (
    <article className={cx('ca-result', p.enter && 'is-entering')} aria-label={p.title}>
      <Thumb aspect={p.aspect ?? '9 / 16'} duration={p.duration} src={p.thumbnail} play={!!p.onPlay} onPlay={p.onPlay} />
      <div className="ca-result__body">
        <div className="title">{p.title}</div>
        <div className="caption ca-muted ca-tc">{p.range}</div>
        {p.match ? (
          <div className="caption ca-result__match">
            <Icon name="check" size={14} />
            {p.match}
          </div>
        ) : null}
        <div className="ca-result__actions">
          {p.onOpen ? (
            <Button variant={p.quiet ? 'secondary' : 'primary'} onClick={p.onOpen} loading={p.opening}>
              {p.openLabel ?? 'Open in Resolve'}
            </Button>
          ) : null}
          {p.onReveal ? <Button onClick={p.onReveal}>Show in Finder</Button> : null}
        </div>
      </div>
    </article>
  );
}
