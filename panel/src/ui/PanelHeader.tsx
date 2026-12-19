import type { ReactNode } from 'react';
import { Badge, type Tone } from './Badge';
import './PanelHeader.css';

export type Connection = 'connected' | 'offline' | 'headless';

export interface PanelHeaderProps {
  title?: string;
  connection?: Connection;
  actions?: ReactNode;
}

const STATES: Record<Connection, [Tone, string]> = {
  connected: ['signal', 'Resolve connected'],
  offline: ['danger', 'Resolve not found'],
  headless: ['neutral', 'Headless'],
};

export function PanelHeader({ title = 'Content Automator', connection = 'connected', actions }: PanelHeaderProps) {
  const [tone, text] = STATES[connection];
  return (
    <header className="ca-header">
      <span className="ca-header__name">{title}</span>
      <span className="ca-spacer" />
      <Badge tone={tone} icon={tone === 'danger' ? 'alert' : undefined}>
        {text}
      </Badge>
      {actions ?? null}
    </header>
  );
}
