import { cx } from './cx';
import { AspectGlyph } from './AspectGlyph';
import { Icon, type IconName } from './Icon';
import { useMenu } from './useMenu';
import './ContextStrip.css';
import './PlusMenu.css';

export interface StyleOption {
  id: string;
  label: string;
  aspect: string;
  checked?: boolean;
}

export interface ContextStripProps {
  source: string;
  icon?: IconName;
  range?: string;
  onClearRange?: () => void;
  styles?: StyleOption[];
  onStyle?: (id: string) => void;
}

/** What the next message will use: the footage on the left, the style on the right. */
export function ContextStrip({ source, icon = 'folder', range, onClearRange, styles = [], onStyle }: ContextStripProps) {
  const { open, setOpen, close, box, opener, onKeyDown } = useMenu<HTMLDivElement>();
  const current = styles.find((o) => o.checked);
  return (
    <div className="ca-strip" ref={box} onKeyDown={onKeyDown}>
      <span className={cx('ca-strip__source', range && 'is-range')}>
        <Icon name={range ? 'flag' : icon} size={16} />
        <span className="ca-truncate" title={range ?? source}>
          {range ?? source}
        </span>
        {range && onClearRange ? (
          <button type="button" className="ca-x" aria-label="Stop using the range" onClick={onClearRange}>
            <Icon name="x" size={12} />
          </button>
        ) : null}
      </span>
      {current ? (
        <button
          ref={opener}
          type="button"
          className={cx('ca-strip__style', open && 'is-open')}
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={`Style: ${current.label}`}
          onClick={() => (open ? close() : setOpen(true))}
        >
          <span className="ca-truncate">{current.label}</span>
          <Icon name="chevron-down" size={14} />
        </button>
      ) : null}
      {open ? (
        <div className="ca-menu is-right" role="menu" aria-label="Style">
          {styles.map((o) => (
            <button
              key={o.id}
              type="button"
              role="menuitemradio"
              aria-checked={!!o.checked}
              className="ca-menu__item"
              onClick={() => {
                onStyle?.(o.id);
                close();
              }}
            >
              {o.aspect ? <AspectGlyph aspect={o.aspect} size={16} /> : <Icon name="chat" size={16} />}
              <span className="ca-menu__label ca-truncate">{o.label}</span>
              {o.checked ? <Icon name="check" size={16} /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
