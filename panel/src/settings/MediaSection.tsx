import { useState } from 'react';
import type { KeyedSource, Settings, SettingsPatch } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { plainError } from '../app/format';
import { Badge, Banner, Button, Field, SettingRow, SettingsSection, TextField, Toggle } from '../ui';

const FOLDER_NAMES: Record<string, string> = {
  memes: 'memes',
  reactions: 'reactions',
  images: 'images',
  clips: 'clips',
  sfx: 'sound effects',
  music: 'music',
  other: 'other',
};

const KEY_SITE: Record<KeyedSource, string> = {
  pexels: 'pexels.com/api',
  freesound: 'freesound.org/apiv2/apply',
};

export interface MediaSectionProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => void;
  onShowJobs: () => void;
}

/** The media library, the picture-search model and the opt-in online sources (ADR 0027, ADR 0028). */
export function MediaSection({ settings, onSettings, onShowJobs }: MediaSectionProps) {
  const { client } = useDaemon();
  const st = useRpc('media.status', undefined, { onEvents: true });
  const [error, setError] = useState<string>();
  const m = st.data;

  async function run(fn: () => Promise<unknown>) {
    setError(undefined);
    try {
      await fn();
      st.reload();
    } catch (e) {
      setError(plainError(e instanceof Error ? e.message : String(e)));
    }
  }

  const lib = m?.library;
  const parts = lib
    ? Object.entries(lib.by_folder)
        .filter(([, n]) => n > 0)
        .map(([k, n]) => `${n} ${FOLDER_NAMES[k] ?? k}`)
    : [];
  const libHint = !lib ? 'Checking' : lib.files === 0 ? 'Empty. Put memes, reactions and images in its folders.' : parts.join(' · ');

  let clipHint = 'Checking';
  let clipControl = <Badge>Checking</Badge>;
  if (m?.clip.installed) {
    clipHint = 'Downloaded · finds pictures by what’s in them, not only by name';
    clipControl = <Badge tone="signal" icon="check">On</Badge>;
  } else if (m?.clip.install_job) {
    clipHint = `Downloading ${m.clip.size_mb} MB`;
    clipControl = (
      <Button size="sm" variant="ghost" onClick={onShowJobs}>
        Show job
      </Button>
    );
  } else if (m) {
    clipHint = `Not downloaded · ${m.clip.size_mb} MB · without it, pictures are found by name and the text in them`;
    clipControl = (
      <Button size="sm" icon="download" onClick={() => run(() => client.call('media.installClip'))}>
        Download
      </Button>
    );
  }

  return (
    <SettingsSection title="Media" hint="What the editor can put over your footage. Your library comes first; online sources are off until you turn one on.">
      <SettingRow
        label={lib ? `Library: ${lib.files} ${lib.files === 1 ? 'file' : 'files'}` : 'Library'}
        hint={libHint}
        control={
          lib?.scan_job ? (
            <Button size="sm" variant="ghost" onClick={onShowJobs}>
              Show job
            </Button>
          ) : (
            <Button size="sm" icon="refresh" disabled={!lib} onClick={() => run(() => client.call('media.scan'))}>
              Rescan
            </Button>
          )
        }
      />
      <SettingRow label="Picture search" hint={clipHint} control={clipControl} />
      <SettingRow
        label="Wikimedia Commons"
        hint="The real picture, flag or map of a named place, person or thing. Credits are saved."
        control={<Toggle checked={settings.media_sources.commons} onChange={(v) => onSettings({ media_sources: { commons: v } })} />}
      />
      <KeyedSourceRow
        source="pexels"
        label="Pexels"
        hint="Stock photos and video under the Pexels license"
        on={settings.media_sources.pexels}
        hasKey={!!m?.keys.pexels}
        onToggle={(v) => onSettings({ media_sources: { pexels: v } })}
        run={run}
      />
      <KeyedSourceRow
        source="freesound"
        label="Freesound"
        hint="Sound effects. Non-commercial sounds are skipped."
        on={settings.media_sources.freesound}
        hasKey={!!m?.keys.freesound}
        onToggle={(v) => onSettings({ media_sources: { freesound: v } })}
        run={run}
      />
      <Banner tone="neutral" icon="info" compact>
        Only licenses that allow monetised videos are kept. Media from links you paste is yours to clear.
      </Banner>
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
    </SettingsSection>
  );
}

interface KeyedSourceRowProps {
  source: KeyedSource;
  label: string;
  hint: string;
  on: boolean;
  hasKey: boolean;
  onToggle: (v: boolean) => void;
  run: (fn: () => Promise<unknown>) => Promise<void>;
}

function KeyedSourceRow({ source, label, hint, on, hasKey, onToggle, run }: KeyedSourceRowProps) {
  const { client } = useDaemon();
  const [key, setKey] = useState('');
  const id = `key-${source}`;
  return (
    <>
      <SettingRow
        label={label}
        hint={on && !hasKey ? `${hint}. Needs your free key.` : on ? `${hint}. Key saved in the Keychain.` : hint}
        control={<Toggle checked={on} onChange={onToggle} />}
      />
      {on && !hasKey ? (
        <div className="ca-stack">
          <Field id={id} label={`${label} key`} hint={`Get a free key at ${KEY_SITE[source]}. It’s kept in the macOS Keychain.`}>
            <TextField id={id} type="password" mono spellCheck={false} autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
          </Field>
          <div className="ca-actions">
            <Button
              size="sm"
              disabled={!key.trim()}
              onClick={() =>
                run(async () => {
                  await client.call('media.setKey', { source, key: key.trim() });
                  setKey('');
                })
              }
            >
              Save key
            </Button>
          </div>
        </div>
      ) : null}
      {on && hasKey ? (
        <div className="ca-actions">
          <Button size="sm" variant="ghost" onClick={() => run(() => client.call('media.clearKey', { source }))}>
            {`Remove ${label} key`}
          </Button>
        </div>
      ) : null}
    </>
  );
}
