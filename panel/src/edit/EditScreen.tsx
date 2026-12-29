import { useCallback, useEffect, useMemo, useState } from 'react';
import { host } from '../api/host';
import type { EditFootage, EditResult, EditStart, EditUnderstanding, Job, PolishApplied, PresetSummary, Settings } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { basename, fmtEta, plainError } from '../app/format';
import { jobTitle } from '../jobs/mapJob';
import {
  Badge,
  Banner,
  Button,
  ChatMessage,
  Chip,
  Composer,
  Disclosure,
  DropZone,
  Field,
  ICON_NAMES,
  Icon,
  IconButton,
  KIND_ICON,
  PresetCard,
  Progress,
  SegmentedControl,
  Stages,
  StyleScore,
  TextArea,
  TextField,
  Thumb,
  type IconName,
  type ItemKind,
} from '../legacy';
import { altLabel, editStages, editorSay, fmtHMS, footageMeta, footageOf, footageSummary, isLink, readingLabel, refLabel, startHint } from './format';
import './EditScreen.css';

const VIDEO = ['mp4', 'mov', 'mkv', 'm4v', 'webm', 'flv', 'ts'];
const SHOWN_STYLES = 4;
const LAST_JOB = 'ca.edit.job';
const PLACEHOLDER = 'e.g. A 60-second funny short of the part where I lose to the bot. Big captions, no music.';

/** The front door (design/proposals/NewEdit.md): a style, footage, a sentence, one button. */
export function EditScreen({ settings }: { settings?: Settings }) {
  const { client } = useDaemon();
  const [jobId, setJobId] = useState<string | null>(() => localStorage.getItem(LAST_JOB));
  const [form, setForm] = useState<Form>(EMPTY);
  const [understood, setUnderstood] = useState<EditUnderstanding>();
  const [error, setError] = useState<string>();
  const jobs = useRpc('jobs.list', { limit: 50 }, { onEvents: true, intervalMs: jobId ? 2000 : undefined, skip: !jobId });
  const job = jobId ? jobs.data?.find((j) => j.id === jobId) : undefined;

  useEffect(() => {
    if (jobId && jobs.data && !job) follow(null); // the job was cleared from the queue
  }, [jobId, jobs.data, job]);

  function follow(id: string | null) {
    setJobId(id);
    if (id) localStorage.setItem(LAST_JOB, id);
    else localStorage.removeItem(LAST_JOB);
  }

  const start = useCallback(
    async (p: EditStart) => {
      setError(undefined);
      try {
        follow((await client.call('edit.start', p)).id);
      } catch (e) {
        setError(`Couldn’t start the edit: ${plainError(e instanceof Error ? e.message : String(e))}`);
      }
    },
    [client],
  );

  if (job && (job.state === 'queued' || job.state === 'running')) {
    return <Working job={job} footage={form.footage} understood={understood} onCancel={() => client.call('jobs.cancel', { id: job.id }).catch(() => undefined)} />;
  }
  if (job?.state === 'done' && job.result) {
    const r = job.result as unknown as EditResult;
    return (
      <Done
        job={job}
        result={r}
        onAgain={(window, footage) => start({ ...(job.params as unknown as EditStart), refs: undefined, style_name: undefined, style: r.style, footage, window })}
        onNew={() => {
          follow(null);
          setForm((f) => ({ ...f, refs: [], styleName: '', style: r.style }));
        }}
        error={error}
      />
    );
  }
  const failed = job && (job.state === 'failed' || job.state === 'cancelled') ? job : undefined;
  return (
    <NewEditForm
      form={form}
      setForm={setForm}
      understood={understood}
      setUnderstood={setUnderstood}
      error={error ?? (failed ? (failed.state === 'cancelled' ? 'Cancelled. Nothing was changed.' : `The edit didn’t finish: ${plainError(failed.error)}`) : undefined)}
      onStart={(p) => start(p)}
      recordings={settings?.folders.vods}
    />
  );
}

interface Form {
  style: string | null;
  refs: string[];
  styleName: string;
  /** the videos to look through: one file, several, or a folder's */
  footage: EditFootage[];
  folder: string | null;
  more: number;
  guidance: string;
  target: 'auto' | 'resolve' | 'ffmpeg';
}
const EMPTY: Form = { style: null, refs: [], styleName: '', footage: [], folder: null, more: 0, guidance: '', target: 'auto' };

function NewEditForm({ form, setForm, understood, setUnderstood, error, onStart, recordings }: {
  form: Form;
  setForm: (f: (f: Form) => Form) => void;
  understood?: EditUnderstanding;
  setUnderstood: (u: EditUnderstanding | undefined) => void;
  error?: string;
  onStart: (p: EditStart) => void;
  /** Settings' recordings folder, offered as one click */
  recordings?: string;
}) {
  const { client } = useDaemon();
  const presets = useRpc('presets.list', {});
  const [footageError, setFootageError] = useState<string>();
  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }));

  // Read the guidance back as you type (no AI, instant), a moment after you stop.
  useEffect(() => {
    const t = setTimeout(() => {
      const style = form.refs.length ? undefined : (form.style ?? undefined);
      client.call('edit.understand', { guidance: form.guidance, style }).then(setUnderstood, () => setUnderstood(undefined));
    }, 300);
    return () => clearTimeout(t);
  }, [client, form.guidance, form.style, form.refs.length, setUnderstood]);

  // A folder replaces what's chosen; files add to it (drop three VODs, or one and then another).
  const pickFootage = useCallback(
    async (paths: string[]) => {
      setFootageError(undefined);
      const errors: string[] = [];
      for (const path of paths) {
        try {
          const got = await client.call('edit.footage', { path });
          if (got.folder) {
            if (!got.videos.length) errors.push(`There are no videos in ${basename(got.folder)}.`);
            else setForm((f) => ({ ...f, footage: got.videos, folder: got.folder, more: got.more }));
          } else {
            setForm((f) => ({ ...f, folder: null, more: 0, footage: [...f.footage.filter((v) => !got.videos.some((g) => g.path === v.path)), ...got.videos] }));
          }
        } catch (e) {
          errors.push(plainError(e instanceof Error ? e.message : String(e)));
        }
      }
      if (errors.length) setFootageError(errors.join(' '));
    },
    [client, setForm],
  );

  const styleReady = form.refs.length ? !!form.styleName.trim() : !!form.style;
  const ready = styleReady && form.footage.length > 0;
  const submit = () => {
    if (!ready) return;
    const paths = form.footage.map((v) => v.path);
    const p: EditStart = { footage: paths.length === 1 ? paths[0]! : paths, guidance: form.guidance.trim(), target: form.target };
    if (form.refs.length) Object.assign(p, { refs: form.refs, style_name: form.styleName.trim() });
    else if (form.style) p.style = form.style;
    onStart(p);
  };

  return (
    <div className="ca-edit">
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
      <Step n={1} title="Style">
        <StyleStep form={form} set={set} presets={presets.data?.presets} />
      </Step>
      <Step n={2} title="Footage">
        <FootageStep form={form} set={set} pick={pickFootage} recordings={recordings} />
        {footageError ? <p className="caption ca-edit__problem">{footageError}</p> : null}
      </Step>
      <Step n={3} title="How should it be edited?">
        <TextArea
          aria-label="How should it be edited?"
          rows={3}
          maxLength={500}
          placeholder={PLACEHOLDER}
          value={form.guidance}
          onChange={(e) => set({ guidance: e.target.value })}
        />
        <Understood u={understood} />
      </Step>
      <Disclosure title="More options" hint="Where the edit goes">
        <SegmentedControl
          label="Where the edit goes"
          value={form.target}
          onChange={(v) => set({ target: v as Form['target'] })}
          options={[
            { value: 'auto', label: 'Auto' },
            { value: 'resolve', label: 'Resolve' },
            { value: 'ffmpeg', label: 'A file' },
          ]}
        />
        <p className="caption ca-muted">
          Auto builds a timeline in Resolve when it’s open, else renders a file. How many edits and the format come from your words: “3 shorts”, “a long-form video”.
        </p>
      </Disclosure>
      <Button variant="primary" size="lg" icon="scissors" disabled={!ready} onClick={submit}>
        Edit video
      </Button>
      <p className="caption ca-muted ca-edit__center">{startHint(ready, form.refs, form.footage)}</p>
    </div>
  );
}

const SHOWN_FOOTAGE = 4;

function FootageStep({ form, set, pick, recordings }: { form: Form; set: (p: Partial<Form>) => void; pick: (paths: string[]) => Promise<void>; recordings?: string }) {
  const [all, setAll] = useState(false);
  const chooseFolder = host()?.chooseFolder;
  const chooseFile = host()?.chooseFile;
  const v = form.footage;
  if (!v.length) {
    return (
      <>
        <DropZone
          icon="film"
          title="Drop your videos or a folder here"
          hint="One VOD, a few, or a folder of them: it finds the right part in any of them. It all stays on this Mac."
          accept={VIDEO}
          multiple
          folders
          onFiles={(paths) => void pick(paths)}
          action={
            <div className="ca-edit__footage-actions">
              <ChooseOrPaste label="Choose file" onPath={(p) => void pick([p])} placeholder="Paste a video or folder path" />
              {chooseFolder ? (
                <Button size="sm" icon="layers" onClick={async () => { const f = await chooseFolder(recordings); if (f) void pick([f]); }}>
                  Choose folder
                </Button>
              ) : null}
            </div>
          }
        />
        {recordings ? (
          <Button size="sm" variant="secondary" icon="film" onClick={() => void pick([recordings])}>
            {`Use your recordings folder (${basename(recordings)})`}
          </Button>
        ) : null}
      </>
    );
  }
  const shown = all ? v : v.slice(0, SHOWN_FOOTAGE);
  const remove = (path: string) => set({ footage: v.filter((x) => x.path !== path), ...(v.length === 1 ? { folder: null, more: 0 } : {}) });
  return (
    <>
      {v.length > 1 || form.folder ? (
        <div className="ca-section-head">
          <span className="caption ca-muted ca-edit__clip">
            {`${form.folder ? `${basename(form.folder)} · ` : ''}${footageSummary(v, form.more)}`}
          </span>
          <span className="ca-spacer" />
          <Button size="sm" variant="ghost" onClick={() => set({ footage: [], folder: null, more: 0 })}>
            Clear
          </Button>
        </div>
      ) : null}
      {shown.map((f) => (
        <FileRow key={f.path} name={f.name} meta={footageMeta(f)} badge={f.indexed ? 'Indexed' : undefined} onRemove={() => remove(f.path)} />
      ))}
      <div className="ca-row">
        {v.length > SHOWN_FOOTAGE ? (
          <Button size="sm" variant="ghost" onClick={() => setAll(!all)}>
            {all ? 'Show fewer' : `Show all ${v.length}`}
          </Button>
        ) : null}
        {chooseFile ? (
          <Button size="sm" variant="ghost" icon="plus" onClick={async () => { const f = await chooseFile(); if (f) void pick([f]); }}>
            Add a video
          </Button>
        ) : null}
      </div>
    </>
  );
}

function StyleStep({ form, set, presets }: { form: Form; set: (p: Partial<Form>) => void; presets?: PresetSummary[] }) {
  const [all, setAll] = useState(false);
  const sorted = useMemo(() => [...(presets ?? [])].sort((a, b) => Number(a.builtin) - Number(b.builtin)), [presets]);
  const addRefs = (paths: string[]) => {
    const refs = [...form.refs, ...paths.filter((p) => p && !form.refs.includes(p))].slice(0, 50);
    set({ refs, style: null });
  };
  if (form.refs.length) {
    return (
      <>
        {form.refs.map((r) => (
          <FileRow
            key={r}
            icon={isLink(r) ? 'download' : 'film'}
            name={refLabel(r)}
            meta={isLink(r) ? 'link · downloads when you start' : 'reference'}
            onRemove={() => set({ refs: form.refs.filter((x) => x !== r) })}
          />
        ))}
        <ChooseOrPaste label="Add another" onPath={(p) => addRefs([p])} placeholder="Paste a link" small />
        <Field id="ed-style-name" label="Save the style as" hint="Learned once, then it’s in your styles.">
          <TextField id="ed-style-name" value={form.styleName} maxLength={60} onChange={(e) => set({ styleName: e.target.value })} />
        </Field>
      </>
    );
  }
  const shown = all ? sorted : sorted.slice(0, SHOWN_STYLES);
  return (
    <>
      <p className="caption ca-muted">Pick a style you’ve made, or drop videos edited the way you want.</p>
      {shown.length ? (
        <div className="ca-edit__styles" role="group" aria-label="Styles">
          {shown.map((p) => (
            <PresetCard
              key={p.slug}
              name={p.name}
              aspect={p.aspect}
              refs={p.refs}
              learned={p.learned ? new Date(p.learned).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : undefined}
              score={p.score ?? undefined}
              selected={form.style === p.slug}
              onClick={() => set({ style: form.style === p.slug ? null : p.slug })}
            />
          ))}
          {sorted.length > SHOWN_STYLES ? (
            <Button size="sm" variant="ghost" onClick={() => setAll(!all)}>
              {all ? 'Show fewer' : `Show all ${sorted.length}`}
            </Button>
          ) : null}
        </div>
      ) : null}
      <DropZone
        icon="download"
        title="Drop reference videos here"
        hint="Or paste a YouTube, TikTok or Instagram link. One or two similar videos, or many clips of one creator."
        accept={VIDEO}
        multiple
        onFiles={addRefs}
        action={<ChooseOrPaste label="Choose file" onPath={(p) => addRefs([p])} placeholder="Paste a link" />}
      />
    </>
  );
}

/** The keyboard way in for a drop zone: a link or path field, and the file picker when the shell has one. */
function ChooseOrPaste({ label, onPath, placeholder, small }: { label: string; onPath: (p: string) => void; placeholder: string; small?: boolean }) {
  const chooseFile = host()?.chooseFile;
  const [text, setText] = useState('');
  const take = () => {
    const t = text.trim();
    if (!t) return;
    onPath(t);
    setText('');
  };
  return (
    <div className={small ? 'ca-row ca-edit__paste is-small' : 'ca-row ca-edit__paste'}>
      <TextField
        aria-label={placeholder}
        placeholder={placeholder}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') take();
        }}
        onBlur={take}
      />
      {chooseFile ? (
        <Button
          size="sm"
          onClick={async () => {
            const p = await chooseFile();
            if (p) onPath(p);
          }}
        >
          {label}
        </Button>
      ) : null}
    </div>
  );
}

function Understood({ u }: { u?: EditUnderstanding }) {
  if (!u || (!u.chips.length && !u.unread.length)) return null;
  return (
    <div className="ca-edit__understood" aria-live="polite">
      <span className="caption ca-muted">Understood</span>
      <div className="ca-edit__chips">
        {u.chips.map((c) => (
          <Chip key={`${c.kind}:${c.label}`} kind={c.kind in KIND_ICON ? (c.kind as ItemKind) : undefined} icon={ICON_NAMES.includes(c.icon as IconName) ? (c.icon as IconName) : undefined}>
            {c.label}
          </Chip>
        ))}
      </div>
      {u.notes.map((n) => (
        <span key={n} className="caption ca-muted">
          {n}
        </span>
      ))}
      {u.unread.length ? (
        <span className="caption ca-muted">{`Not sure what “${u.unread.join('”, “')}” means. Try saying it another way.`}</span>
      ) : null}
    </div>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <section className="ca-edit__step" aria-labelledby={`ed-step-${n}`}>
      <div className="ca-edit__head">
        <span className="ca-edit__num timecode" aria-hidden="true">
          {n}
        </span>
        <h2 className="title" id={`ed-step-${n}`}>
          {title}
        </h2>
      </div>
      {children}
    </section>
  );
}

function FileRow({ name, meta, badge, icon = 'film', onRemove }: { name: string; meta: string; badge?: string; icon?: IconName; onRemove: () => void }) {
  return (
    <div className="ca-edit__file">
      <Icon name={icon} size={16} />
      <div className="ca-edit__file-text">
        <span className="body ca-edit__file-name" title={name}>
          {name}
        </span>
        <span className="caption ca-muted">{meta}</span>
      </div>
      {badge ? (
        <Badge tone="signal" icon="check">
          {badge}
        </Badge>
      ) : null}
      <IconButton icon="x" label={`Remove ${name}`} size="sm" onClick={onRemove} />
    </div>
  );
}

function Working({ job, footage, understood, onCancel }: { job: Job; footage: EditFootage[]; understood?: EditUnderstanding; onCancel: () => void }) {
  const which = understood?.chips.find((c) => c.icon === 'search')?.label;
  const stages = editStages(job, which);
  const now = readingLabel(job.stage) ?? stages.find((s) => s.status === 'active')?.name ?? 'Waiting for the engine';
  const unread = footage.filter((f) => !f.indexed).length;
  return (
    <div className="ca-edit">
      <div className="ca-card ca-edit__group">
        <div className="ca-section-head">
          <span className="title ca-edit__clip">{jobTitle(job)}</span>
          <span className="ca-spacer" />
          <Button size="sm" variant="ghost" onClick={onCancel} disabled={job.cancel_requested}>
            {job.cancel_requested ? 'Cancelling…' : 'Cancel'}
          </Button>
        </div>
        <Progress value={Math.round(job.progress * 100)} label={job.state === 'queued' ? 'Waiting for the job before it' : now} detail={fmtEta(job.eta_s)} />
        <Stages stages={stages} />
        <p className="caption ca-muted">You can close this window. It keeps going and tells you when it’s ready.</p>
      </div>
      {unread ? (
        <Banner tone="neutral" compact icon="info">
          {footage.length > 1
            ? `Reading ${unread} new video${unread === 1 ? '' : 's'} first, then fully reading only the one it picks. After that, new edits of this footage are much quicker.`
            : 'First time with this video: reading it takes about 10 minutes an hour of footage. After that, new edits of it take a minute or two.'}
        </Banner>
      ) : null}
    </div>
  );
}

function Done({ job, result, onAgain, onNew, error }: { job: Job; result: EditResult; onAgain: (window: [number, number], footage: string) => void; onNew: () => void; error?: string }) {
  const presets = useRpc('presets.list', {});
  const aspect = presets.data?.presets.find((p) => p.slug === result.style)?.aspect ?? '9:16';
  const [versions, setVersions] = useState<Record<string, PolishApplied>>({});
  const sent = footageOf(job.params);
  const several = sent.length > 1;
  return (
    <div className="ca-edit">
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
      {result.deliverables.map((d) => (
        <Result key={`${d.job}/${d.name}`} d={d} styleName={result.style_name} aspect={aspect} footage={basename(d.footage ?? sent[0] ?? 'the video')} applied={versions[d.name]} />
      ))}
      <ChatMessage role="editor">
        {editorSay(result)}
      </ChatMessage>
      {result.alternatives.length ? (
        <div className="ca-edit__alts">
          {result.alternatives.map((a) => (
            <Button key={`${a.footage ?? ''}:${a.start}`} size="sm" variant="secondary" onClick={() => onAgain([a.start, a.end], a.footage ?? sent[0]!)} title={a.label}>
              {altLabel(a, several)}
            </Button>
          ))}
        </div>
      ) : null}
      {result.deliverables[0] ? (
        <Changes d={result.deliverables[0]} onApplied={(a) => setVersions((v) => ({ ...v, [a.deliverable]: a }))} />
      ) : null}
      <Button variant="ghost" icon="plus" onClick={onNew}>
        Start a new edit
      </Button>
    </div>
  );
}

function Result({ d, styleName, aspect, footage, applied }: { d: EditResult['deliverables'][number]; styleName: string; aspect: string; footage: string; applied?: PolishApplied }) {
  const { client } = useDaemon();
  const h = host();
  const video = applied?.video ?? d.video;
  const [resolveJob, setResolveJob] = useState<string>();
  const [say, setSay] = useState<string>();
  const jobs = useRpc('jobs.list', { limit: 20 }, { onEvents: true, skip: !resolveJob, intervalMs: resolveJob ? 1500 : undefined });
  const rj = resolveJob ? jobs.data?.find((j) => j.id === resolveJob) : undefined;
  const opening = !!resolveJob && (!rj || rj.state === 'queued' || rj.state === 'running');
  const resolveSay = rj?.state === 'done' ? `${String(rj.result?.timeline ?? 'The edit')} is open in Resolve.` : rj?.state === 'failed' ? `Couldn’t open it in Resolve: ${plainError(rj.error)}` : undefined;
  return (
    <div className="ca-card ca-edit__group">
      <div className="ca-edit__result">
        <div className="ca-edit__thumb" style={{ width: aspect === '16:9' ? 'calc(5 * var(--space-6))' : undefined }}>
          <Thumb alt="The edit" aspect={aspect.replace(':', ' / ')} duration={d.duration_s != null ? fmtHMS(d.duration_s) : undefined} />
        </div>
        <div className="ca-edit__result-text">
          <span className="title">{d.title || 'Your edit'}</span>
          <span className="caption ca-muted">{`${fmtHMS(d.window[0])}–${fmtHMS(d.window[1])} of ${footage}${applied ? ` · v${applied.version}` : ''}`}</span>
          {d.style?.score != null ? <StyleScore score={d.style.score} label={`Matches ${styleName}`} /> : null}
        </div>
      </div>
      <div className="ca-edit__actions">
        {video && h?.openPath ? (
          <Button variant="primary" icon="play" onClick={() => void h.openPath?.(video)}>
            Play
          </Button>
        ) : null}
        <Button
          icon="layers"
          loading={opening}
          onClick={async () => {
            setSay(undefined);
            try {
              setResolveJob((await client.call('edit.resolve', { job: d.job, deliverable: d.name })).id);
            } catch (e) {
              setSay(`Couldn’t open it in Resolve: ${plainError(e instanceof Error ? e.message : String(e))}`);
            }
          }}
        >
          Open in Resolve
        </Button>
        {video ? (
          <Button variant={h?.openPath ? 'ghost' : 'primary'} onClick={() => void client.call('files.reveal', { path: video }).catch(() => undefined)}>
            Show in Finder
          </Button>
        ) : null}
      </div>
      {say ?? resolveSay ? (
        <p className="caption ca-muted" role="status">
          {say ?? resolveSay}
        </p>
      ) : null}
    </div>
  );
}

type Msg = { role: 'user' | 'editor'; text: string };

/** Changes to the whole edit in words, through polish: each one a new version you can undo. */
function Changes({ d, onApplied }: { d: EditResult['deliverables'][number]; onApplied: (a: PolishApplied) => void }) {
  const { client } = useDaemon();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [plan, setPlan] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [applyJob, setApplyJob] = useState<string>();
  const jobs = useRpc('jobs.list', { limit: 20 }, { onEvents: true, skip: !applyJob, intervalMs: applyJob ? 1500 : undefined });
  const aj = applyJob ? jobs.data?.find((j) => j.id === applyJob) : undefined;
  const say = (m: Msg) => setMsgs((x) => [...x, m]);

  useEffect(() => {
    if (!aj || !applyJob) return;
    if (aj.state === 'done' && aj.result) {
      const a = aj.result as unknown as PolishApplied;
      onApplied(a);
      say({ role: 'editor', text: `Done: that’s version ${a.version}.${a.warning ? ` ${a.warning}` : ''}` });
      setApplyJob(undefined);
    } else if (aj.state === 'failed' || aj.state === 'cancelled') {
      say({ role: 'editor', text: `That didn’t apply: ${plainError(aj.error)}` });
      setApplyJob(undefined);
    }
  }, [aj, applyJob, onApplied]);

  const send = async (text: string) => {
    if (plan) void client.call('polish.discard', { plan_id: plan }).catch(() => undefined);
    setPlan(null);
    say({ role: 'user', text });
    setBusy(true);
    try {
      const out = await client.call('polish.request', { job: d.job, deliverable: d.name, in: 0, out: 1e9, text });
      if (out.kind === 'plan') {
        setPlan(out.plan_id);
        say({ role: 'editor', text: out.say || `${out.lines.length === 1 ? 'One change' : `${out.lines.length} changes`} to the whole edit.` });
      } else say({ role: 'editor', text: out.kind === 'ask' ? out.question : out.text });
    } catch (e) {
      say({ role: 'editor', text: `Couldn’t plan that: ${plainError(e instanceof Error ? e.message : String(e))}` });
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!plan) return;
    try {
      setApplyJob((await client.call('polish.apply', { plan_id: plan })).id);
      setPlan(null);
    } catch (e) {
      say({ role: 'editor', text: `That didn’t apply: ${plainError(e instanceof Error ? e.message : String(e))}` });
    }
  };

  return (
    <div className="ca-edit__changes">
      {msgs.map((m, i) => (
        <ChatMessage key={i} role={m.role}>
          {m.text}
        </ChatMessage>
      ))}
      {plan ? (
        <div className="ca-row">
          <Button variant="primary" size="sm" icon="check" onClick={apply}>
            Apply
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              void client.call('polish.discard', { plan_id: plan }).catch(() => undefined);
              setPlan(null);
              say({ role: 'editor', text: 'Discarded. Nothing changed.' });
            }}
          >
            Discard
          </Button>
        </div>
      ) : null}
      {applyJob ? <Progress label={aj?.stage === 'polish:render' ? 'Rendering the new version' : 'Applying the change'} /> : null}
      <Composer
        placeholder="Change something: “no zoom at the start”, “make it shorter”…"
        context={
          <Chip kind="clip" icon="film">
            Whole edit
          </Chip>
        }
        onSend={(t) => void send(t)}
        disabled={busy || !!applyJob}
      />
      <p className="caption ca-muted">Each change is a new version you can undo. Fine edits on a range are in Polish.</p>
    </div>
  );
}
