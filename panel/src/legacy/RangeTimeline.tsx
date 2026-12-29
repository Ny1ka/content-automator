import { cx } from '../ui/cx';
import type { ItemKind } from './Chip';
import './RangeTimeline.css';

export interface TimelineItem {
  id: string;
  start: number;
  end: number;
  label: string;
  kind?: ItemKind;
}

export interface TimelineLane {
  name: string;
  items: TimelineItem[];
}

export interface RangeTimelineProps {
  start: number;
  end: number;
  range?: [number, number];
  lanes: TimelineLane[];
  playhead?: number;
  selectedIds?: string[];
  onItemClick?: (id: string) => void;
  tickStep?: number;
  allowLocked?: boolean;
}

export function fmtMMSS(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

/** A read-mostly view of a timeline range: items outside the selected range are locked. */
export function RangeTimeline({
  start: a,
  end: b,
  range,
  lanes,
  playhead,
  selectedIds = [],
  onItemClick,
  tickStep = 5,
  allowLocked,
}: RangeTimelineProps) {
  const span = b - a;
  const at = (t: number) => `${((t - a) / span) * 100}%`;
  const len = (t0: number, t1: number) => `${((t1 - t0) / span) * 100}%`;
  const inRange = (it: TimelineItem) => !range || (it.end > range[0] && it.start < range[1]);
  const ticks: number[] = [];
  for (let t = Math.ceil(a / tickStep) * tickStep; t <= b; t += tickStep) {
    if (t - a > span * 0.04 && b - t > span * 0.06) ticks.push(t);
  }
  return (
    <div
      className="ca-tl"
      role="group"
      aria-label={range ? `Timeline, selected range ${fmtMMSS(range[0])} to ${fmtMMSS(range[1])}` : 'Timeline'}
    >
      <div className="ca-tl__ruler">
        <div className="ca-tl__gutter" />
        <div className="ca-tl__scale">
          {ticks.map((tk) => (
            <span key={tk} className="ca-tl__tick ca-tc" style={{ left: at(tk) }}>
              {fmtMMSS(tk)}
            </span>
          ))}
        </div>
      </div>
      <div className="ca-tl__body">
        {lanes.map((lane) => (
          <div key={lane.name} className="ca-tl__lane">
            <div className="ca-tl__name label">{lane.name}</div>
            <div className="ca-tl__track">
              {lane.items.map((it) => {
                const isSel = selectedIds.includes(it.id);
                const locked = !inRange(it);
                return (
                  <button
                    key={it.id}
                    type="button"
                    disabled={locked && !allowLocked}
                    className={cx('ca-tl__item', isSel && 'is-selected', locked && 'is-locked')}
                    style={{ left: at(it.start), width: len(it.start, it.end) }}
                    title={it.label + (locked ? ' (outside range, locked)' : '')}
                    aria-pressed={isSel}
                    onClick={onItemClick ? () => onItemClick(it.id) : undefined}
                  >
                    <span className="ca-truncate">{it.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
        <div className="ca-tl__overlay" aria-hidden>
          {range ? (
            <div className="ca-tl__range" style={{ left: at(range[0]), width: len(range[0], range[1]) }}>
              <span className="ca-tl__in" />
              <span className="ca-tl__out" />
            </div>
          ) : null}
          {playhead != null ? <div className="ca-tl__playhead" style={{ left: at(playhead) }} /> : null}
        </div>
      </div>
    </div>
  );
}
