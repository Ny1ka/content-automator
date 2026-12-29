import { useEffect, useRef, useState } from 'react';
import type { Job, PresetDetail } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { plainError } from '../app/format';
import { LEARN_STAGES } from '../jobs/mapJob';
import { Badge, Banner, Button, Disclosure, Progress, SettingsSection, type Stage, Stages } from '../legacy';
import { shortDate } from './format';
import { insertRules, learnedRows, type LearnedRow } from './learned';

type Act = <T>(what: string, fn: () => Promise<T>) => Promise<T | undefined>;

/** Learn Style in a preset's detail (design/proposals/LearnStyle.md): start it, follow the job, show what it learned. */
export function LearnStyle({ p, act, onLearned }: { p: PresetDetail; act: Act; onLearned: () => Promise<void> }) {
  const { client } = useDaemon();
  const active = useRpc('jobs.list', { states: ['queued', 'running'] }, { onEvents: true });
  const job = (active.data ?? []).find((j) => j.kind === 'learn' && j.params.slug === p.slug && (j.state === 'queued' || j.state === 'running'));
  const [failed, setFailed] = useState<string>();
  const last = useRef<string>();

  // When this preset's job leaves the active list, reload the preset and say if it failed.
  useEffect(() => {
    if (job) {
      last.current = job.id;
      return;
    }
    const id = last.current;
    if (!id) return;
    last.current = undefined;
    void (async () => {
      const recent = await act('check the learn job', () => client.call('jobs.list', { limit: 20 }));
      const done = recent?.find((j) => j.id === id);
      setFailed(done?.state === 'failed' ? plainError(done.error) : undefined);
      await onLearned();
    })();
  }, [job, act, client, onLearned]);

  const files = p.references.filter((r) => r.kind === 'file').length;
  const links = p.references.length - files;
  const l = p.learning ?? null;

  const head = job ? (
    <Button size="sm" variant="ghost" disabled={job.cancel_requested} onClick={() => void act('cancel learning', () => client.call('jobs.cancel', { id: job.id }))}>
      {job.cancel_requested ? 'Cancelling' : 'Cancel'}
    </Button>
  ) : (
    <Button
      size="sm"
      variant={l ? 'secondary' : 'primary'}
      icon={l ? 'refresh' : 'sliders'}
      disabled={!p.references.length}
      onClick={async () => {
        setFailed(undefined);
        const j = await act('start learning', () => client.call('presets.learn', { slug: p.slug }));
        if (j) await active.reload();
      }}
    >
      {l ? 'Re-learn' : 'Learn style'}
    </Button>
  );

  return (
    <section className="ca-stack ca-learn" aria-label="Learn style">
      <div className="ca-section-head">
        <span className="title">Learn style</span>
        <span className="ca-spacer" />
        {head}
      </div>
      {failed ? (
        <Banner tone="danger" icon="alert" compact>
          {`Learning stopped: ${failed}`}
        </Banner>
      ) : null}
      {job ? <Learning job={job} /> : l ? <Learned p={p} act={act} /> : <Before files={p.references.length} />}
      {!job && links ? (
        <Banner tone="neutral" icon="download" compact>
          {`Learning downloads ${links === 1 ? 'the link' : `the ${links} links`} at 720p to measure ${links === 1 ? 'it' : 'them'}. The copies are listed under Settings › Storage.`}
        </Banner>
      ) : null}
    </section>
  );
}

function Before({ files }: { files: number }) {
  return (
    <p className="caption ca-muted">
      {files
        ? `${files} reference${files === 1 ? '' : 's'} to learn from. Learning measures each one on this Mac: a few minutes each the first time, seconds after that.`
        : 'Add a reference video, as a file or a link, to learn its style.'}
    </p>
  );
}

function Learning({ job }: { job: Job }) {
  const key = job.stage?.split(':')[1] ?? null;
  const cur = LEARN_STAGES.findIndex(([k]) => k === key);
  const stages: Stage[] = LEARN_STAGES.map(([, name], i) => ({
    name,
    status: i < cur ? 'done' : i === cur && job.state === 'running' ? 'active' : 'pending',
  }));
  const reading = key === 'measure' ? job.stage?.split(':')[2] : undefined;
  return (
    <>
      <Progress
        value={Math.round(job.progress * 100)}
        label={job.state === 'queued' ? 'Queued' : (LEARN_STAGES[cur]?.[1] ?? 'Starting')}
        detail={reading ? `Reading ${reading}` : undefined}
      />
      <Stages stages={stages} />
      <p className="caption ca-muted">It also shows in Jobs. You can close the panel; it keeps going.</p>
    </>
  );
}

function Learned({ p, act }: { p: PresetDetail; act: Act }) {
  const { client } = useDaemon();
  const l = p.learning;
  if (!l) return null;
  const { always, varies, choices } = learnedRows(l);
  const rules = insertRules(l);
  const skipped = p.references.length - l.references;
  return (
    <>
      <p className="caption ca-muted">
        {`Learned from ${l.references} of ${p.references.length} reference${p.references.length === 1 ? '' : 's'}, ${shortDate(l.learned)}.`}
        {skipped > 0 ? ` ${skipped} ${skipped === 1 ? 'wasn’t' : 'weren’t'} measured.` : ''}
      </p>
      <Disclosure title="What it learned" hint={rules.length ? 'What stays the same, what varies, and the inserted media' : 'What stays the same and what varies'}>
      <SettingsSection title={l.references < 2 ? 'Learned values' : 'Always the same'} hint={l.references < 2 ? 'Add more references to see what stays the same.' : 'What every reference does: the preset holds these tightly.'}>
        {always.map((r) => (
          <ValueRow key={r.path} r={r} />
        ))}
        {choices.length ? <p className="body">{choices.join(' · ')}</p> : null}
      </SettingsSection>
      {varies.length ? (
        <SettingsSection title="Changes from video to video" hint="The preset uses the middle value and allows the range.">
          {varies.map((r) => (
            <ValueRow key={r.path} r={r} />
          ))}
        </SettingsSection>
      ) : null}
      {rules.length ? (
        <SettingsSection title="Inserted media" hint="What the references cut in, and when.">
          <ul className="ca-learn__rules" aria-label="Insert rules">
            {rules.map((r) => (
              <li key={r.trigger} className="ca-learn__rule">
                <span>{r.trigger}</span>
                <span className="ca-learn__arrow" aria-hidden="true">
                  →
                </span>
                <span className="ca-learn__media">{r.media}</span>
                <span className="ca-spacer" />
                <Badge>{r.share}</Badge>
              </li>
            ))}
          </ul>
        </SettingsSection>
      ) : null}
      </Disclosure>
      {p.report ? (
        <div className="ca-row">
          <Button size="sm" icon="image" onClick={() => void act('open the style report', () => client.call('presets.openReport', { slug: p.slug }))}>
            Open style report
          </Button>
        </div>
      ) : null}
    </>
  );
}

function ValueRow({ r }: { r: LearnedRow }) {
  return (
    <div className="ca-learn__val">
      <div className="ca-learn__valtext">
        <span className="body">{r.label}</span>
        <span className="caption ca-muted">{r.range}</span>
      </div>
      <span className="timecode ca-learn__num">{r.value}</span>
    </div>
  );
}
