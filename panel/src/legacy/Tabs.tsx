import { useRef, useState, type KeyboardEvent } from 'react';
import { Icon, type IconName } from '../ui/Icon';
import './Tabs.css';

export interface TabItem {
  id: string;
  label: string;
  count?: number;
  icon?: IconName;
}

export interface TabsProps {
  items: TabItem[];
  value?: string;
  defaultValue?: string;
  onChange?: (id: string) => void;
  label?: string;
}

/** WAI-ARIA tabs: one tab stop, arrow keys / Home / End move and select. */
export function Tabs({ items, value, defaultValue, onChange, label = 'Sections' }: TabsProps) {
  const [internal, setInternal] = useState(defaultValue ?? items[0]?.id);
  const current = value !== undefined ? value : internal;
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  function pick(id: string) {
    if (value === undefined) setInternal(id);
    onChange?.(id);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const i = items.findIndex((it) => it.id === current);
    const last = items.length - 1;
    const next = { ArrowRight: i + 1 > last ? 0 : i + 1, ArrowLeft: i - 1 < 0 ? last : i - 1, Home: 0, End: last }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const it = items[next];
    if (!it) return;
    pick(it.id);
    refs.current[next]?.focus();
  }

  return (
    <div className="ca-tabs" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      {items.map((it, i) => {
        const selected = it.id === current;
        return (
          <button
            key={it.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            className="ca-tab"
            onClick={() => pick(it.id)}
          >
            {it.icon ? <Icon name={it.icon} size={14} /> : null}
            <span>{it.label}</span>
            {it.count != null ? <span className="ca-tab__count">{it.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
