import { useEffect, useId, useRef, useState } from 'react';
import { host } from '../api/host';
import type { PresetDetail, PresetSummary, Settings, SettingsPatch, StylePatch } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, plainError } from '../app/format';
import {
  Badge,
  Banner,
  Button,
  EmptyState,
  Field,
  IconButton,
  PresetCard,
  SegmentedControl,
  SettingRow,
  Disclosure,
  SettingsSection,
  Slider,
  type SliderProps,
  TextField,
  Toggle,
} from '../legacy';
import { MAX_REFS, refLabel, shortDate } from './format';
import { LearnStyle } from './LearnStyle';
import { StyleCheck } from './StyleCheck';
import { refStatus } from './learned';
import './PresetsScreen.css';

const STARTS = [
  { value: 'shorts_9x16', label: '9:16' },
  { value: 'shorts_1x1', label: '1:1' },
  { value: 'longform_16x9', label: '16:9' },
];

const TRANSITIONS = [
  { value: 'cut', label: 'Cut' },
  { value: 'fade', label: 'Fade' },
  { value: 'dip', label: 'Dip' },
  { value: 'whip', label: 'Whip' },
];

export interface PresetsScreenProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => Promise<void>;
}

export function PresetsScreen({ settings, onSettings }: PresetsScreenProps) {
  const { client } = useDaemon();
  const list = useRpc('presets.list');
  const [sel, setSel] = useState<string>();
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const [notice, setNotice] = useState<{ tone: 'neutral' | 'danger'; text: string; path?: string }>();
  const presets = list.data?.presets ?? [];
  const selected = sel && presets.some((p) => p.slug === sel) ? sel : (presets.find((p) => p.slug === settings.default_preset) ?? presets[0])?.slug;

  async function act<T>(what: string, fn: () => Promise<T>): Promise<T | undefined> {
    try {
      const out = await fn();
      setNotice(undefined);
      return out;
    } catch (e) {
      setNotice({ tone: 'danger', text: `Couldn’t ${what}: ${plainError(e instanceof Error ? e.message : String(e))}` });
      return undefined;
    }
  }

  async function changed(slug?: string) {
    await list.reload();
    if (slug) setSel(slug);
  }

  if (list.error && !list.data) {
    return (
      <EmptyState title="Can’t load presets" icon="alert" action={<Button icon="refresh" onClick={() => void list.reload()}>Try again</Button>}>
        {plainError(list.error.message)}
      </EmptyState>
    );
  }

  return (
    <div className="ca-stack ca-presets">
      <div className="ca-section-head">
        <span className="heading">Presets</span>
        <span className="ca-spacer" />
        <Button size="sm" variant="ghost" icon="download" onClick={() => setImporting((v) => !v)} aria-expanded={importing}>
          Import
        </Button>
        <Button size="sm" icon="plus" onClick={() => setCreating((v) => !v)} aria-expanded={creating}>
          New preset
        </Button>
      </div>

      {notice ? (
        <Banner
          tone={notice.tone}
          icon={notice.tone === 'danger' ? 'alert' : 'check'}
          compact
          action={
            notice.path ? (
              <Button size="sm" onClick={() => void act('show it in Finder', () => client.call('files.reveal', { path: notice.path ?? '' }))}>
                Show in Finder
              </Button>
            ) : undefined
          }
        >
          {notice.text}
        </Banner>
      ) : null}

      {creating ? (
        <NewPreset
          base={selected && presets.find((p) => p.slug === selected)?.aspect === '16:9' ? 'longform_16x9' : 'shorts_9x16'}
          onCancel={() => setCreating(false)}
          onCreate={async (name, base) => {
            const made = await act('make the preset', () => client.call('presets.create', { name, base }));
            if (made) {
              setCreating(false);
              await changed(made.slug);
            }
            return !!made;
          }}
        />
      ) : null}

      {importing ? (
        <ImportPreset
          onCancel={() => setImporting(false)}
          onImport={async (path) => {
            const got = await act('import that preset', () => client.call('presets.import', { path }));
            if (got) {
              setImporting(false);
              await changed(got.slug);
              setNotice({ tone: 'neutral', text: `Imported “${got.name}”.` });
            }
          }}
        />
      ) : null}

      <ul className="ca-list ca-presets__list" aria-label="Presets">
        {presets.map((p) => (
          <li key={p.slug} className="ca-presets__item">
            <PresetCard
              name={p.name}
              aspect={p.aspect}
              refs={p.refs}
              learned={p.learned ? shortDate(p.learned) : p.builtin ? 'Built in' : undefined}
              score={p.score ?? undefined}
              selected={p.slug === selected}
              onClick={() => setSel(p.slug)}
            />
          </li>
        ))}
      </ul>

      {selected ? (
        <PresetDetailCard
          key={selected}
          slug={selected}
          isDefault={settings.default_preset === selected}
          onUseDefault={() => void onSettings({ default_preset: selected })}
          onChanged={changed}
          onNotice={setNotice}
          act={act}
        />
      ) : null}
    </div>
  );
}

function NewPreset({ base, onCreate, onCancel }: { base: string; onCreate: (name: string, base: string) => Promise<boolean>; onCancel: () => void }) {
  const [name, setName] = useState('');
  const [start, setStart] = useState(base);
  const [busy, setBusy] = useState(false);
  async function submit() {
    if (!name.trim()) return;
    setBusy(true);
    await onCreate(name.trim(), start);
    setBusy(false);
  }
  return (
    <form
      className="ca-card ca-cardpad ca-stack"
      aria-label="New preset"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <Field id="np-name" label="Name" hint="What you’ll call it, like “Funny short”">
        <TextField id="np-name" value={name} maxLength={60} autoFocus onChange={(e) => setName(e.target.value)} />
      </Field>
      <SettingRow label="Start from" hint="A built-in preset. Learn Style replaces its values with your references’." control={<SegmentedControl label="Start from" value={start} onChange={setStart} options={STARTS} />} />
      <div className="ca-actions">
        <Button variant="ghost" onClick={onCancel} type="button">
          Cancel
        </Button>
        <Button variant="primary" type="submit" disabled={!name.trim()} loading={busy}>
          Create preset
        </Button>
      </div>
    </form>
  );
}

function ImportPreset({ onImport, onCancel }: { onImport: (path: string) => Promise<void>; onCancel: () => void }) {
  const chooser = host()?.chooseFile;
  const [path, setPath] = useState('');
  return (
    <form
      className="ca-card ca-cardpad ca-stack"
      aria-label="Import a preset"
      onSubmit={(e) => {
        e.preventDefault();
        if (path.trim()) void onImport(path.trim());
      }}
    >
      <Field id="imp-path" label="Preset file" hint="A .zip exported from Content Automator">
        <div className="ca-row ca-folder">
          <TextField id="imp-path" mono value={path} placeholder="~/Downloads/funny_short.zip" onChange={(e) => setPath(e.target.value)} />
          {chooser ? (
            <Button
              size="sm"
              type="button"
              onClick={async () => {
                const p = await chooser();
                if (p) setPath(p);
              }}
            >
              Choose
            </Button>
          ) : null}
        </div>
      </Field>
      <div className="ca-actions">
        <Button variant="ghost" onClick={onCancel} type="button">
          Cancel
        </Button>
        <Button variant="primary" type="submit" disabled={!path.trim()}>
          Import preset
        </Button>
      </div>
    </form>
  );
}

type Act = <T>(what: string, fn: () => Promise<T>) => Promise<T | undefined>;

function PresetDetailCard({
  slug,
  isDefault,
  onUseDefault,
  onChanged,
  onNotice,
  act,
}: {
  slug: string;
  isDefault: boolean;
  onUseDefault: () => void;
  onChanged: (slug?: string) => Promise<void>;
  onNotice: (n: { tone: 'neutral' | 'danger'; text: string; path?: string } | undefined) => void;
  act: Act;
}) {
  const { client } = useDaemon();
  const got = useRpc('presets.get', { slug });
  const [p, setP] = useState<PresetDetail>();
  const [confirming, setConfirming] = useState(false);
  const pending = useRef<StylePatch>({});
  const timer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => {
    if (got.data) setP(got.data);
  }, [got.data]);
  useEffect(() => () => clearTimeout(timer.current), []);

  if (!p) {
    return got.error ? (
      <Banner tone="danger" icon="alert" compact>{`Couldn’t open that preset: ${plainError(got.error.message)}`}</Banner>
    ) : null;
  }
  const s = p.style;
  const ro = p.builtin;

  /** Show the change now; save it after the slider settles. */
  function set<K extends keyof StylePatch>(group: K, values: StylePatch[K]) {
    if (!p) return;
    setP({ ...p, style: { ...p.style, [group]: { ...(p.style[group as keyof typeof p.style] as object), ...(values as object) } } });
    const prev = (pending.current[group] ?? {}) as object;
    pending.current = { ...pending.current, [group]: { ...prev, ...(values as object) } };
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const patch = pending.current;
      pending.current = {};
      void act('save that change', () => client.call('presets.update', { slug, patch })).then((d) => {
        if (d) setP(d);
        else void got.reload();
      });
    }, 350);
  }

  async function learned() {
    await got.reload();
    await onChanged();
  }

  async function rename(name: string) {
    if (!p || name === p.name) return;
    const r = await act('rename the preset', () => client.call('presets.rename', { slug, name }));
    if (r) {
      setP({ ...p, name: r.name });
      await onChanged();
    }
  }

  return (
    <section className="ca-card ca-cardpad ca-stack ca-presets__detail" aria-label={`${p.name} preset`}>
      <div className="ca-section-head">
        <span className="title ca-truncate">{p.name}</span>
        <span className="ca-spacer" />
        {isDefault ? <Badge tone="signal">Default</Badge> : null}
      </div>
      {p.last_check ? <StyleCheck check={p.last_check} /> : null}
      {ro ? (
        <Banner tone="neutral" icon="lock" compact action={<DuplicateButton p={p} act={act} onChanged={onChanged} primary />}>
          Built-in presets can’t be changed. Duplicate it to make your own.
        </Banner>
      ) : null}

      <References p={p} ro={ro} act={act} onChange={async (d) => { setP(d); await onChanged(); }} />
      {ro ? null : <LearnStyle p={p} act={act} onLearned={learned} />}

      <fieldset className="ca-presets__values" disabled={ro} aria-label="Values">
      <SettingsSection title="What it does">
        <SettingRow label="Zoom on reactions" control={<Toggle checked={s.zoom.enabled} disabled={ro} onChange={(v) => set('zoom', { enabled: v })} />} />
        <SettingRow label="Captions" control={<Toggle checked={s.captions.enabled} disabled={ro} onChange={(v) => set('captions', { enabled: v })} />} />
        <SettingRow label="Sound effects" control={<Toggle checked={s.sfx.enabled} disabled={ro} onChange={(v) => set('sfx', { enabled: v })} />} />
        {s.inserts ? (
          <SettingRow
            label="Media inserts"
            hint={s.inserts.per_min ? `About ${round(s.inserts.per_min, 1)} a minute, from your library and the sources you turned on` : 'From your library and the sources you turned on'}
            control={<Toggle checked={s.inserts.enabled} disabled={ro} onChange={(v) => set('inserts', { enabled: v })} />}
          />
        ) : null}
        {s.music ? <SettingRow label="Music bed" hint="From your library’s music folder" control={<Toggle checked={s.music.enabled} disabled={ro} onChange={(v) => set('music', { enabled: v })} />} /> : null}
      </SettingsSection>

      <Disclosure title="Fine-tune" hint="Name, zoom size, caption look, pauses and loudness">
        {ro ? null : <NameField value={p.name} onCommit={rename} />}
        {s.zoom.enabled ? (
          <SettingsSection title="Zooms">
          <>
            <SliderRow label="Zoom" min={1.05} max={2} step={0.05} value={s.zoom.scale} format={(v) => `${v.toFixed(2)}×`} onChange={ro ? undefined : (v) => set('zoom', { scale: round(v, 2) })} />
            <SliderRow label="Most zooms per minute" min={1} max={20} step={1} value={s.zoom.max_per_min} onChange={ro ? undefined : (v) => set('zoom', { max_per_min: v })} />
            <SettingRow label="Motion" control={<SegmentedControl label="Zoom motion" value={s.zoom.style} onChange={ro ? undefined : (v) => set('zoom', { style: v as 'smooth' | 'punch' })} options={[{ value: 'smooth', label: 'Smooth' }, { value: 'punch', label: 'Punch' }]} />} />
          </>
          </SettingsSection>
        ) : null}
        {s.captions.enabled ? (
          <SettingsSection title="Captions">
          <>
            <SliderRow label="Words per card" min={1} max={8} step={1} value={s.captions.words_per_card} onChange={ro ? undefined : (v) => set('captions', { words_per_card: v })} />
            <SliderRow label="Height on screen" min={0.1} max={0.9} step={0.02} value={s.captions.position_y} format={(v) => `${Math.round(v * 100)}% down`} onChange={ro ? undefined : (v) => set('captions', { position_y: round(v, 2) })} />
            <SettingRow label="All caps" control={<Toggle checked={s.captions.uppercase} disabled={ro} onChange={(v) => set('captions', { uppercase: v })} />} />
            <SettingRow label="Pop in" control={<Toggle checked={s.captions.animation === 'pop'} disabled={ro} onChange={(v) => set('captions', { animation: v ? 'pop' : 'none' })} />} />
          </>
          </SettingsSection>
        ) : null}
        <SettingsSection title="Pacing and sound">
          <SliderRow label="Longest pause kept" min={0.2} max={3} step={0.1} value={s.pacing.max_dead_air_s} format={(v) => `${v.toFixed(1)} s`} onChange={ro ? undefined : (v) => set('pacing', { max_dead_air_s: round(v, 1) })} />
          <SettingRow label="Between parts" control={<SegmentedControl label="Transition between parts" value={s.transitions?.kind ?? 'cut'} onChange={ro ? undefined : (v) => set('transitions', { kind: v as 'cut', duration_s: v === 'cut' ? 0 : (s.transitions?.duration_s || 0.25) })} options={TRANSITIONS} />} />
          <SliderRow label="Loudness" min={-23} max={-9} step={1} value={s.audio.loudness_lufs} format={(v) => `${v} LUFS`} onChange={ro ? undefined : (v) => set('audio', { loudness_lufs: v })} />
        </SettingsSection>
      </Disclosure>
      </fieldset>

      <div className="ca-row ca-presets__actions">
        {isDefault || p.aspect === '16:9' ? null : (
          <Button size="sm" variant="ghost" icon="check" onClick={onUseDefault}>
            Use for new shorts
          </Button>
        )}
        {ro ? null : <DuplicateButton p={p} act={act} onChanged={onChanged} />}
        <Button
          size="sm"
          variant="ghost"
          onClick={async () => {
            const r = await act('export the preset', () => client.call('presets.export', { slug }));
            if (r) onNotice({ tone: 'neutral', text: `Exported ${basename(r.path)}.`, path: r.path });
          }}
        >
          Export
        </Button>
        {ro ? null : (
          <Button size="sm" variant="ghost" icon="trash" onClick={() => setConfirming(true)}>
            Delete
          </Button>
        )}
      </div>
      {confirming ? (
        <Banner
          tone="warn"
          icon="trash"
          title={`Delete “${p.name}”?`}
          action={
            <div className="ca-row">
              <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
                Keep it
              </Button>
              <Button
                size="sm"
                variant="danger"
                onClick={async () => {
                  const r = await act('delete the preset', () => client.call('presets.delete', { slug }));
                  setConfirming(false);
                  if (r) {
                    onNotice({ tone: 'neutral', text: `Deleted “${p.name}”. It’s in the Presets folder’s .trash if you need it back.` });
                    await onChanged();
                  }
                }}
              >
                Delete preset
              </Button>
            </div>
          }
        >
          {isDefault ? 'It’s your default, so new shorts go back to Vertical short.' : 'Edits already built with it stay as they are.'}
        </Banner>
      ) : null}
    </section>
  );
}

function DuplicateButton({ p, act, onChanged, primary }: { p: PresetSummary; act: Act; onChanged: (slug?: string) => Promise<void>; primary?: boolean }) {
  const { client } = useDaemon();
  return (
    <Button
      size="sm"
      variant={primary ? 'secondary' : 'ghost'}
      icon="layers"
      onClick={async () => {
        const d = await act('duplicate the preset', () => client.call('presets.duplicate', { slug: p.slug }));
        if (d) await onChanged(d.slug);
      }}
    >
      Duplicate
    </Button>
  );
}

function NameField({ value, onCommit }: { value: string; onCommit: (name: string) => Promise<void> }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const commit = () => {
    const v = draft.trim();
    if (!v) return setDraft(value);
    void onCommit(v);
  };
  return (
    <Field id="preset-name" label="Name">
      <TextField id="preset-name" value={draft} maxLength={60} onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()} />
    </Field>
  );
}

function References({ p, ro, act, onChange }: { p: PresetDetail; ro: boolean; act: Act; onChange: (d: PresetDetail) => Promise<void> }) {
  const { client } = useDaemon();
  const chooser = host()?.chooseFile;
  const [draft, setDraft] = useState('');
  const full = p.references.length >= MAX_REFS;
  async function add(value: string) {
    const d = await act('add that reference', () => client.call('presets.addRef', { slug: p.slug, value }));
    if (d) {
      setDraft('');
      await onChange(d);
    }
  }
  return (
    <SettingsSection title="References" hint="Videos in the style you want. Learn Style measures these.">
      {p.references.length ? (
        <ul className="ca-presets__refs" aria-label="References">
          {p.references.map((r) => (
            <li key={r.id} className="ca-row">
              <span className="ca-truncate body" title={r.value}>
                {refLabel(r)}
              </span>
              <span className="ca-spacer" />
              {ro ? null : <RefBadge r={r} />}
              {ro ? null : (
                <IconButton
                  icon="x"
                  size="sm"
                  label={`Remove ${refLabel(r)}`}
                  onClick={async () => {
                    const d = await act('remove that reference', () => client.call('presets.removeRef', { slug: p.slug, id: r.id }));
                    if (d) await onChange(d);
                  }}
                />
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="caption ca-muted">No references yet.</p>
      )}
      {ro ? null : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (draft.trim()) void add(draft.trim());
          }}
        >
          <Field id="ref" label="Add a reference" hint={full ? `All ${MAX_REFS} used. Remove one to add another.` : `${p.references.length} of ${MAX_REFS} used`}>
            <div className="ca-row ca-folder">
              <TextField id="ref" value={draft} disabled={full} placeholder="Paste a YouTube, TikTok or Instagram link" onChange={(e) => setDraft(e.target.value)} />
              {chooser ? (
                <Button
                  size="sm"
                  type="button"
                  disabled={full}
                  onClick={async () => {
                    const f = await chooser();
                    if (f) await add(f);
                  }}
                >
                  Choose file
                </Button>
              ) : (
                <Button size="sm" type="submit" disabled={full || !draft.trim()}>
                  Add
                </Button>
              )}
            </div>
          </Field>
        </form>
      )}
    </SettingsSection>
  );
}

function RefBadge({ r }: { r: PresetDetail['references'][number] }) {
  const { label, tone } = refStatus(r);
  return (
    <span title={r.error}>
      <Badge tone={tone}>{label}</Badge>
    </span>
  );
}

function SliderRow({ label, ...rest }: SliderProps & { label: string }) {
  const id = useId();
  return (
    <div className="ca-presets__slider">
      <label className="body" htmlFor={id}>
        {label}
      </label>
      <Slider id={id} label={label} {...rest} />
    </div>
  );
}

function round(v: number, places: number): number {
  const f = 10 ** places;
  return Math.round(v * f) / f;
}
