import { useState } from 'react';
import type { Settings, SettingsPatch } from '../api/types';
import { FolderField } from '../app/FolderField';
import { useDaemon, useRpc } from '../app/daemon';
import { fmtBytes, plainError } from '../app/format';
import { Badge, Banner, Button, SegmentedControl, SettingRow, SettingsSection, Toggle } from '../ui';

const MODES = [
  { value: 'background', label: 'Background' },
  { value: 'balanced', label: 'Balanced' },
  { value: 'fast', label: 'Fast' },
];
const MODE_HINT: Record<string, string> = {
  background: 'Background priority on efficiency cores, one job at a time. Slower, and you won’t notice it.',
  balanced: 'Low priority, one job at a time. The default.',
  fast: 'Low priority, two jobs at once. Best when you’re not streaming or editing.',
};

export interface SettingsSheetProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => void;
  onShowJobs: () => void;
}

export function SettingsSheet({ settings, onSettings, onShowJobs }: SettingsSheetProps) {
  return (
    <>
      <AiModels settings={settings} onSettings={onSettings} onShowJobs={onShowJobs} />
      <SettingsSection title="Resources">
        <SegmentedControl label="Resource mode" options={MODES} value={settings.resource_mode} onChange={(v) => onSettings({ resource_mode: v as Settings['resource_mode'] })} />
        <p className="caption ca-muted" style={{ margin: 0 }}>
          {MODE_HINT[settings.resource_mode]}
        </p>
        <SettingRow
          label="Pause while I’m live"
          hint="Pauses jobs while OBS is streaming or recording"
          control={<Toggle checked={settings.pause_while_live} onChange={(v) => onSettings({ pause_while_live: v })} />}
        />
      </SettingsSection>
      <SettingsSection title="Folders">
        <FolderField id="f-vods" label="VODs" hint="Where OBS saves your recordings" value={settings.folders.vods} onChange={(p) => onSettings({ folders: { vods: p } })} />
        <FolderField id="f-lib" label="Media library" value={settings.folders.library} onChange={(p) => onSettings({ folders: { library: p } })} />
        <FolderField id="f-out" label="Renders" value={settings.folders.renders} onChange={(p) => onSettings({ folders: { renders: p } })} />
      </SettingsSection>
      <SettingsSection title="Twitch" hint="Reads chat replays, markers and viewer clips from your own channel. Read-only.">
        <SettingRow
          label="Not connected"
          hint="Coming in a later version. Clip detection works without it, with fewer signals."
          control={
            <Button size="sm" disabled>
              Connect Twitch
            </Button>
          }
        />
      </SettingsSection>
      <SettingsSection title="Media sources" hint="Off until you turn one on. Each file keeps its source and license with it. Used once media inserts arrive.">
        <SettingRow
          label="Wikimedia Commons"
          hint="Places and landmarks. Licenses vary per file; credits are saved."
          control={<Toggle checked={settings.media_sources.commons} onChange={(v) => onSettings({ media_sources: { commons: v } })} />}
        />
        <SettingRow
          label="Pexels"
          hint="Stock video and photos under the Pexels license. Needs your free API key."
          control={<Toggle checked={settings.media_sources.pexels} onChange={(v) => onSettings({ media_sources: { pexels: v } })} />}
        />
        <SettingRow
          label="Freesound"
          hint="Sound effects. Licenses vary; non-commercial sounds are skipped."
          control={<Toggle checked={settings.media_sources.freesound} onChange={(v) => onSettings({ media_sources: { freesound: v } })} />}
        />
      </SettingsSection>
      <SettingsSection title="Cloud key">
        <Banner tone="neutral" icon="info" compact>
          Never required. Everything works on this Mac without a key.
        </Banner>
        <SettingRow label="Use a cloud model" hint="Coming in a later version. Off." control={<Toggle checked={false} disabled />} />
      </SettingsSection>
      <StorageSection />
    </>
  );
}

function AiModels({ settings, onSettings, onShowJobs }: SettingsSheetProps) {
  const { client } = useDaemon();
  const ai = useRpc('ai.status', undefined, { onEvents: true });
  const [error, setError] = useState<string>();
  const t1 = ai.data?.tier1;
  const t2 = ai.data?.tier2;
  const size = `${t2?.size_gb ?? 2.4} GB`;
  let t2hint = `Not downloaded · ${size} · reads frames and screenshots`;
  let t2control = (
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
  if (t2?.available) {
    t2hint = `Downloaded · ${size} · reads frames and screenshots`;
    t2control = <Toggle checked={settings.ai.tier2} onChange={(v) => onSettings({ ai: { tier2: v } })} />;
  } else if (t2?.install_job) {
    t2hint = `Downloading ${size}`;
    t2control = (
      <Button size="sm" variant="ghost" onClick={onShowJobs}>
        Show job
      </Button>
    );
  }
  return (
    <SettingsSection title="AI models" hint="The editor tries these in order and moves down the list when one can’t do a task. Everything here runs on this Mac.">
      <SettingRow num="1" label="Rules" hint="Silence, loudness and layout rules" control={<Badge>Always on</Badge>} />
      <SettingRow
        num="2"
        label="Apple on-device model"
        hint={t1 ? (t1.available ? 'Available on this Mac' : 'Not available on this Mac (needs Apple Intelligence)') : 'Checking'}
        control={<Toggle checked={!!t1?.available && settings.ai.tier1} disabled={!t1?.available} onChange={(v) => onSettings({ ai: { tier1: v } })} />}
      />
      <SettingRow num="3" label="Qwen3.5 2B (local)" hint={t2hint} control={t2control} />
      <SettingRow num="4" label="Cloud model" hint="Off · set up under Cloud key" control={<Badge>Off</Badge>} />
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
    </SettingsSection>
  );
}

function StorageSection() {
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
    <SettingsSection title="Storage">
      {(st.data?.items ?? []).map((i) => (
        <SettingRow key={i.id} label={i.label} hint={i.detail} control={<span className="timecode">{fmtBytes(i.bytes)}</span>} />
      ))}
      {confirming ? (
        <>
          <Banner tone="warn" icon="alert" title={`Clear ${fmtBytes(total)}?`}>
            VOD indexes and saved answers are deleted. Index a VOD again to find clips in it.
          </Banner>
          <div className="ca-actions">
            <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
              Keep
            </Button>
            <Button size="sm" variant="danger" icon="trash" loading={busy} onClick={clear}>
              Clear
            </Button>
          </div>
        </>
      ) : (
        <div className="ca-row">
          <span className="caption ca-muted" style={{ flex: '1 1 12rem' }}>
            Clearing doesn’t touch your VODs, renders, models or Resolve projects.
          </span>
          <Button size="sm" icon="trash" disabled={total === 0} onClick={() => setConfirming(true)}>
            {`Clear ${fmtBytes(total)}`}
          </Button>
        </div>
      )}
      {note ? (
        <Banner tone={note.tone} icon={note.tone === 'danger' ? 'alert' : 'check'} compact>
          {note.text}
        </Banner>
      ) : null}
    </SettingsSection>
  );
}
