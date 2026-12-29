import { useCallback, useEffect, useMemo, useState } from 'react';
import type {
  Job,
  PolishApplied,
  PolishChip,
  PolishMarker,
  PolishOutcome,
  PolishRangeView,
  PolishSelect,
  PolishSlot,
  PolishVersion,
} from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { plainError } from '../app/format';
import {
  Badge,
  Banner,
  Button,
  ChatMessage,
  Chip,
  Composer,
  Disclosure,
  EmptyState,
  PlanPreview,
  Progress,
  RangeTimeline,
  VersionList,
} from '../legacy';
import { fromModel, gainWarning, planSay, versionRows } from './format';
import './PolishScreen.css';

type Plan = Extract<PolishOutcome, { kind: 'plan' }>;

interface Message {
  role: 'user' | 'editor';
  text: string;
  meta?: string;
  options?: string[];
}

export interface PolishScreenProps {
  /** Resolve is connected: plans warn about what a Resolve patch can't do. */
  resolveConnected: boolean;
}

export function PolishScreen({ resolveConnected }: PolishScreenProps) {
  const [pick, setPick] = useState<PolishSelect>({});
  const sel = useRpc('polish.selection', pick);
  const s = sel.data;

  const readSelection = useCallback(() => {
    if (Object.keys(pick).length) setPick({});
    else sel.reload();
  }, [pick, sel]);

  const readButton = (
    <Button icon="refresh" onClick={readSelection} loading={sel.loading}>
      Read selection
    </Button>
  );

  if (sel.error && !s) {
    return (
      <EmptyState title="Couldn’t read the selection" icon="alert" action={readButton}>
        {plainError(sel.error.message)}
      </EmptyState>
    );
  }
  if (!s) return <Progress label="Reading the selection in Resolve" />;
  if (s.state === 'offline' || s.state === 'no_timeline') {
    return (
      <EmptyState title="Nothing to polish" icon="flag" action={readButton}>
        {s.state === 'offline'
          ? 'Open a built timeline in DaVinci Resolve, set In and Out over the moment to change, then read the selection.'
          : 'Open a built timeline in Resolve, set In and Out over the moment to change, then read the selection.'}
      </EmptyState>
    );
  }
  if (s.state === 'not_ours') {
    return (
      <EmptyState title="This timeline wasn’t built here" icon="flag" action={readButton}>
        {`“${s.timeline}” has no edit to polish. Switch to a timeline the Content Automator built, then read the selection.`}
      </EmptyState>
    );
  }
  if (s.state === 'no_range') {
    return (
      <div className="ca-stack ca-polish">
        <EmptyState title="Set In and Out" icon="flag" action={readButton}>
          {`Mark the moment to change on ${s.timeline} (or add a duration marker with a note), then read the selection.`}
        </EmptyState>
        <Versions job={s.job} deliverable={s.deliverable} versions={s.versions} onChanged={sel.reload} />
      </div>
    );
  }
  return (
    <RangeView
      key={`${s.job}/${s.deliverable}/${s.range.in}-${s.range.out}`}
      s={s}
      reviews={s.reviews ?? []}
      slots={s.slots ?? []}
      resolveConnected={resolveConnected}
      readButton={readButton}
      onRange={(p) => setPick(p)}
      onChanged={sel.reload}
    />
  );
}

interface RangeViewProps {
  s: PolishRangeView;
  reviews: PolishMarker[];
  slots: PolishSlot[];
  resolveConnected: boolean;
  readButton: React.ReactNode;
  onRange: (p: PolishSelect) => void;
  onChanged: () => void;
}

function RangeView({ s, reviews, slots, resolveConnected, readButton, onRange, onChanged }: RangeViewProps) {
  const { client } = useDaemon();
  const [targets, setTargets] = useState<string[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const apply = useApply();

  const chipOf = useCallback((id: string) => s.chips.find((c) => c.ids.includes(id)), [s.chips]);
  const toggle = useCallback(
    (chip: PolishChip | undefined) => {
      if (!chip) return;
      setTargets((t) => (chip.ids.every((i) => t.includes(i)) ? t.filter((i) => !chip.ids.includes(i)) : [...t, ...chip.ids]));
    },
    [],
  );

  const send = useCallback(
    async (text: string) => {
      setError(undefined);
      setBusy(true);
      apply.reset();
      setMessages((m) => [...m, { role: 'user', text }]);
      try {
        const out = await client.call('polish.request', {
          job: s.job, deliverable: s.deliverable, version: s.version, in: s.range.in, out: s.range.out, targets, text,
        });
        const meta = fromModel(out.source);
        if (out.kind === 'plan') {
          setPlan(out);
          setMessages((m) => [...m, { role: 'editor', text: planSay(out), meta }]);
        } else if (out.kind === 'ask') {
          setMessages((m) => [...m, { role: 'editor', text: out.question, meta, options: out.options }]);
        } else {
          setMessages((m) => [...m, { role: 'editor', text: out.text, meta }]);
        }
      } catch (e) {
        setError(`Couldn’t plan that: ${plainError(e instanceof Error ? e.message : String(e))}`);
      } finally {
        setBusy(false);
      }
    },
    [client, s, targets, apply.reset],
  );

  const discard = useCallback(async () => {
    if (!plan) return;
    setPlan(null);
    setMessages((m) => [...m, { role: 'editor', text: 'Discarded. Nothing changed.' }]);
    await client.call('polish.discard', { plan_id: plan.plan_id }).catch(() => undefined);
  }, [client, plan]);

  const applied = apply.result;
  useEffect(() => {
    if (!applied) return;
    // Follow the new version on the same range (Resolve now shows the new timeline, maybe without In/Out).
    onRange({ job: s.job, deliverable: s.deliverable, in: s.range.in, out: s.range.out });
    onChanged();
  }, [applied]);

  const nTargets = s.chips.filter((c) => c.ids.every((i) => targets.includes(i))).length;
  const pending = !!plan && !applied;
  const warning = plan ? [...plan.warnings, gainWarning(plan, resolveConnected)].filter(Boolean).join(' ') : '';

  return (
    <div className="ca-stack ca-polish">
      <div className="ca-section-head">
        <span className="heading ca-truncate">{`${s.deliverable} · v${s.version}`}</span>
        <span className="ca-spacer" />
        <Badge tone="range" dot={false}>{`Range ${s.range.label}`}</Badge>
      </div>

      <RangeTimeline
        start={s.view.start_s}
        end={s.view.end_s}
        range={[s.range.in_s, s.range.out_s]}
        lanes={s.lanes}
        selectedIds={targets}
        onItemClick={(id) => toggle(chipOf(id))}
        tickStep={tickStep(s.view.end_s - s.view.start_s)}
      />

      {s.chips.length ? (
        <div className="ca-row ca-polish__chips" role="group" aria-label="Items in the range">
          {s.chips.map((c) => (
            <Chip
              key={c.ids.join(',')}
              kind={c.kind}
              meta={c.meta ?? undefined}
              selected={c.ids.every((i) => targets.includes(i))}
              onClick={() => toggle(c)}
            >
              {c.label}
            </Chip>
          ))}
        </div>
      ) : (
        <p className="caption ca-muted ca-polish__note">Nothing but footage in this range.</p>
      )}

      {messages.length || plan ? (
        <div className="ca-stack ca-polish__chat" aria-live="polite">
          {messages.map((m, i) => (
            <div key={i} className="ca-stack ca-polish__msg">
              <ChatMessage role={m.role} meta={m.meta}>
                {m.text}
              </ChatMessage>
              {m.options?.length && i === messages.length - 1 && !busy ? (
                <div className="ca-row" role="group" aria-label="Answers">
                  {m.options.map((o) => (
                    <Button key={o} size="sm" onClick={() => void send(o)}>
                      {o}
                    </Button>
                  ))}
                </div>
              ) : null}
            </div>
          ))}
          {plan ? (
            <PlanPreview
              ops={plan.lines}
              range={plan.range}
              version={`v${applied?.version ?? plan.version}`}
              warning={warning || undefined}
              status={applied ? 'applied' : 'pending'}
              applying={apply.running}
              onApply={() => void apply.start(plan.plan_id)}
              onDiscard={() => void discard()}
            />
          ) : null}
        </div>
      ) : null}

      {apply.running ? <Progress label={apply.stage} /> : null}
      {applied ? <AppliedNote r={applied} /> : null}
      {apply.error ? <Banner tone="danger" icon="alert" compact>{`Couldn’t apply it: ${apply.error}`}</Banner> : null}
      {error ? <Banner tone="danger" icon="alert" compact>{error}</Banner> : null}

      <Composer
        disabled={pending || busy || apply.running}
        placeholder={pending ? 'Apply or discard the plan to continue' : busy ? 'Planning…' : undefined}
        onSend={(t) => void send(t)}
        context={[
          <Chip key="r" kind="range">{s.range.label}</Chip>,
          nTargets ? <Chip key="n">{`${nTargets} item${nTargets === 1 ? '' : 's'}`}</Chip> : null,
        ]}
      />

      <Suggestions preset={s.preset} />
      {reviews.length ? <Reviews s={s} reviews={reviews} resolveConnected={resolveConnected} onRange={onRange} onChanged={onChanged} /> : null}
      {slots.length ? <Slots s={s} slots={slots} onRange={onRange} /> : null}

      <div className="ca-row">{readButton}</div>
      <Versions job={s.job} deliverable={s.deliverable} versions={s.versions} onChanged={onChanged} />
    </div>
  );
}

/** About four ruler labels whatever the view's length, so they never overlap at 360px. */
function tickStep(span: number): number {
  return [1, 2, 5, 10, 15, 30, 60].find((step) => span / step <= 5) ?? 120;
}

/** Submit `polish.apply` and follow its job to the end. */
function useApply() {
  const { client } = useDaemon();
  const [jobId, setJobId] = useState<string>();
  const [error, setError] = useState<string>();
  const jobs = useRpc('jobs.list', { limit: 20 }, { onEvents: true, skip: !jobId, intervalMs: jobId ? 1500 : undefined });
  const job: Job | undefined = jobId ? jobs.data?.find((j) => j.id === jobId) : undefined;
  const done = job?.state === 'done' ? (job.result as unknown as PolishApplied) : undefined;
  const failed = job?.state === 'failed' || job?.state === 'cancelled' ? plainError(job.error) : undefined;
  const start = useCallback(
    async (planId: string) => {
      setError(undefined);
      try {
        const j = await client.call('polish.apply', { plan_id: planId });
        setJobId(j.id);
      } catch (e) {
        setError(plainError(e instanceof Error ? e.message : String(e)));
      }
    },
    [client],
  );
  const running = !!jobId && !done && !failed;
  const reset = useCallback(() => {
    setJobId(undefined);
    setError(undefined);
  }, []);
  const stage = job?.stage === 'polish:render' ? 'Rendering the new version' : 'Applying the change';
  return { start, reset, running, stage, result: done, error: error ?? failed };
}

function AppliedNote({ r }: { r: PolishApplied }) {
  const where = r.resolve?.mode === 'fresh'
    ? `Made a fresh timeline, ${r.timeline}.`
    : r.resolve ? `${r.timeline} is open in Resolve.` : r.video ? `Rendered ${r.timeline}.mp4.` : '';
  return (
    <div className="ca-stack ca-polish__applied">
      {r.reconciled ? (
        <Banner tone="neutral" icon="check" compact>
          {`Kept your hand edits in Resolve as v${r.reconciled}, then applied this on top.`}
        </Banner>
      ) : null}
      {r.warning ? <Banner tone="warn" icon="alert" compact>{r.warning}</Banner> : null}
      {r.resolve_error ? (
        <Banner tone="warn" icon="alert" compact>{`Resolve didn’t take the change (${plainError(r.resolve_error)}), so it was rendered instead.`}</Banner>
      ) : null}
      {where ? <p className="caption ca-muted ca-polish__note">{where}</p> : null}
    </div>
  );
}

/** Recurring corrections offered as preset changes (M6.6). Nothing changes until Update. */
function Suggestions({ preset }: { preset: string | null }) {
  const { client } = useDaemon();
  const got = useRpc('polish.suggestions', { preset: preset ?? '' }, { skip: !preset });
  const [gone, setGone] = useState<string[]>([]);
  const [error, setError] = useState<string>();
  const list = (got.data?.suggestions ?? []).filter((x) => !gone.includes(x.id));
  if (!preset || !list.length) return null;
  const top = list[0]!;
  const editable = got.data?.editable ?? false;
  async function act(update: boolean) {
    setError(undefined);
    try {
      if (update) await client.call('presets.update', { slug: preset!, patch: top.patch });
      await client.call('polish.dismiss', { preset: preset!, id: top.id });
      setGone((g) => [...g, top.id]);
    } catch (e) {
      setError(plainError(e instanceof Error ? e.message : String(e)));
    }
  }
  return (
    <Banner
      tone="signal"
      icon="info"
      title={top.text}
      action={
        <div className="ca-row">
          <Button size="sm" variant="ghost" onClick={() => void act(false)}>
            Dismiss
          </Button>
          {editable ? (
            <Button size="sm" variant="primary" onClick={() => void act(true)}>
              Update preset
            </Button>
          ) : null}
        </div>
      }
    >
      {error ??
        `You made this change ${top.evidence} times on edits with this preset.` +
          (editable ? '' : ' It’s a built-in preset: duplicate it in Presets to change it.')}
    </Banner>
  );
}

/** A review pass: one group per noted marker, each planned on its own range, with Apply all. */
function Reviews({ s, reviews, resolveConnected, onRange, onChanged }: {
  s: PolishRangeView;
  reviews: PolishMarker[];
  resolveConnected: boolean;
  onRange: (p: PolishSelect) => void;
  onChanged: () => void;
}) {
  const { client } = useDaemon();
  const [out, setOut] = useState<Record<number, PolishOutcome | { kind: 'error'; text: string } | { kind: 'applied'; version: number }>>({});
  const [planning, setPlanning] = useState(false);
  const [applying, setApplying] = useState(false);

  const planAll = useCallback(async () => {
    setPlanning(true);
    const next: typeof out = {};
    for (const [i, r] of reviews.entries()) {
      try {
        next[i] = await client.call('polish.request', { job: s.job, deliverable: s.deliverable, in: r.in, out: r.out, text: r.note });
      } catch (e) {
        next[i] = { kind: 'error', text: plainError(e instanceof Error ? e.message : String(e)) };
      }
    }
    setOut(next);
    setPlanning(false);
  }, [client, reviews, s.job, s.deliverable]);

  const plans = useMemo(() => Object.entries(out).filter((e): e is [string, Plan] => e[1].kind === 'plan'), [out]);

  const applyAll = useCallback(async () => {
    // One at a time, each on the version the previous one made: re-plan from the current version first.
    setApplying(true);
    for (const [k] of plans) {
      const i = Number(k);
      const r = reviews[i]!;
      try {
        const fresh = await client.call('polish.request', { job: s.job, deliverable: s.deliverable, in: r.in, out: r.out, text: r.note });
        if (fresh.kind !== 'plan') {
          setOut((o) => ({ ...o, [i]: fresh }));
          continue;
        }
        const j = await client.call('polish.apply', { plan_id: fresh.plan_id });
        const end = await waitJob(client, j.id);
        setOut((o) => ({ ...o, [i]: end.state === 'done' ? { kind: 'applied', version: fresh.version } : { kind: 'error', text: plainError(end.error) } }));
      } catch (e) {
        setOut((o) => ({ ...o, [i]: { kind: 'error', text: plainError(e instanceof Error ? e.message : String(e)) } }));
      }
    }
    setApplying(false);
    onChanged();
  }, [client, plans, reviews, s.job, s.deliverable, onChanged]);

  return (
    <Disclosure title={`Review notes (${reviews.length})`} hint="Duration markers with a note, planned one by one" defaultOpen>
      <div className="ca-stack">
        {reviews.map((r, i) => {
          const o = out[i];
          return (
            <section key={`${r.in}-${r.out}`} className="ca-card ca-cardpad ca-polish__review" aria-label={`Review note: ${r.note}`}>
              <div className="ca-section-head">
                <span className="ca-truncate">{`“${r.note}”`}</span>
                <span className="ca-spacer" />
                <Button size="sm" variant="ghost" onClick={() => onRange({ job: s.job, deliverable: s.deliverable, in: r.in, out: r.out })}>
                  Open range
                </Button>
              </div>
              {o?.kind === 'plan' ? (
                <PlanPreview ops={o.lines} range={o.range} version={`v${o.version}`} warning={[...o.warnings, gainWarning(o, resolveConnected)].filter(Boolean).join(' ') || undefined} status="pending" applying={applying} onApply={() => void applyOne(i)} onDiscard={() => setOut((x) => { const y = { ...x }; delete y[i]; return y; })} />
              ) : o?.kind === 'ask' ? (
                <ChatMessage role="editor">{`${o.question} Open the range to answer.`}</ChatMessage>
              ) : o?.kind === 'say' || o?.kind === 'error' ? (
                <ChatMessage role="editor">{o.text}</ChatMessage>
              ) : o?.kind === 'applied' ? (
                <Badge tone="signal" icon="check">{`Applied as v${o.version}`}</Badge>
              ) : null}
            </section>
          );
        })}
        <div className="ca-actions">
          <Button onClick={() => void planAll()} loading={planning} disabled={applying}>
            Plan all notes
          </Button>
          <Button variant="primary" onClick={() => void applyAll()} loading={applying} disabled={!plans.length || planning}>
            {plans.length ? `Apply all ${plans.length}` : 'Apply all'}
          </Button>
        </div>
      </div>
    </Disclosure>
  );

  async function applyOne(i: number) {
    const o = out[i];
    if (o?.kind !== 'plan') return;
    setApplying(true);
    try {
      const j = await client.call('polish.apply', { plan_id: o.plan_id });
      const end = await waitJob(client, j.id);
      setOut((x) => ({ ...x, [i]: end.state === 'done' ? { kind: 'applied', version: o.version } : { kind: 'error', text: plainError(end.error) } }));
    } catch (e) {
      setOut((x) => ({ ...x, [i]: { kind: 'error', text: plainError(e instanceof Error ? e.message : String(e)) } }));
    } finally {
      setApplying(false);
      onChanged();
    }
  }
}

async function waitJob(client: ReturnType<typeof useDaemon>['client'], id: string): Promise<Job> {
  for (;;) {
    const list = await client.call('jobs.list', { limit: 20 });
    const j = list.find((x) => x.id === id);
    if (j && (j.state === 'done' || j.state === 'failed' || j.state === 'cancelled')) return j;
    await new Promise((r) => setTimeout(r, 400));
  }
}

/** "Fill this slot" markers: say what goes there, and the plan finds it. */
function Slots({ s, slots, onRange }: { s: PolishRangeView; slots: PolishSlot[]; onRange: (p: PolishSelect) => void }) {
  return (
    <Disclosure title={`Slots to fill (${slots.length})`} hint="Inserts it couldn’t find with confidence">
      <div className="ca-stack">
        {slots.map((slot) => (
          <SlotRow key={slot.id} s={s} slot={slot} onRange={onRange} />
        ))}
      </div>
    </Disclosure>
  );
}

function SlotRow({ s, slot, onRange }: { s: PolishRangeView; slot: PolishSlot; onRange: (p: PolishSelect) => void }) {
  const inside = slot.in < s.range.out && slot.out > s.range.in;
  return (
    <div className="ca-card ca-cardpad">
      <span className="ca-clamp">{slot.note.replace(/^Fill this slot: /, '')}</span>
      {inside ? (
        <p className="caption ca-muted ca-polish__note">{'It’s in this range: ask for it below, like “fill this slot with a photo of Lisbon”.'}</p>
      ) : (
        <Button size="sm" onClick={() => onRange({ job: s.job, deliverable: s.deliverable, in: slot.in, out: slot.out, targets: [slot.id] })}>
          Open this slot
        </Button>
      )}
    </div>
  );
}

function Versions({ job, deliverable, versions, onChanged }: { job: string; deliverable: string; versions: PolishVersion[]; onChanged: () => void }) {
  const { client } = useDaemon();
  const [error, setError] = useState<string>();
  if (!versions.length) return null;
  return (
    <div className="ca-stack ca-polish__versions">
      <span className="heading">Versions</span>
      <VersionList
        versions={versionRows(versions)}
        onRevert={async (id) => {
          setError(undefined);
          try {
            await client.call('polish.revert', { job, deliverable, version: Number(id.replace(/^v/, '')) });
            onChanged();
          } catch (e) {
            setError(`Couldn’t go back: ${plainError(e instanceof Error ? e.message : String(e))}`);
          }
        }}
      />
      {error ? <Banner tone="danger" icon="alert" compact>{error}</Banner> : null}
    </div>
  );
}

