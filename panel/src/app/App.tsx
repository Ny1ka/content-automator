import { useCallback, useEffect, useMemo, useState } from 'react';
import { discoverDaemon } from '../api/host';
import { RpcClient } from '../api/rpc';
import type { SettingsPatch } from '../api/types';
import { ClipsScreen } from '../clips/ClipsScreen';
import { FirstRun } from '../firstrun/FirstRun';
import { JobsScreen } from '../jobs/JobsScreen';
import { EditScreen } from '../edit/EditScreen';
import { PolishScreen } from '../polish/PolishScreen';
import { PresetsScreen } from '../presets/PresetsScreen';
import { SettingsSheet } from '../settings/SettingsSheet';
import { Banner, Button, EmptyState, IconButton, PanelHeader, Tabs, type Connection } from '../legacy';
import { DaemonProvider, useDaemon, useRpc } from './daemon';
import { plainError } from './format';
import './App.css';

const TABS = [
  { id: 'edit', label: 'New edit' },
  { id: 'jobs', label: 'Jobs' },
  { id: 'clips', label: 'Clips' },
  { id: 'presets', label: 'Presets' },
  { id: 'polish', label: 'Polish' },
];

/** The tab a `#/window/<tab>` route asks for (the menu-bar app's "Review clips"), if it's a real tab. */
export function windowTab(hash: string): string | null {
  const id = /^#\/window\/(\w+)/.exec(hash)?.[1];
  return id && TABS.some((t) => t.id === id) ? id : null;
}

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
  const [tab, setTab] = useState(() => windowTab(window.location.hash) ?? 'edit');
  const [view, setView] = useState<'tabs' | 'settings'>('tabs');
  useEffect(() => {
    const onHash = () => {
      const t = windowTab(window.location.hash);
      if (t) {
        setTab(t);
        setView('tabs');
      }
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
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
        {tab === 'edit' && s ? <EditScreen settings={s} /> : null}
        {tab === 'jobs' && s ? <JobsScreen settings={s} onSettings={onSettings} onOpenClips={() => setTab('clips')} /> : null}
        {tab === 'clips' && s ? <ClipsScreen settings={s} onShowJobs={() => setTab('jobs')} /> : null}
        {tab === 'presets' && s ? <PresetsScreen settings={s} onSettings={onSettings} /> : null}
        {tab === 'polish' && s ? <PolishScreen resolveConnected={connection === 'connected'} /> : null}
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
