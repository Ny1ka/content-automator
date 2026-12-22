import { useCallback, useMemo, useState } from 'react';
import { discoverDaemon } from '../api/host';
import { RpcClient } from '../api/rpc';
import type { SettingsPatch } from '../api/types';
import { ClipsScreen } from '../clips/ClipsScreen';
import { FirstRun } from '../firstrun/FirstRun';
import { JobsScreen } from '../jobs/JobsScreen';
import { PresetsScreen } from '../presets/PresetsScreen';
import { SettingsSheet } from '../settings/SettingsSheet';
import { Banner, Button, EmptyState, IconButton, PanelHeader, Tabs, type Connection } from '../ui';
import { DaemonProvider, useDaemon, useRpc } from './daemon';
import { plainError } from './format';
import './App.css';

const TABS = [
  { id: 'jobs', label: 'Jobs' },
  { id: 'clips', label: 'Clips' },
  { id: 'presets', label: 'Presets' },
  { id: 'polish', label: 'Polish' },
];

const EMPTY: Record<string, { title: string; body: string }> = {
  polish: { title: 'Nothing to polish', body: 'Set In and Out points on a built timeline, then describe the change.' },
};

export function App({ client }: { client?: RpcClient }) {
  const c = useMemo(() => client ?? new RpcClient(discoverDaemon), [client]);
  return (
    <DaemonProvider client={c}>
      <Shell />
    </DaemonProvider>
  );
}

function Shell() {
  const { client, state } = useDaemon();
  const settings = useRpc('settings.get');
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 5000 });
  const [tab, setTab] = useState('jobs');
  const [view, setView] = useState<'tabs' | 'settings'>('tabs');
  const [saveError, setSaveError] = useState<string>();

  const onSettings = useCallback(
    async (patch: SettingsPatch) => {
      try {
        settings.set(await client.call('settings.set', patch));
        setSaveError(undefined);
      } catch (e) {
        setSaveError(`Couldn’t save that setting: ${plainError(e instanceof Error ? e.message : String(e))}`);
      }
    },
    [client, settings],
  );

  const s = settings.data;
  const connection: Connection = resolve.data?.state === 'connected' ? 'connected' : s?.headless ? 'headless' : 'offline';
  const engineDown = state !== 'open' && !s;
  const lost = state !== 'open' && !!s;

  if (view === 'settings' && s) {
    return (
      <div className="ca-app">
        <PanelHeader title="Settings" onBack={() => setView('tabs')} backLabel="Back to the panel" />
        <main className="ca-app__body">
          {saveError ? <ErrorBanner text={saveError} /> : null}
          <SettingsSheet
            settings={s}
            onSettings={onSettings}
            onShowJobs={() => {
              setTab('jobs');
              setView('tabs');
            }}
          />
        </main>
      </div>
    );
  }

  const header = (
    <PanelHeader
      connection={engineDown ? null : connection}
      actions={s?.first_run_done ? <IconButton icon="sliders" label="Settings" onClick={() => setView('settings')} /> : undefined}
    />
  );

  if (engineDown) {
    return (
      <div className="ca-app">
        {header}
        <main className="ca-app__body">
          <EmptyState
            title={state === 'connecting' ? 'Connecting to the engine' : 'Can’t reach the engine'}
            icon="alert"
            action={
              <Button icon="refresh" onClick={() => { client.stop(); client.start(); }}>
                Try again
              </Button>
            }
          >
            The Content Automator engine runs on this Mac. Start it in Terminal with “uv run python -m engine daemon start” in the ai-clipper folder. This panel reconnects by itself.
          </EmptyState>
        </main>
      </div>
    );
  }

  if (s && !s.first_run_done) {
    return (
      <div className="ca-app">
        {header}
        <main className="ca-app__body">
          {saveError ? <ErrorBanner text={saveError} /> : null}
          <FirstRun settings={s} onSettings={onSettings} />
        </main>
      </div>
    );
  }

  const empty = EMPTY[tab];
  return (
    <div className="ca-app">
      {header}
      <Tabs items={TABS} value={tab} onChange={setTab} />
      <main className="ca-app__body" role="tabpanel" aria-label={TABS.find((t) => t.id === tab)?.label}>
        {lost ? (
          <Banner tone="warn" icon="alert" compact>
            Lost the connection to the engine. Reconnecting…
          </Banner>
        ) : null}
        {saveError ? <ErrorBanner text={saveError} /> : null}
        {tab === 'jobs' && s ? <JobsScreen settings={s} onSettings={onSettings} onOpenClips={() => setTab('clips')} /> : null}
        {tab === 'clips' && s ? <ClipsScreen settings={s} onShowJobs={() => setTab('jobs')} /> : null}
        {tab === 'presets' && s ? <PresetsScreen settings={s} onSettings={onSettings} /> : null}
        {empty ? <EmptyState title={empty.title}>{empty.body}</EmptyState> : null}
      </main>
    </div>
  );
}

function ErrorBanner({ text }: { text: string }) {
  return (
    <Banner tone="danger" icon="alert" compact>
      {text}
    </Banner>
  );
}
