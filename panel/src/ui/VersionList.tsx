import { cx } from './cx';
import { Badge } from './Badge';
import { Button } from './Button';
import './VersionList.css';

export interface Version {
  id: string;
  note: string;
  time: string;
  current?: boolean;
}

export interface VersionListProps {
  versions: Version[];
  onRevert?: (id: string) => void;
}

export function VersionList({ versions, onRevert }: VersionListProps) {
  return (
    <ol className="ca-versions" aria-label="Versions">
      {versions.map((v) => (
        <li key={v.id} className={cx('ca-version', v.current && 'is-current')}>
          <span className="ca-version__id ca-tc caption">{v.id}</span>
          <span className="ca-version__note ca-truncate">{v.note}</span>
          <span className="caption ca-faint">{v.time}</span>
          {v.current ? (
            <Badge tone="signal">Current</Badge>
          ) : (
            <Button variant="ghost" size="sm" icon="undo" onClick={() => onRevert?.(v.id)}>
              Revert
            </Button>
          )}
        </li>
      ))}
    </ol>
  );
}
