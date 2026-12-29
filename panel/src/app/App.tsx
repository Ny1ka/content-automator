import { useCallback, useEffect, useMemo, useState } from 'react';
import { discoverDaemon } from '../api/host';
import { RpcClient } from '../api/rpc';
import type { SettingsPatch } from '../api/types';
import { ChatPanel, type ChatView, type Drafts } from '../chat/ChatPanel';
import { ClipsScreen } from '../clips/ClipsScreen';
import { FirstRun } from '../firstrun/FirstRun';
import { JobsScreen } from '../jobs/JobsScreen';
import { EditScreen } from '../edit/EditScreen';
import { PolishScreen } from '../polish/PolishScreen';
import { PresetsScreen } from '../presets/PresetsScreen';
import { SettingsSheet } from '../settings/SettingsSheet';
import { Banner, Button, EmptyState, Tabs } from '../legacy';
import { PanelBar, SettingRow, SettingsSection } from '../ui';
import { DaemonProvider, useDaemon, useRpc } from './daemon';
import { plainError } from './format';
import { Panel, usePanel } from './Panel';
import { useMenuBarIcon } from './useMenuBarIcon';
import { useNotifications } from './useNotifications';
import './App.css';

const TABS = [
  { id: 'edit', label: 'New edit' },
  { id: 'jobs', label: 'Jobs' },
  { id: 'clips', label: 'Clips' },
  { id: 'presets', label: 'Presets' },
  { id: 'polish', label: 'Polish' },
];

/** The old screen a `#/window/<tab>` or `#/tabs/<tab>` route asks for, if it's a real one. */
export function windowTab(hash: string): string | null {
  const id = /^#\/(?:window|tabs)\/(\w+)/.exec(hash)?.[1];
  return id && TABS.some((t) => t.id === id) ? id : null;
}

export function App({ client }: { client?: RpcClient }) {
  const c = useMemo(() => client ?? new RpcClient(discoverDaemon), [client]);
  return (
    <DaemonProvider client={c}>
      <Framed />
    </DaemonProvider>
  );
}

function Framed() {
  const [minimized, setMinimized] = useState(false);
  const { tab, ready } = useMenuBarIcon(minimized);
  return (
    <Panel tab={tab} onMinimized={setMinimized}>
      <Shell ready={minimized ? ready : null} />
    </Panel>
  );
}

/** `ready`: the chat whose edit got ready while the panel was minimized. It opens on that. */
function Shell({ ready }: { ready: string | null }) {
  const { client, state } = useDaemon();
  const { windowed, minimized, onMinimize } = usePanel();
  const settings = useRpc('settings.get');
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 5000 });
  const [tab, setTab] = useState(() => windowTab(window.location.hash) ?? 'edit');
  const [view, setView] = useState<'chat' | 'settings' | 'tabs'>(() => (windowTab(window.location.hash) ? 'tabs' : 'chat'));
  const [chat, setChat] = useState<ChatView>({ at: 'home' });
  const [drafts, setDrafts] = useState<Drafts>({});
  const openChat = useCallback((id: string) => {
    setChat((c) => (c.at === 'chat' && c.id === id ? c : { at: 'chat', id, since: Date.now() / 1000 }));
    setView('chat');
  }, []);
  useEffect(() => {
    if (ready) openChat(ready);
  }, [ready, openChat]);
  useNotifications(openChat, view === 'chat' && chat.at === 'chat' && !minimized ? chat.id : null);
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
  const engineDown = state !== 'open' && !s;
  const lost = state !== 'open' && !!s;

  if (view === 'settings' && s) {
    return (
      <>
        <PanelBar title="Settings" onBack={() => setView('chat')} windowed={windowed} onMinimize={onMinimize} />
        <div className="ca-app">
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
          <SettingsSection title="Everything else">
            <p className="caption ca-muted ca-app__note">These are moving into the chat one by one. Until then they work here.</p>
            {TABS.map((t) => (
              <SettingRow
                key={t.id}
                label={t.label}
                control={
                  <Button
                    size="sm"
                    aria-label={`Open ${t.label}`}
                    onClick={() => {
                      setTab(t.id);
                      setView('tabs');
                    }}
                  >
                    Open
                  </Button>
                }
              />
            ))}
          </SettingsSection>
        </main>
        </div>
      </>
    );
  }

  const header = (
    <PanelBar
      title="Content Automator"
      windowed={windowed}
      onMinimize={onMinimize}
      onBack={view === 'tabs' && s?.first_run_done ? () => setView('settings') : undefined}
    />
  );

  if (engineDown) {
    return (
      <>
        {header}
        <div className="ca-app">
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
      </>
    );
  }

  if (s && !s.first_run_done) {
    return (
      <>
        {header}
        <div className="ca-app">
        <main className="ca-app__body">
          {saveError ? <ErrorBanner text={saveError} /> : null}
          <FirstRun settings={s} onSettings={onSettings} />
        </main>
        </div>
      </>
    );
  }

  if (view === 'chat' && s) {
    return (
      <ChatPanel settings={s} view={chat} onView={setChat} onSettings={() => setView('settings')} drafts={drafts} onDrafts={setDrafts} lost={lost} />
    );
  }

  if (!s) return header;

  return (
    <>
      {header}
      <div className="ca-app">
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
        {tab === 'polish' && s ? <PolishScreen resolveConnected={resolve.data?.state === 'connected'} /> : null}
      </main>
      </div>
    </>
  );
}

function ErrorBanner({ text }: { text: string }) {
  return (
    <Banner tone="danger" icon="alert" compact>
      {text}
    </Banner>
  );
}
