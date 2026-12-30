import { useRpc } from '../app/daemon';
import type { AiStatus, Settings, SettingsPatch } from '../api/types';
import { Badge, SettingRow, Toggle } from '../ui';
import { Download } from './Download';

/** The two models that can be downloaded, the same rows in first run and in Settings. */
export function SpeechModel({ ai, onChange }: { ai: AiStatus; onChange: () => void }) {
  if (!ai.speech) return null;
  return (
    <Download label="Speech to text" hint="Hears what’s said. Needed for every edit" size={`${ai.speech.size_gb ?? 1.5} GB`} here={ai.speech.available} kind="speech.install" method="ai.installSpeech" onChange={onChange}>
      <Badge tone="signal" icon="check">
        On
      </Badge>
    </Download>
  );
}

export function BigModel({ ai, settings, onSettings, onChange }: { ai: AiStatus; settings: Settings; onSettings: (patch: SettingsPatch) => Promise<void> | void; onChange: () => void }) {
  const m = ai.tier2;
  if (!m.available && m.supported === false) {
    return <SettingRow label={m.name} hint={`Needs a Mac with ${m.needs_gb ?? 24} GB of memory`} control={<Badge>Off</Badge>} />;
  }
  const finds = m.finds_parts === false ? 'Helps with loose wording' : 'Finds the part you describe';
  const hint = !m.available && m.using && m.using !== m.name ? `${finds}. Using ${m.using} for now` : finds;
  return (
    <Download label={m.name} hint={hint} size={`${m.size_gb ?? 6.8} GB`} here={m.available} kind="tier2.install" method="ai.installTier2" onChange={onChange}>
      <Toggle checked={settings.ai.tier2} onChange={(v) => void onSettings({ ai: { tier2: v } })} />
    </Download>
  );
}

export function useAi() {
  return useRpc('ai.status', undefined, { onEvents: true });
}
