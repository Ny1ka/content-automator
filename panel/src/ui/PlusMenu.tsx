import { useLayoutEffect, useRef, useState } from 'react';
import { cx } from './cx';
import { AspectGlyph } from './AspectGlyph';
import { Icon, type IconName } from './Icon';
import { useMenu } from './useMenu';
import './PlusMenu.css';

export interface PlusMenuItem {
  id: string;
  label: string;
  icon?: IconName;
  aspect?: string;
  value?: string;
  checked?: boolean;
  items?: PlusMenuItem[];
}

export interface PlusMenuProps {
  items: PlusMenuItem[];
  onPick?: (id: string) => void;
  defaultOpen?: boolean;
}

export function PlusMenu({ items, onPick, defaultOpen }: PlusMenuProps) {
  const { open, setOpen, close, box, opener, onKeyDown } = useMenu<HTMLDivElement>(!!defaultOpen);
  const [sub, setSub] = useState<string | null>(null);
  const parent = items.find((o) => o.id === sub);
  // The row that had focus goes away with its page: move into the list, or back to the row that opened it.
  const from = useRef<string | null>(null);
  useLayoutEffect(() => {
    if (!open || sub === from.current) return;
    const target = sub ? '[role="menuitemradio"][aria-checked="true"], [role="menuitemradio"]' : `[data-item="${from.current}"]`;
    from.current = sub;
    box.current?.querySelector<HTMLElement>(target)?.focus();
  }, [open, sub, box]);
  const row = (o: PlusMenuItem, nested: boolean) => (
    <button
      key={o.id}
      type="button"
      data-item={o.id}
      role={nested ? 'menuitemradio' : 'menuitem'}
      aria-checked={nested ? !!o.checked : undefined}
      aria-haspopup={o.items ? 'menu' : undefined}
      className="ca-menu__item"
      onClick={() => {
        if (o.items) return setSub(o.id);
        onPick?.(o.id);
        setSub(null);
        close();
      }}
    >
      {o.aspect ? <AspectGlyph aspect={o.aspect} size={18} /> : <Icon name={o.icon ?? 'film'} size={18} />}
      <span className="ca-menu__label">{o.label}</span>
      {o.value ? <span className="ca-menu__value">{o.value}</span> : null}
      {o.items ? <Icon name="chevron-right" size={14} /> : o.checked ? <Icon name="check" size={16} /> : null}
    </button>
  );
  return (
    <div className="ca-plus" ref={box} onKeyDown={onKeyDown}>
      <button
        ref={opener}
        type="button"
        className={cx('ca-iconbtn', 'ca-iconbtn--md', 'ca-plus__btn', open && 'is-open')}
        aria-label="Add"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => {
          setSub(null);
          if (open) close();
          else setOpen(true);
        }}
      >
        <Icon name="plus" size={20} />
      </button>
      {open ? (
        <div className="ca-menu" role="menu" aria-label={parent ? parent.label : 'Add'}>
          <div key={parent?.id ?? 'root'} className={cx('ca-menu__page', parent && 'is-sub')}>
            {parent ? (
              <button type="button" role="menuitem" className="ca-menu__item ca-menu__back" onClick={() => setSub(null)}>
                <Icon name="back" size={18} />
                <span className="ca-menu__label">{parent.label}</span>
              </button>
            ) : null}
            {(parent?.items ?? items).map((o) => row(o, !!parent))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
