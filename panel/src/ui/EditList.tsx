import './EditList.css';

export interface EditItem {
  id: string;
  label: string;
  when?: string;
  working?: boolean;
}

export interface EditListProps {
  items: EditItem[];
  limit?: number;
  /** How many there are altogether, when `items` holds only the newest. */
  total?: number;
  onPick?: (id: string) => void;
  onAll?: () => void;
}

export function EditList({ items, limit, total, onPick, onAll }: EditListProps) {
  const shown = limit ? items.slice(0, limit) : items;
  const all = total ?? items.length;
  if (!items.length) return null;
  return (
    <nav className="ca-edits" aria-label="Past edits">
      {shown.map((it) => (
        <button key={it.id} type="button" className="ca-edits__row" onClick={() => onPick?.(it.id)}>
          <span className="ca-truncate">{it.label}</span>
          {it.working ? <span className="ca-spinner" role="img" aria-label="Working" /> : <span className="ca-edits__when">{it.when}</span>}
        </button>
      ))}
      {limit && all > limit ? (
        <button type="button" className="ca-edits__row ca-edits__all" onClick={onAll}>
          {`View all (${all})`}
        </button>
      ) : null}
    </nav>
  );
}
