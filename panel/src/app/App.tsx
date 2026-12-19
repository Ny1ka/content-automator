import { useState } from 'react';
import { EmptyState, IconButton, PanelHeader, Tabs } from '../ui';
import './App.css';

const TABS = [
  { id: 'jobs', label: 'Jobs' },
  { id: 'clips', label: 'Clips' },
  { id: 'presets', label: 'Presets' },
  { id: 'polish', label: 'Polish' },
];

const EMPTY: Record<string, { title: string; body: string }> = {
  jobs: { title: 'No jobs yet', body: 'Index a VOD or build a short, and its progress shows up here.' },
  clips: { title: 'No clips detected', body: 'Run Detect clips on an indexed VOD to review moments here.' },
  presets: { title: 'No presets yet', body: 'Two presets come built in: 9:16 shorts and 1:1 shorts.' },
  polish: { title: 'Nothing to polish', body: 'Set In and Out points on a built timeline, then describe the change.' },
};

/** Panel shell (M2.3 placeholder). The Jobs screen, Settings and first-run land in M2.5. */
export function App() {
  const [tab, setTab] = useState('jobs');
  const empty = EMPTY[tab] ?? EMPTY.jobs!;
  return (
    <div className="ca-app">
      <PanelHeader connection="headless" actions={<IconButton icon="sliders" label="Settings" />} />
      <Tabs items={TABS} value={tab} onChange={setTab} />
      <main className="ca-app__body" role="tabpanel" aria-label={TABS.find((t) => t.id === tab)?.label}>
        <EmptyState title={empty.title}>{empty.body}</EmptyState>
      </main>
    </div>
  );
}
