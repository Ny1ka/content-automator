import type { ReactNode } from 'react';
import { cx } from './cx';
import { IconButton } from './IconButton';
import './PanelBar.css';

export interface PanelBarProps {
  title: string;
  onBack?: () => void;
  onSettings?: () => void;
  onNew?: () => void;
  onMinimize?: () => void;
  /** Free: leaves the space the Mac's own window buttons are drawn over. */
  windowed?: boolean;
  /** The title opens something (the edit's versions). */
  onTitle?: () => void;
  titleOpen?: boolean;
  children?: ReactNode;
}

export function PanelBar({ title, onBack, onSettings, onNew, onMinimize, windowed, onTitle, titleOpen, children }: PanelBarProps) {
  // The Mac app moves its window by this bar (data-tauri-drag-region); buttons inside still click.
  return (
    <header className="ca-bar" data-tauri-drag-region="">
      {windowed ? <span className="ca-lights" aria-hidden data-tauri-drag-region="" /> : null}
      {onBack ? <IconButton icon="back" label="Back" onClick={onBack} /> : null}
      <h2 className={cx('ca-bar__title', 'ca-truncate', onBack && 'has-back')} data-tauri-drag-region="">
        {onTitle ? (
          <button type="button" className="ca-bar__open ca-truncate" aria-expanded={!!titleOpen} title={title} onClick={onTitle}>
            {title}
          </button>
        ) : (
          title
        )}
      </h2>
      {children}
      {onSettings ? <IconButton icon="gear" label="Settings" onClick={onSettings} /> : null}
      {onNew ? <IconButton icon="edit" label="New edit" onClick={onNew} /> : null}
      {onMinimize ? <IconButton icon="minimize" label="Minimize to the edge" onClick={onMinimize} /> : null}
    </header>
  );
}
