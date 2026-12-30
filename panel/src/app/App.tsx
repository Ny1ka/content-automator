import { useCallback, useEffect, useMemo, useState } from 'react';
import { discoverDaemon } from '../api/host';
import { RpcClient } from '../api/rpc';
import type { Settings, SettingsPatch } from '../api/types';
import { ChatPanel, type ChatView, type Drafts } from '../chat/ChatPanel';
import { FirstRun } from '../firstrun/FirstRun';
import { SettingsView } from '../settings/SettingsView';
import { Button, PanelBar } from '../ui';
import { DaemonProvider, useDaemon, useRpc, type RpcResult } from './daemon';
import { plainError } from './format';
import { Panel, usePanel } from './Panel';
import { useMenuBarIcon } from './useMenuBarIcon';
import { useNotifications } from './useNotifications';
import './App.css';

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
  const settings = useRpc('settings.get', undefined, { onSettings: true });
  return (
    <Panel tab={tab} appearance={settings.data?.appearance} onMinimized={setMinimized}>
      <Shell ready={minimized ? ready : null} settings={settings} />
    </Panel>
  );
}

/** The chat, Settings, and what's shown before either can be. `ready`: the chat whose edit got ready while the
 *  panel was minimized. It opens on that. */
function Shell({ ready, settings }: { ready: string | null; settings: RpcResult<Settings> }) {
  const { client, state } = useDaemon();
  const { windowed, minimized, onMinimize } = usePanel();
  const [view, setView] = useState<'chat' | 'settings'>('chat');
  const [chat, setChat] = useState<ChatView>({ at: 'home' });
  const [drafts, setDrafts] = useState<Drafts>({});
  const [saveError, setSaveError] = useState<string>();
  const openChat = useCallback((id: string) => {
    setChat((c) => (c.at === 'chat' && c.id === id ? c : { at: 'chat', id, since: Date.now() / 1000 }));
    setView('chat');
  }, []);
  useEffect(() => {
    if (ready) openChat(ready);
  }, [ready, openChat]);
  useNotifications(openChat, view === 'chat' && chat.at === 'chat' && !minimized ? chat.id : null);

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

  /** Videos picked in Settings are a message like any other: the chat learns from them, and says how it goes. */
  const learn = useCallback(
    async (refs: string[]) => {
      try {
        const got = await client.call('chat.send', { thread: null, text: refs.length > 1 ? 'Learn a style from these videos' : 'Learn a style from this video', refs });
        setSaveError(undefined);
        openChat(got.thread.id);
      } catch (e) {
        setSaveError(`Couldn’t start learning: ${plainError(e instanceof Error ? e.message : String(e))}`);
      }
    },
    [client, openChat],
  );

  const s = settings.data;
  if (s && !s.first_run_done) {
    return (
      <>
        <PanelBar title="Content Automator" windowed={windowed} onMinimize={onMinimize} />
        <FirstRun settings={s} onSettings={onSettings} problem={saveError} />
      </>
    );
  }
  if (s && view === 'settings') {
    return (
      <SettingsView settings={s} onSettings={onSettings} onBack={() => setView('chat')} onLearn={learn} problem={saveError} bar={{ windowed, onMinimize }} />
    );
  }
  if (s) {
    return (
      <ChatPanel settings={s} view={chat} onView={setChat} onSettings={() => setView('settings')} drafts={drafts} onDrafts={setDrafts} lost={state !== 'open'} />
    );
  }
  return (
    <>
      <PanelBar title="Content Automator" windowed={windowed} onMinimize={onMinimize} />
      {state === 'open' ? null : <NoEngine connecting={state === 'connecting'} onRetry={() => { client.stop(); client.start(); }} />}
    </>
  );
}

function NoEngine({ connecting, onRetry }: { connecting: boolean; onRetry: () => void }) {
  return (
    <main className="ca-panel__view">
      <div className="ca-panel__empty">
        <div className="ca-stack ca-app__off">
          <h1 className="title">{connecting ? 'Starting up' : 'The editor isn’t running'}</h1>
          <p className="body ca-muted">
            {connecting ? 'This takes a few seconds.' : 'It runs in the background and starts with your Mac, and this panel connects as soon as it’s there. If it doesn’t come back, run “content-automator daemon start” in Terminal.'}
          </p>
          {connecting ? null : (
            <Button icon="refresh" onClick={onRetry}>
              Try again
            </Button>
          )}
        </div>
      </div>
    </main>
  );
}
