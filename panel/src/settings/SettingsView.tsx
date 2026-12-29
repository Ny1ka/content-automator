import { useState, type ReactNode } from 'react';
import type { Settings, SettingsPatch } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { FolderField } from '../app/FolderField';
import { fmtBytes, plainError } from '../app/format';
import { Badge, Banner, Button, PanelBar, type PanelBarProps, SegmentedControl, SettingRow, SettingsSection, Toggle } from '../ui';
import { MediaSection } from './MediaSection';
import { CheckPage, FineTunePage, IncludeSwitches, LearnedPage, StylePage, StylesPage } from './StylePages';
import { TwitchSection } from './TwitchSection';

export interface SettingsViewProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => Promise<void>;
  onBack: () => void;
  /** Videos picked to learn a style from: the chat does it, and says how it goes. */
  onLearn: (refs: string[]) => void;
  onShowJobs: () => void;
  /** What went wrong the last time something was saved. */
  problem?: string;
  bar: Pick<PanelBarProps, 'windowed' | 'onMinimize'>;
  /** Under the first page: the screens that haven't moved into the chat yet. */
  children?: ReactNode;
}

/** Where Settings is: a page, and for a style's own pages which one. The last is on show. */
type Page = { id: string; slug?: string };

const TITLES: Record<string, string> = {
  root: 'Settings',
  styles: 'Usual style',
  include: 'What edits include',
  folders: 'Folders',
  media: 'Memes and media',
  twitch: 'Twitch',
  resolve: 'DaVinci Resolve',
  look: 'Appearance',
  mac: 'This Mac',
  learned: 'What it learned',
  tune: 'Fine-tune',
  check: 'Last check',
};
const LOOKS: Record<Settings['appearance'], string> = { system: 'Same as this Mac', dark: 'Dark', light: 'Light' };

/** Settings as pages: nine rows first, each naming a thing and showing its value (design/system-v2, prototype). */
export function SettingsView({ settings, onSettings, onBack, onLearn, onShowJobs, problem, bar, children }: SettingsViewProps) {
  const [path, setPath] = useState<Page[]>([{ id: 'root' }]);
  const [name, setName] = useState('');
  const page = path[path.length - 1] ?? { id: 'root' };
  const go = (id: string, slug?: string) => setPath((p) => [...p, { id, slug }]);
  const back = () => (path.length > 1 ? setPath((p) => p.slice(0, -1)) : onBack());
  // a copy is opened from the style it's a copy of: deleting it goes back to the list, not there
  const toStyles = () => setPath((p) => p.slice(0, p.findIndex((x) => x.id === 'styles') + 1));
  const slug = page.slug ?? '';
  const pages: Record<string, () => ReactNode> = {
    root: () => (
      <>
        <Root settings={settings} onSettings={onSettings} go={go} />
        {children}
      </>
    ),
    styles: () => <StylesPage settings={settings} onSettings={onSettings} onOpen={(s) => go('style', s)} onLearn={onLearn} />,
    style: () => <StylePage key={slug} slug={slug} settings={settings} onSettings={onSettings} go={go} onName={setName} onGone={toStyles} />,
    learned: () => <LearnedPage slug={slug} />,
    tune: () => <FineTunePage slug={slug} />,
    check: () => <CheckPage slug={slug} />,
    include: () => <Include settings={settings} onSettings={onSettings} />,
    folders: () => <Folders settings={settings} onSettings={onSettings} />,
    media: () => <MediaSection settings={settings} onSettings={(p) => void onSettings(p)} onShowJobs={onShowJobs} />,
    twitch: () => <TwitchSection />,
    resolve: () => <Resolve settings={settings} onSettings={onSettings} />,
    look: () => <Look settings={settings} onSettings={onSettings} />,
    mac: () => <ThisMac settings={settings} onSettings={onSettings} onShowJobs={onShowJobs} />,
  };
  return (
    <>
      <PanelBar title={page.id === 'style' ? name || 'Style' : (TITLES[page.id] ?? 'Settings')} onBack={back} {...bar} />
      <div className="ca-app">
        <main className="ca-app__body" key={`${page.id}:${slug}`}>
          {problem ? (
            <Banner tone="danger" icon="alert" compact>
              {problem}
            </Banner>
          ) : null}
          {pages[page.id]?.()}
        </main>
      </div>
    </>
  );
}

type PageProps = Pick<SettingsViewProps, 'settings' | 'onSettings'>;

function Root({ settings, onSettings, go }: PageProps & { go: (id: string) => void }) {
  const styles = useRpc('presets.list', undefined, { onSettings: true });
  const twitch = useRpc('twitch.status');
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 5000 });
  const usual = settings.default_preset === 'none' ? 'No style' : (styles.data?.presets.find((p) => p.slug === settings.default_preset)?.name ?? '');
  const online = Object.values(settings.media_sources).filter(Boolean).length;
  return (
    <>
      <SettingsSection>
        <SettingRow label="Usual style" value={usual} onClick={() => go('styles')} />
        <SettingRow label="What edits include" onClick={() => go('include')} />
        <SettingRow label="Folders" value={settings.folders.vods} onClick={() => go('folders')} />
      </SettingsSection>
      <SettingsSection>
        <SettingRow label="Memes and media" value={online ? `My library and ${online} online` : 'My library'} onClick={() => go('media')} />
        <SettingRow label="Twitch" value={twitch.data ? (twitch.data.connected ? 'Connected' : 'Not connected') : ''} onClick={() => go('twitch')} />
        <SettingRow label="DaVinci Resolve" value={resolve.data ? RESOLVE[resolve.data.state] : ''} onClick={() => go('resolve')} />
      </SettingsSection>
      <SettingsSection>
        <SettingRow kind="toggle" label="Pause while I’m live" hint="While OBS is streaming or recording" checked={settings.pause_while_live} onChange={(v) => void onSettings({ pause_while_live: v })} />
        <SettingRow label="Appearance" value={LOOKS[settings.appearance]} onClick={() => go('look')} />
        <SettingRow label="This Mac" onClick={() => go('mac')} />
      </SettingsSection>
    </>
  );
}

const RESOLVE = { connected: 'Connected', offline: 'Closed', missing: 'Not installed' } as const;

function Include({ settings, onSettings }: PageProps) {
  return (
    <SettingsSection hint="You can still ask for more or less of any of these in the chat.">
      <IncludeSwitches settings={settings} onSettings={onSettings} />
    </SettingsSection>
  );
}

function Folders({ settings, onSettings }: PageProps) {
  const set = (k: keyof Settings['folders']) => (p: string) => void onSettings({ folders: { [k]: p } });
  return (
    <SettingsSection hint="With nothing attached, the editor looks through your recordings.">
      <FolderField id="f-vods" label="Recordings" hint="Where OBS saves your streams" value={settings.folders.vods} onChange={set('vods')} />
      <FolderField id="f-out" label="Finished edits" value={settings.folders.renders} onChange={set('renders')} />
      <FolderField id="f-lib" label="Media library" hint="Memes, reactions, images and sounds for your edits" value={settings.folders.library} onChange={set('library')} />
      <FolderField id="f-styles" label="Styles" hint="Your saved styles, one folder each" value={settings.folders.styles} onChange={set('styles')} />
    </SettingsSection>
  );
}

function Resolve({ settings, onSettings }: PageProps) {
  const status = useRpc('resolve.status', undefined, { intervalMs: 5000 });
  const state = status.data?.state;
  const open = state === 'connected';
  const note = open
    ? 'Close Resolve whenever you like. Edits keep going and are saved as videos.'
    : 'You don’t need Resolve open. Edits are saved as videos, and you can put one on a timeline later.';
  return (
    <>
      <SettingsSection>
        <SettingRow kind="text" label={status.data?.product?.replace('DaVinci ', '') ?? 'Resolve Studio'} value={state ? RESOLVE[state] : 'Checking'} />
      </SettingsSection>
      <SettingsSection hint={note}>
        {open ? (
          <SettingRow kind="toggle" label="Open edits in Resolve" hint="Off saves a video file instead" checked={settings.resolve.open_edits} onChange={(v) => void onSettings({ resolve: { open_edits: v } })} />
        ) : (
          <SettingRow
            kind="toggle"
            label="Build in Resolve anyway"
            hint="Runs it in the background. Slower, but you get a timeline"
            disabled={state === 'missing'}
            checked={settings.resolve.build_anyway}
            onChange={(v) => void onSettings({ resolve: { build_anyway: v } })}
          />
        )}
      </SettingsSection>
    </>
  );
}

function Look({ settings, onSettings }: PageProps) {
  return (
    <SettingsSection hint="Inside Resolve it always stays dark.">
      {(Object.keys(LOOKS) as Settings['appearance'][]).map((k) => (
        <SettingRow key={k} kind="pick" label={LOOKS[k]} checked={settings.appearance === k} onClick={() => void onSettings({ appearance: k })} />
      ))}
    </SettingsSection>
  );
}

const MODES = [
  { value: 'background', label: 'Background' },
  { value: 'balanced', label: 'Balanced' },
  { value: 'fast', label: 'Fast' },
];
const MODE_HINT: Record<string, string> = {
  background: 'One job at a time, as quietly as it can. Slower, and you won’t notice it.',
  balanced: 'One job at a time, behind whatever else you’re doing.',
  fast: 'Two jobs at once. Best when you’re not streaming or editing.',
};

function ThisMac({ settings, onSettings, onShowJobs }: PageProps & { onShowJobs: () => void }) {
  return (
    <>
      <Models settings={settings} onSettings={onSettings} onShowJobs={onShowJobs} />
      <SettingsSection title="Speed">
        <SegmentedControl label="Speed" options={MODES} value={settings.resource_mode} onChange={(v) => void onSettings({ resource_mode: v as Settings['resource_mode'] })} />
        <p className="caption ca-muted ca-app__note">{MODE_HINT[settings.resource_mode]}</p>
      </SettingsSection>
      <Storage />
    </>
  );
}

function Models({ settings, onSettings, onShowJobs }: PageProps & { onShowJobs: () => void }) {
  const { client } = useDaemon();
  const ai = useRpc('ai.status', undefined, { onEvents: true });
  const [error, setError] = useState<string>();
  const small = ai.data?.tier1;
  const big = ai.data?.tier2;
  const size = `${big?.size_gb ?? 2.4} GB`;
  let hint = `Not downloaded · ${size} · reads what’s on screen`;
  let control = (
    <Button
      size="sm"
      icon="download"
      onClick={async () => {
        try {
          await client.call('ai.installTier2');
          ai.reload();
        } catch (e) {
          setError(plainError(e instanceof Error ? e.message : String(e)));
        }
      }}
    >
      Download
    </Button>
  );
  if (big?.available) {
    hint = `Downloaded · ${size} · reads what’s on screen`;
    control = <Toggle checked={settings.ai.tier2} onChange={(v) => void onSettings({ ai: { tier2: v } })} />;
  } else if (big?.install_job) {
    hint = `Downloading ${size}`;
    control = (
      <Button size="sm" variant="ghost" onClick={onShowJobs}>
        Show job
      </Button>
    );
  }
  return (
    <SettingsSection title="AI models" hint="These run on this Mac. What they read and hear isn’t sent anywhere.">
      <SettingRow
        label="Apple’s model"
        hint={small ? (small.available ? 'Comes with this Mac' : 'This Mac needs Apple Intelligence for it') : 'Checking'}
        control={<Toggle checked={!!small?.available && settings.ai.tier1} disabled={!small?.available} onChange={(v) => void onSettings({ ai: { tier1: v } })} />}
      />
      <SettingRow label="Qwen3.5 2B" hint={hint} control={control} />
      <SettingRow label="Use a cloud model" hint="Not available yet. It will need your own key" control={<Badge>Off</Badge>} />
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
    </SettingsSection>
  );
}

function Storage() {
  const { client } = useDaemon();
  const st = useRpc('storage.get');
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: 'danger' | 'signal'; text: string }>();
  const total = st.data?.clearable_bytes ?? 0;
  async function clear() {
    setBusy(true);
    try {
      const r = await client.call('storage.clear');
      st.set(r);
      setNote({ tone: 'signal', text: `Cleared ${fmtBytes(r.freed_bytes)}.` });
    } catch (e) {
      setNote({ tone: 'danger', text: `Couldn’t clear: ${plainError(e instanceof Error ? e.message : String(e))}.` });
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }
  return (
    <SettingsSection title="Storage" hint="Clearing doesn’t touch your recordings, finished edits, models or Resolve projects.">
      <SettingRow kind="button" label="Saved readings of your streams" hint={total ? fmtBytes(total) : 'Nothing saved'} action="Clear" disabled={!total || confirming} onClick={() => setConfirming(true)} />
      {confirming ? (
        <Banner
          tone="warn"
          icon="alert"
          title={`Clear ${fmtBytes(total)}?`}
          action={
            <div className="ca-actions">
              <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
                Keep
              </Button>
              <Button size="sm" variant="danger" loading={busy} onClick={() => void clear()}>
                {`Clear ${fmtBytes(total)}`}
              </Button>
            </div>
          }
        >
          Each stream has to be read again before you can search it or cut from it.
        </Banner>
      ) : null}
      {note ? (
        <Banner tone={note.tone} icon={note.tone === 'danger' ? 'alert' : 'check'} compact>
          {note.text}
        </Banner>
      ) : null}
    </SettingsSection>
  );
}
