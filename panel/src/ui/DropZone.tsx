import { useEffect, useRef, useState, type DragEvent, type ReactNode } from 'react';
import { host } from '../api/host';
import { cx } from './cx';
import { Icon, type IconName } from './Icon';
import './DropZone.css';

export interface DropZoneProps {
  icon: IconName;
  /** one line: "Drop your video here" */
  title: string;
  hint?: string;
  /** lower-case extensions without the dot: ['mp4', 'mov'] */
  accept: string[];
  multiple?: boolean;
  /** also take folders (a path whose name has no extension); the caller lists what's in them */
  folders?: boolean;
  onFiles: (paths: string[]) => void;
  /** the keyboard way in: a "Choose file" Button or a link field */
  action?: ReactNode;
  disabled?: boolean;
  className?: string;
}

const ext = (p: string) => p.split('.').pop()?.toLowerCase() ?? '';
const looksLikeFolder = (p: string) => !(p.replace(/\/+$/, '').split('/').pop() ?? '').includes('.');

/**
 * Drop files or use the action (design/proposals/DropZone.md). In Resolve's plugin the page gets HTML drop
 * events and asks the host for each file's path; in the menu-bar app the window reports drops with a
 * position, and the zone under it takes them. The zone itself is not a focus stop: its action is.
 */
export function DropZone({ icon, title, hint, accept, multiple, folders, onFiles, action, disabled, className }: DropZoneProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string>();
  const take = useRef<(paths: string[]) => void>(() => {});

  take.current = (paths: string[]) => {
    setOver(false);
    if (disabled) return;
    const known = paths.filter((p) => p);
    if (!known.length) {
      setProblem('Dropping doesn’t work here: use the button instead.');
      return;
    }
    const ok = known.filter((p) => accept.includes(ext(p)) || (folders && looksLikeFolder(p)));
    if (!ok.length) {
      setProblem(`Only ${accept.slice(0, 4).join(', ')}${accept.length > 4 ? '…' : ''} files.`);
      return;
    }
    setProblem(ok.length < known.length ? `Skipped ${known.length - ok.length} file(s) that aren’t ${accept[0]} or similar.` : undefined);
    onFiles(multiple ? ok : ok.slice(0, 1));
  };

  useEffect(() => {
    const sub = host()?.onFileDrop;
    if (!sub) return;
    return sub((e) => {
      const el = ref.current;
      if (!el) return;
      const hit = document.elementFromPoint(e.x, e.y);
      const inside = !!hit && el.contains(hit);
      if (e.type === 'drop') {
        if (inside) take.current(e.paths);
        else setOver(false);
      } else setOver(e.type === 'over' && inside);
    });
  }, []);

  const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
  return (
    <div
      ref={ref}
      className={cx('ca-dropzone', over && 'is-over', disabled && 'is-disabled', className)}
      data-dropzone=""
      onDragOver={(e) => {
        if (!hasFiles(e) || disabled) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!ref.current?.contains(e.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        const h = host();
        take.current(Array.from(e.dataTransfer.files).map((f) => h?.pathForFile?.(f) ?? ''));
      }}
    >
      <Icon name={icon} size={20} className="ca-dropzone__icon" />
      <span className="body ca-dropzone__title">{over ? 'Drop to add' : title}</span>
      {hint ? <span className="caption ca-muted">{hint}</span> : null}
      {action ? <div className="ca-dropzone__action">{action}</div> : null}
      {problem ? (
        <span className="caption ca-dropzone__problem" role="status">
          {problem}
        </span>
      ) : null}
    </div>
  );
}
