import { useEffect, useId, useRef, useState } from 'react';
import { host } from '../api/host';
import type { PresetDetail, Settings, SettingsPatch, StylePatch, StyleValues } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, plainError } from '../app/format';
import { metricRows } from '../presets/check';
import { MAX_REFS, refLabel, shortDate } from '../presets/format';
import { insertRules, learnedRows, refStatus, type LearnedRow } from '../presets/learned';
import { Badge, Banner, Button, Field, IconButton, MetricRow, Progress, SegmentedControl, SettingRow, SettingsSection, Slider, type SliderProps, TextField, Toggle } from '../ui';
import './StylePages.css';

type Save = (patch: SettingsPatch) => Promise<void>;
type Act = <T>(what: string, fn: () => Promise<T>) => Promise<T | undefined>;
type Part = 'captions' | 'zoom' | 'sfx' | 'inserts' | 'music';

const NONE = 'none';
const PLAIN_BASE = 'shorts_9x16'; // what an edit without a style starts from
const PICTURES_PER_MIN = 3; // styles/include.py
const PARTS: { part: Part; kind: keyof Settings['include']; label: string; hint?: string }[] = [
  { part: 'captions', kind: 'captions', label: 'Captions' },
  { part: 'zoom', kind: 'zooms', label: 'Zooms', hint: 'On reactions' },
  { part: 'sfx', kind: 'sounds', label: 'Sound effects' },
  { part: 'inserts', kind: 'pictures', label: 'Memes and pictures' },
  { part: 'music', kind: 'music', label: 'Music', hint: 'From your library' },
];

/** What went wrong, in words, next to what was pressed. */
function useAct(): [Act, string | undefined] {
  const [problem, setProblem] = useState<string>();
  const act: Act = async (what, fn) => {
    try {
      const out = await fn();
      setProblem(undefined);
      return out;
    } catch (e) {
      setProblem(`Couldn’t ${what}: ${plainError(e instanceof Error ? e.message : String(e)).replace(/preset/g, 'style')}`);
      return undefined;
    }
  };
  return [act, problem];
}

function Problem({ text }: { text?: string }) {
  return text ? (
    <Banner tone="danger" icon="alert" compact>
      {text}
    </Banner>
  ) : null;
}

const has = (s: StyleValues, part: Part) => !!s[part]?.enabled;
const turn = (s: StyleValues, part: Part, on: boolean): StylePatch =>
  part === 'inserts' && on && !s.inserts?.per_min ? { inserts: { enabled: true, per_min: PICTURES_PER_MIN } } : { [part]: { enabled: on } };

// ------------------------------------------------------------------ what edits include

/** The five switches. With a usual style of the user's own they're that style's; otherwise they're the settings that
 * every edit without one follows. */
export function IncludeSwitches({ settings, onSettings }: { settings: Settings; onSettings: Save }) {
  const { client } = useDaemon();
  const [act, problem] = useAct();
  const slug = settings.default_preset === NONE ? PLAIN_BASE : settings.default_preset;
  const got = useRpc('presets.get', { slug }, { onSettings: true });
  const p = got.data;
  if (!p) return got.error ? <Problem text={`Couldn’t read your usual style: ${plainError(got.error.message)}`} /> : null;
  return (
    <>
      {p.builtin ? null : <SettingRow kind="text" label="For your usual style" value={p.name} />}
      {PARTS.map(({ part, kind, label, hint }) => {
        const said = settings.include[kind];
        const on = p.builtin && said !== 'auto' ? said === 'on' : has(p.style, part);
        return (
          <SettingRow
            key={kind}
            kind="toggle"
            label={label}
            hint={hint}
            checked={on}
            onChange={(v) => {
              if (p.builtin) return void onSettings({ include: { [kind]: v ? 'on' : 'off' } });
              void act('save that', () => client.call('presets.update', { slug, patch: turn(p.style, part, v) })).then((d) => d && got.set(d));
            }}
          />
        );
      })}
      <Problem text={problem} />
    </>
  );
}

// ------------------------------------------------------------------ the list

const learnedFrom = (n: number) => (n ? `Learned from ${n} ${n === 1 ? 'video' : 'videos'}` : 'Made by you');

export interface StylesPageProps {
  settings: Settings;
  onSettings: Save;
  onOpen: (slug: string) => void;
  onLearn: (refs: string[]) => void;
}

export function StylesPage({ settings, onSettings, onOpen, onLearn }: StylesPageProps) {
  const { client } = useDaemon();
  const list = useRpc('presets.list', undefined, { onSettings: true });
  const [act, problem] = useAct();
  const [adding, setAdding] = useState<'learn' | 'import'>();
  const all = list.data?.presets ?? [];
  // the user's own first: the built-in ones are where people start, not where they stay
  const rows = [...all.filter((p) => !p.builtin), ...all.filter((p) => p.builtin)];
  const use = (slug: string) => void onSettings({ default_preset: slug });
  return (
    <>
      <SettingsSection hint="Every edit starts from this style unless you say otherwise.">
        <SettingRow kind="pick" icon="chat" label="No style" hint="Your words decide" checked={settings.default_preset === NONE} onClick={() => use(NONE)} />
        {rows.map((p) => (
          <SettingRow
            key={p.slug}
            kind="pick"
            aspect={p.aspect}
            label={p.name}
            hint={p.builtin ? 'Built in' : learnedFrom(p.refs)}
            checked={settings.default_preset === p.slug}
            onClick={() => use(p.slug)}
            onMore={() => onOpen(p.slug)}
            moreLabel={`Open ${p.name}`}
          />
        ))}
      </SettingsSection>
      <SettingsSection>
        <SettingRow kind="button" label="Learn a new style" hint="From one or two videos, or many clips by one creator" action="Add videos" onClick={() => setAdding((a) => (a === 'learn' ? undefined : 'learn'))} />
        {adding === 'learn' ? <Videos onDone={onLearn} /> : null}
        <SettingRow kind="button" label="Add a style from a file" hint="A .zip saved from Content Automator" action="Import" onClick={() => setAdding((a) => (a === 'import' ? undefined : 'import'))} />
        {adding === 'import' ? (
          <OneFile
            label="Style file"
            action="Import style"
            onDone={async (path) => {
              const made = await act('import that style', () => client.call('presets.import', { path }));
              if (!made) return;
              setAdding(undefined);
              list.reload();
              onOpen(made.slug);
            }}
          />
        ) : null}
        <Problem text={problem ?? (list.error ? `Couldn’t read your styles: ${plainError(list.error.message)}` : undefined)} />
      </SettingsSection>
    </>
  );
}

/** Videos to learn from: links pasted one at a time, or files. */
function Videos({ onDone }: { onDone: (refs: string[]) => void }) {
  const h = host();
  const [refs, setRefs] = useState<string[]>([]);
  const [draft, setDraft] = useState('');
  const every = [...refs, ...(draft.trim() ? [draft.trim()] : [])].filter((x, i, a) => a.indexOf(x) === i);
  const add = (more: string[]) => setRefs((r) => [...new Set([...r, ...more])].slice(0, MAX_REFS));
  const choose = h?.chooseFootage ?? (h?.chooseFile ? async () => [await h.chooseFile?.()].filter((x): x is string => !!x) : undefined);
  return (
    <form
      className="ca-stack"
      aria-label="Videos to learn from"
      onSubmit={(e) => {
        e.preventDefault();
        if (every.length) onDone(every);
      }}
    >
      {refs.map((r) => (
        <div key={r} className="ca-row">
          <span className="ca-truncate body">{refLabel({ kind: r.startsWith('http') ? 'link' : 'file', value: r })}</span>
          <span className="ca-spacer" />
          <IconButton icon="x" size="sm" label={`Remove ${refLabel({ kind: r.startsWith('http') ? 'link' : 'file', value: r })}`} onClick={() => setRefs((x) => x.filter((y) => y !== r))} />
        </div>
      ))}
      <Field id="learn-link" label="Paste a link" hint="YouTube, TikTok or Instagram. It’s downloaded to learn from.">
        <TextField id="learn-link" value={draft} autoFocus onChange={(e) => setDraft(e.target.value)} />
      </Field>
      <div className="ca-actions">
        {choose ? (
          <Button size="sm" onClick={async () => add(await choose())}>
            Choose files
          </Button>
        ) : null}
        <Button size="sm" variant="primary" type="submit" disabled={!every.length}>
          Learn the style
        </Button>
      </div>
    </form>
  );
}

function OneFile({ label, action, onDone }: { label: string; action: string; onDone: (path: string) => Promise<void> }) {
  const choose = host()?.chooseFile;
  const [path, setPath] = useState('');
  const id = useId();
  return (
    <form
      className="ca-stack"
      aria-label={label}
      onSubmit={(e) => {
        e.preventDefault();
        if (path.trim()) void onDone(path.trim());
      }}
    >
      <Field id={id} label={label}>
        <TextField id={id} mono autoFocus value={path} onChange={(e) => setPath(e.target.value)} />
      </Field>
      <div className="ca-actions">
        {choose ? (
          <Button size="sm" onClick={async () => setPath((await choose()) ?? path)}>
            Choose
          </Button>
        ) : null}
        <Button size="sm" variant="primary" type="submit" disabled={!path.trim()}>
          {action}
        </Button>
      </div>
    </form>
  );
}

// ------------------------------------------------------------------ one style

export interface StylePageProps {
  slug: string;
  settings: Settings;
  onSettings: Save;
  go: (id: string, slug?: string) => void;
  /** its name, for the bar */
  onName: (name: string) => void;
  onGone: () => void;
}

export function StylePage({ slug, settings, onSettings, go, onName, onGone }: StylePageProps) {
  const { client } = useDaemon();
  const got = useRpc('presets.get', { slug }, { onSettings: true });
  const [act, problem] = useAct();
  const [open, setOpen] = useState<'rename' | 'delete'>();
  const [note, setNote] = useState<{ text: string; path: string }>();
  const p = got.data;
  useEffect(() => {
    if (p) onName(p.name);
  }, [p, onName]);
  if (!p) return got.error ? <Problem text={`Couldn’t open that style: ${plainError(got.error.message)}`} /> : null;
  const usual = settings.default_preset === slug;
  const save = (patch: StylePatch) => void act('save that', () => client.call('presets.update', { slug, patch })).then((d) => d && got.set(d));

  async function copy() {
    const made = await act('copy it', () => client.call('presets.duplicate', { slug }));
    if (made) go('style', made.slug);
  }

  return (
    <>
      <SettingsSection>
        <SettingRow kind="toggle" label="Usual style" hint="New edits start from it" checked={usual} onChange={(v) => void onSettings({ default_preset: v ? slug : NONE })} />
      </SettingsSection>
      <SettingsSection title="What it includes">
        {PARTS.map(({ part, label, hint }) =>
          p.builtin ? (
            <SettingRow key={part} kind="text" label={label} value={has(p.style, part) ? 'On' : 'Off'} />
          ) : (
            <SettingRow key={part} kind="toggle" label={label} hint={hint} checked={has(p.style, part)} onChange={(v) => save(turn(p.style, part, v))} />
          ),
        )}
      </SettingsSection>
      {p.builtin ? (
        <SettingsSection>
          <SettingRow kind="button" label="Make it yours" hint="Built-in styles can’t be changed. A copy can." action="Copy" onClick={() => void copy()} />
          <Problem text={problem} />
        </SettingsSection>
      ) : (
        <>
          <LearnedFrom p={p} act={act} onChange={got.set} onLearned={got.reload} />
          <SettingsSection>
            {p.learning ? <SettingRow label="What it learned" onClick={() => go('learned', slug)} /> : null}
            <SettingRow label="Fine-tune" onClick={() => go('tune', slug)} />
            {p.last_check?.score != null ? <SettingRow label="Last check" value={`${Math.round(p.last_check.score)}% match`} onClick={() => go('check', slug)} /> : null}
          </SettingsSection>
          <SettingsSection>
            <SettingRow kind="button" label="Name" hint={p.name} action="Rename" onClick={() => setOpen((o) => (o === 'rename' ? undefined : 'rename'))} />
            {open === 'rename' ? (
              <Rename
                name={p.name}
                onDone={async (name) => {
                  const now = await act('rename it', () => client.call('presets.rename', { slug, name }));
                  if (now) {
                    got.set({ ...p, name: now.name });
                    setOpen(undefined);
                  }
                }}
              />
            ) : null}
            <SettingRow kind="button" label="Make a copy" action="Copy" onClick={() => void copy()} />
            <SettingRow
              kind="button"
              label="Save as a file"
              hint="To use on another Mac"
              action="Export"
              onClick={async () => {
                const r = await act('export it', () => client.call('presets.export', { slug }));
                if (r) setNote({ text: `Saved ${basename(r.path)}.`, path: r.path });
              }}
            />
            {note ? (
              <Banner tone="signal" icon="check" compact action={<Button size="sm" onClick={() => void act('show it in Finder', () => client.call('files.reveal', { path: note.path }))}>Show in Finder</Button>}>
                {note.text}
              </Banner>
            ) : null}
            <SettingRow kind="button" label="Delete this style" action="Delete" onClick={() => setOpen('delete')} disabled={open === 'delete'} />
            {open === 'delete' ? (
              <Banner
                tone="warn"
                icon="trash"
                title={`Delete ${p.name}?`}
                action={
                  <div className="ca-actions">
                    <Button size="sm" variant="ghost" onClick={() => setOpen(undefined)}>
                      Keep it
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={async () => {
                        if (!(await act('delete it', () => client.call('presets.delete', { slug })))) return;
                        onGone();
                        if (usual) await onSettings({ default_preset: NONE });
                      }}
                    >
                      Delete style
                    </Button>
                  </div>
                }
              >
                {usual ? 'It’s your usual style, so new edits won’t use one.' : 'Edits you’ve made with it stay as they are.'}
              </Banner>
            ) : null}
            <Problem text={problem} />
          </SettingsSection>
        </>
      )}
    </>
  );
}

function Rename({ name, onDone }: { name: string; onDone: (name: string) => Promise<void> }) {
  const [draft, setDraft] = useState(name);
  return (
    <form
      className="ca-stack"
      aria-label="Rename the style"
      onSubmit={(e) => {
        e.preventDefault();
        if (draft.trim()) void onDone(draft.trim());
      }}
    >
      <Field id="style-name" label="New name">
        <TextField id="style-name" value={draft} maxLength={60} autoFocus onChange={(e) => setDraft(e.target.value)} />
      </Field>
      <div className="ca-actions">
        <Button size="sm" variant="primary" type="submit" disabled={!draft.trim()}>
          Save name
        </Button>
      </div>
    </form>
  );
}

/** The videos it's learned from, and learning again. */
function LearnedFrom({ p, act, onChange, onLearned }: { p: PresetDetail; act: Act; onChange: (d: PresetDetail) => void; onLearned: () => void }) {
  const { client } = useDaemon();
  const h = host();
  const active = useRpc('jobs.list', { states: ['queued', 'running'] }, { onEvents: true });
  const job = active.data?.find((j) => j.kind === 'learn' && j.params.slug === p.slug);
  const last = useRef<string>();
  const [failed, setFailed] = useState<string>();
  const [draft, setDraft] = useState('');
  const full = p.references.length >= MAX_REFS;

  // When its job is over, read the style again and say if it failed.
  useEffect(() => {
    if (job) {
      last.current = job.id;
      return;
    }
    const id = last.current;
    if (!id || !active.data) return;
    last.current = undefined;
    void act('check how it went', () => client.call('jobs.list', { limit: 20 })).then((recent) => {
      const done = recent?.find((j) => j.id === id);
      setFailed(done?.state === 'failed' ? plainError(done.error) : undefined);
      onLearned();
    });
  }, [job, active.data, act, client, onLearned]);

  const add = async (values: string[]) => {
    for (const value of values) {
      const d = await act('add that video', () => client.call('presets.addRef', { slug: p.slug, value }));
      if (!d) return;
      onChange(d);
    }
    setDraft('');
  };
  const choose = h?.chooseFootage ?? (h?.chooseFile ? async () => [await h.chooseFile?.()].filter((x): x is string => !!x) : undefined);
  return (
    <SettingsSection title="Learned from">
      {p.references.map((r) => {
        const { label } = refStatus(r);
        return (
          <SettingRow
            key={r.id}
            label={refLabel(r)}
            hint={r.error ?? (label === 'Measured' ? undefined : label)}
            control={
              <IconButton icon="x" size="sm" label={`Remove ${refLabel(r)}`} onClick={() => void act('remove that video', () => client.call('presets.removeRef', { slug: p.slug, id: r.id })).then((d) => d && onChange(d))} />
            }
          />
        );
      })}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.trim()) void add([draft.trim()]);
        }}
      >
        <Field id="add-video" label="Add a video" hint={full ? `That’s all ${MAX_REFS}. Remove one to add another.` : 'Paste a link, or choose a file'}>
          <div className="ca-row ca-folder">
            <TextField id="add-video" value={draft} disabled={full} onChange={(e) => setDraft(e.target.value)} />
            {draft.trim() || !choose ? (
              <Button size="sm" type="submit" disabled={full || !draft.trim()}>
                Add
              </Button>
            ) : (
              <Button size="sm" disabled={full} onClick={async () => add(await choose())}>
                Choose
              </Button>
            )}
          </div>
        </Field>
      </form>
      {job ? (
        <div className="ca-stack">
          <Progress value={Math.round(job.progress * 100)} label={job.state === 'queued' ? 'Waiting to start' : 'Learning'} />
          <div className="ca-actions">
            <Button size="sm" disabled={job.cancel_requested} onClick={() => void act('stop it', () => client.call('jobs.cancel', { id: job.id }))}>
              {job.cancel_requested ? 'Stopping' : 'Stop'}
            </Button>
          </div>
        </div>
      ) : (
        <SettingRow
          kind="button"
          label={p.learned ? `Learned ${shortDate(p.learned)}` : 'Not learned yet'}
          hint="A few minutes for each new video"
          action={p.learned ? 'Learn again' : 'Learn'}
          disabled={!p.references.length}
          onClick={async () => {
            setFailed(undefined);
            if (await act('start learning', () => client.call('presets.learn', { slug: p.slug }))) active.reload();
          }}
        />
      )}
      <Problem text={failed ? `Learning stopped: ${failed}` : undefined} />
    </SettingsSection>
  );
}

// ------------------------------------------------------------------ what's behind it

export function LearnedPage({ slug }: { slug: string }) {
  const { client } = useDaemon();
  const got = useRpc('presets.get', { slug });
  const [act, problem] = useAct();
  const p = got.data;
  const l = p?.learning;
  if (!p || !l) return null;
  const { always, varies, choices } = learnedRows(l);
  const rules = insertRules(l);
  const row = (r: LearnedRow) => <SettingRow key={r.path} kind="text" label={r.label} hint={r.range.replace('References', 'Videos').replace('reference', 'video')} value={r.value} />;
  return (
    <>
      <SettingsSection title={l.references < 2 ? 'In that video' : 'Always the same'} hint={l.references < 2 ? 'Add more videos to see what stays the same.' : 'Edits hold to these closely.'}>
        {always.map(row)}
        {choices.map((c) => (
          <SettingRow key={c} kind="text" label={c} />
        ))}
      </SettingsSection>
      {varies.length ? (
        <SettingsSection title="Changes from video to video" hint="Edits aim for the middle and can go either way.">
          {varies.map(row)}
        </SettingsSection>
      ) : null}
      {rules.length ? (
        <SettingsSection title="Pictures it cuts in">
          {rules.map((r) => (
            <SettingRow key={r.trigger} kind="text" label={r.trigger} hint={r.media} value={r.share} />
          ))}
        </SettingsSection>
      ) : null}
      {p.report ? (
        <SettingsSection>
          <SettingRow kind="button" label="The whole report" hint="Opens in your browser" action="Open" onClick={() => void act('open it', () => client.call('presets.openReport', { slug }))} />
          <Problem text={problem} />
        </SettingsSection>
      ) : null}
    </>
  );
}

export function CheckPage({ slug }: { slug: string }) {
  const c = useRpc('presets.get', { slug }).data?.last_check;
  if (!c) return null;
  const rows = metricRows(c.metrics);
  const off = rows.filter((r) => r.value < r.min || r.value > r.max).length;
  return (
    <>
      <p className="caption ca-muted ca-app__note">
        {`${basename(c.video)}, ${shortDate(c.checked)}. ${off ? `${off} of ${rows.length} things are off from the style.` : 'Everything matches the style.'}`}
      </p>
      <div className="ca-stack">
        {rows.map(({ key, ...r }) => (
          <MetricRow key={key} {...r} />
        ))}
      </div>
      {c.qc.map((q) => (
        <Banner key={q.message} tone={q.severity === 'fail' ? 'danger' : 'warn'} icon="alert" compact>
          {q.message}
        </Banner>
      ))}
    </>
  );
}

const BETWEEN = [
  { value: 'cut', label: 'Cut' },
  { value: 'fade', label: 'Fade' },
  { value: 'dip', label: 'Dip' },
  { value: 'whip', label: 'Whip' },
];
const SETTLE_MS = 350;

export function FineTunePage({ slug }: { slug: string }) {
  const { client } = useDaemon();
  const got = useRpc('presets.get', { slug }, { onSettings: true });
  const [act, problem] = useAct();
  const pending = useRef<StylePatch>({});
  const sent = useRef<StylePatch>({}); // on its way: a reload may not have it yet
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const save = useRef<() => void>(() => undefined);
  save.current = () => {
    clearTimeout(timer.current);
    const patch = pending.current;
    pending.current = {};
    if (!Object.keys(patch).length) return;
    sent.current = merged(sent.current, patch);
    void act('save that', () => client.call('presets.update', { slug, patch })).then((d) => {
      sent.current = {};
      if (!d) got.reload();
    });
  };
  useEffect(() => () => save.current(), []); // going back right after a change keeps it
  const p = got.data;
  if (!p) return null;
  // changed somewhere else meanwhile: show that, under what's being set here
  const s = merged(p.style, merged(sent.current, pending.current));

  /** Show it now, save it once the slider settles. */
  function set<K extends keyof StylePatch>(group: K, values: StylePatch[K]) {
    if (!p) return;
    const patch = { [group]: values } as StylePatch;
    got.set({ ...p, style: merged(s, patch) });
    pending.current = merged(pending.current, patch);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => save.current(), SETTLE_MS);
  }

  return (
    <>
      <Problem text={problem} />
      {s.zoom.enabled ? (
        <SettingsSection title="Zooms">
          <SliderRow label="How close" min={1.05} max={2} step={0.05} value={s.zoom.scale} format={(v) => `${v.toFixed(2)}×`} onChange={(v) => set('zoom', { scale: round(v, 2) })} />
          <SliderRow label="At most each minute" min={1} max={20} step={1} value={s.zoom.max_per_min} onChange={(v) => set('zoom', { max_per_min: v })} />
          <SettingRow
            label="Feel"
            control={<SegmentedControl label="Zoom feel" value={s.zoom.style} onChange={(v) => set('zoom', { style: v as 'smooth' | 'punch' })} options={[{ value: 'smooth', label: 'Smooth' }, { value: 'punch', label: 'Snappy' }]} />}
          />
        </SettingsSection>
      ) : null}
      {s.captions.enabled ? (
        <SettingsSection title="Captions">
          <SliderRow label="Words at a time" min={1} max={8} step={1} value={s.captions.words_per_card} onChange={(v) => set('captions', { words_per_card: v })} />
          <SliderRow label="Height on screen" min={0.1} max={0.9} step={0.02} value={s.captions.position_y} format={(v) => `${Math.round(v * 100)}% down`} onChange={(v) => set('captions', { position_y: round(v, 2) })} />
          <SettingRow label="All capitals" control={<Toggle checked={s.captions.uppercase} onChange={(v) => set('captions', { uppercase: v })} />} />
          <SettingRow label="Pop in" control={<Toggle checked={s.captions.animation === 'pop'} onChange={(v) => set('captions', { animation: v ? 'pop' : 'none' })} />} />
        </SettingsSection>
      ) : null}
      <SettingsSection title="Pace and sound">
        <SliderRow label="Longest pause" min={0.2} max={3} step={0.1} value={s.pacing.max_dead_air_s} format={(v) => `${v.toFixed(1)} s`} onChange={(v) => set('pacing', { max_dead_air_s: round(v, 1) })} />
        <SliderRow label="Loudness" min={-23} max={-9} step={1} value={s.audio.loudness_lufs} format={(v) => `${v} LUFS`} onChange={(v) => set('audio', { loudness_lufs: v })} />
        <div className="ca-stack">
          <span className="body">Between parts</span>
          <SegmentedControl label="Between parts" value={s.transitions?.kind ?? 'cut'} onChange={(v) => set('transitions', { kind: v as 'cut', duration_s: v === 'cut' ? 0 : s.transitions?.duration_s || 0.25 })} options={BETWEEN} />
        </div>
      </SettingsSection>
      {s.provenance && Object.values(s.provenance).includes('hand') ? (
        <p className="caption ca-muted ca-app__note">
          <Badge>Yours</Badge> Learning again replaces what you’ve set here.
        </p>
      ) : null}
    </>
  );
}

function SliderRow({ label, ...rest }: SliderProps & { label: string }) {
  const id = useId();
  return (
    <div className="ca-tune">
      <label className="body" htmlFor={id}>
        {label}
      </label>
      <Slider id={id} label={label} {...rest} />
    </div>
  );
}

/** A style's values with a change on top, group by group. */
function merged<T extends object>(under: T, patch: StylePatch): T {
  const out = { ...under } as Record<string, unknown>;
  for (const [group, values] of Object.entries(patch)) out[group] = { ...(out[group] as object | undefined), ...(values as object) };
  return out as T;
}

function round(v: number, places: number): number {
  const f = 10 ** places;
  return Math.round(v * f) / f;
}
