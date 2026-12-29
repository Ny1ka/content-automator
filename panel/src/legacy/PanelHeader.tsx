import type { ReactNode } from 'react';
import { Badge, type Tone } from '../ui/Badge';
import { IconButton } from '../ui/IconButton';
import './PanelHeader.css';

export type Connection = 'connected' | 'offline' | 'headless';

export interface PanelHeaderProps {
  title?: string;
  /** null when it isn't known (no engine to ask): the badge is hidden rather than guessed. */
  connection?: Connection | null;
  actions?: ReactNode;
  /** A sheet header (Settings): shows Back before the title and hides the connection badge. */
  onBack?: () => void;
  backLabel?: string;
}

const STATES: Record<Connection, [Tone, string]> = {
  connected: ['signal', 'Resolve connected'],
  offline: ['danger', 'Resolve not found'],
  headless: ['neutral', 'Headless'],
};

export function PanelHeader({ title = 'Content Automator', connection = 'connected', actions, onBack, backLabel = 'Back' }: PanelHeaderProps) {
  const state = connection ? STATES[connection] : null;
  return (
    <header className={onBack ? 'ca-header ca-header--sheet' : 'ca-header'}>
      {onBack ? <IconButton icon="chevron-left" label={backLabel} onClick={onBack} /> : null}
      <span className="ca-header__name">{title}</span>
      <span className="ca-spacer" />
      {onBack || !state ? null : (
        <Badge tone={state[0]} icon={state[0] === 'danger' ? 'alert' : undefined}>
          {state[1]}
        </Badge>
      )}
      {actions ?? null}
    </header>
  );
}
