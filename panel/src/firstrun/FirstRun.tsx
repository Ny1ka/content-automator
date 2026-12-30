import { useState, type ReactNode } from 'react';
import type { ResolveStatus, Settings, SettingsPatch } from '../api/types';
import { FolderField } from '../app/FolderField';
import { useRpc } from '../app/daemon';
import { useAi, BigModel, SpeechModel } from '../settings/models';
import { Banner, Button, ChatMessage, SettingRow, SettingsSection } from '../ui';

export interface FirstRunProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => Promise<void> | void;
  problem?: string;
}

const LAST = 3;
const STYLES = [
  { slug: 'none', name: 'No style', hint: 'Your words decide' },
  { slug: 'shorts_9x16', name: 'Vertical short', aspect: '9:16' },
  { slug: 'shorts_1x1', name: 'Square short', aspect: '1:1' },
] as const;

function aboutResolve(s: ResolveStatus | undefined): string {
  if (!s) return 'Looking for DaVinci Resolve.';
  if (s.state === 'connected') return `DaVinci Resolve is open${s.project ? `, on the project ${s.project}` : ''}. Edits can go straight onto a timeline there.`;
  const without = 'You don’t need it: edits are saved as videos, and can go onto a timeline later.';
  if (s.state === 'missing') return `DaVinci Resolve Studio isn’t on this Mac. ${without}`;
  return `I can’t reach DaVinci Resolve. ${without} To connect it, open Resolve Studio, and in Preferences, System, General, set External scripting to Local. I’ll notice when it’s there.`;
}

const folder = (path: string) => path.replace(/\/+$/, '').split('/').pop() || path;

/** Shown once: the first chat. Every step can be passed over, and so can all of them. */
export function FirstRun({ settings, onSettings, problem }: FirstRunProps) {
  const [step, setStep] = useState(0);
  const [style, setStyle] = useState<string>(settings.default_preset);
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 3000 });
  const vods = useRpc('folders.inspect', { path: settings.folders.vods });
  const ai = useAi();
  const found =
    !vods.data ? undefined
    : !vods.data.exists ? 'This folder doesn’t exist yet'
    : `${vods.data.videos} ${vods.data.videos === 1 ? 'recording' : 'recordings'} in it`;
  const finish = (patch: SettingsPatch = {}) => void onSettings({ ...patch, first_run_done: true });

  const steps: { say: string; after?: string; body?: ReactNode }[] = [
    { say: aboutResolve(resolve.data) },
    {
      say: 'Where are your recordings?',
      after: `I’ll look for your streams in ${folder(settings.folders.vods)}, and save edits in ${folder(settings.folders.renders)}.`,
      body: (
        <div className="ca-stack">
          <FolderField id="fr-vods" label="Recordings" hint={found} value={settings.folders.vods} onChange={(p) => onSettings({ folders: { vods: p } })} />
          <FolderField id="fr-out" label="Finished edits" value={settings.folders.renders} onChange={(p) => onSettings({ folders: { renders: p } })} />
          <FolderField id="fr-lib" label="Media library" hint="Memes, pictures and sounds for your edits" value={settings.folders.library} onChange={(p) => onSettings({ folders: { library: p } })} />
        </div>
      ),
    },
    {
      say: 'I work on this Mac, so I need a model to hear what you say. Get it now, or it comes with your first edit.',
      after: 'You can download models any time in Settings, under This Mac.',
      body: ai.data ? (
        <SettingsSection hint="They stay on this Mac, and never send your videos anywhere.">
          <SpeechModel ai={ai.data} onChange={ai.reload} />
          {ai.data.tier2.supported !== false || ai.data.tier2.available ? <BigModel ai={ai.data} settings={settings} onSettings={onSettings} onChange={ai.reload} /> : null}
        </SettingsSection>
      ) : null,
    },
    {
      say: 'Do you want edits to start from a style? What you write always comes first, and you can teach me your own style later from videos you like.',
      body: (
        <SettingsSection>
          {STYLES.map((s) => (
            <SettingRow
              key={s.slug}
              kind="pick"
              label={s.name}
              {...('aspect' in s ? { aspect: s.aspect } : { icon: 'chat' as const, hint: s.hint })}
              checked={style === s.slug}
              onClick={() => setStyle(s.slug)}
            />
          ))}
        </SettingsSection>
      ),
    },
  ];
  const now = steps[step]!;
  return (
    <>
      <main className="ca-panel__view">
        <div className="ca-panel__scroll" tabIndex={0} role="log" aria-label="Setting up">
          <div className="ca-panel__chat">
            <h1 className="ca-visually-hidden">Set up Content Automator</h1>
            <ChatMessage role="editor" text="Before your first edit, a few things to set up. You can skip any of them, and change them later in Settings." />
            {steps.slice(0, step).map((s, i) => (
              <ChatMessage key={i} role="editor" text={s.after ?? s.say} />
            ))}
            <ChatMessage key={`now-${step}`} role="editor" text={now.say} enter />
            {now.body}
          </div>
        </div>
      </main>
      <div className="ca-panel__dock">
        {problem ? (
          <div className="ca-panel__alert">
            <Banner tone="danger" icon="alert">
              {problem}
            </Banner>
          </div>
        ) : null}
        <div className="ca-row">
          <Button variant="ghost" onClick={() => finish()}>
            Skip setup
          </Button>
          <span className="ca-spacer" />
          {step ? (
            <Button onClick={() => setStep(step - 1)}>Back</Button>
          ) : null}
          <Button variant="primary" onClick={() => (step < LAST ? setStep(step + 1) : finish({ default_preset: style as Settings['default_preset'] }))}>
            {step < LAST ? 'Continue' : 'Start'}
          </Button>
        </div>
      </div>
    </>
  );
}
