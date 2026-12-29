import { useState, type ReactNode } from 'react';
import type { Job, Settings, SettingsPatch } from '../api/types';
import { FolderField } from '../app/FolderField';
import { useDaemon, useRpc } from '../app/daemon';
import { fmtEta, plainError } from '../app/format';
import { Badge, Banner, Button, PresetCard, Progress, Stages, type Stage } from '../legacy';

const STEPS = ['Resolve', 'Folders', 'Models'];

export interface FirstRunProps {
  settings: Settings;
  onSettings: (patch: SettingsPatch) => Promise<void> | void;
}

/** Shown once in place of the tabs: Resolve → folders → optional model, then a preset to start from. */
export function FirstRun({ settings, onSettings }: FirstRunProps) {
  const [step, setStep] = useState(0);
  const next = () => setStep((s) => s + 1);
  const back = () => setStep((s) => Math.max(0, s - 1));
  return (
    <div className="ca-fr">
      {step < STEPS.length ? <Counter step={step} /> : null}
      {step === 0 ? <ResolveStep onNext={next} onHeadless={async () => { await onSettings({ headless: true }); next(); }} /> : null}
      {step === 1 ? <FoldersStep settings={settings} onSettings={onSettings} onBack={back} onNext={next} /> : null}
      {step === 2 ? <ModelStep onNext={next} /> : null}
      {step === 3 ? <PresetStep settings={settings} onSettings={onSettings} /> : null}
    </div>
  );
}

function Counter({ step }: { step: number }) {
  const stages: Stage[] = STEPS.map((name, i) => ({ name, status: i < step ? 'done' : i === step ? 'active' : 'pending' }));
  return (
    <div className="ca-fr__counter">
      <span className="caption ca-muted">{`Step ${step + 1} of ${STEPS.length}`}</span>
      <Stages stages={stages} />
    </div>
  );
}

function ResolveStep({ onNext, onHeadless }: { onNext: () => void; onHeadless: () => void }) {
  const st = useRpc('resolve.status', undefined, { intervalMs: 3000 });
  const s = st.data;
  return (
    <>
      <h1 className="title">Connect to DaVinci Resolve</h1>
      <p className="body ca-muted">Content Automator builds your edits as Resolve timelines, in the project you have open.</p>
      {s?.state === 'connected' ? (
        <>
          <div className="ca-card ca-cardpad">
            <div className="ca-row">
              <Badge tone="signal" icon="check">
                Connected
              </Badge>
              <span className="body">{`${s.product ?? 'DaVinci Resolve'} ${s.version ?? ''}`.trim()}</span>
            </div>
            <span className="caption ca-muted">{s.project ? `Scripting is on. Project: ${s.project}` : 'Scripting is on. Open or create a project to build into.'}</span>
          </div>
          <div className="ca-actions">
            <Button variant="primary" size="lg" onClick={onNext}>
              Continue
            </Button>
          </div>
        </>
      ) : s ? (
        <>
          <Banner tone="danger" icon="alert" title={s.state === 'missing' ? 'DaVinci Resolve Studio isn’t installed' : 'Can’t reach DaVinci Resolve'}>
            {s.state === 'missing'
              ? 'Install Resolve Studio 21.1 or later. Or keep going headless: jobs still run and you can build timelines later.'
              : 'Open Resolve Studio 21.1 or later and check that Preferences › System › General › External scripting is set to Local. Or keep going headless: jobs still run and you can build timelines later.'}
          </Banner>
          <div className="ca-actions">
            <Button variant="primary" size="lg" icon="refresh" loading={st.loading} onClick={st.reload}>
              Check again
            </Button>
            <Button size="lg" variant="ghost" onClick={onHeadless}>
              Keep going headless
            </Button>
          </div>
        </>
      ) : (
        <p className="caption ca-muted">Checking for Resolve…</p>
      )}
    </>
  );
}

function FoldersStep({ settings, onSettings, onBack, onNext }: FirstRunProps & { onBack: () => void; onNext: () => void }) {
  const vods = useRpc('folders.inspect', { path: settings.folders.vods });
  const found = vods.data
    ? vods.data.exists
      ? `Found ${vods.data.videos} recording${vods.data.videos === 1 ? '' : 's'} here`
      : 'This folder doesn’t exist yet'
    : undefined;
  return (
    <>
      <h1 className="title">Choose your folders</h1>
      <p className="body ca-muted">You can change these later in Settings.</p>
      <div className="ca-stack">
        <FolderField id="fr-vods" label="VODs" hint={found} value={settings.folders.vods} onChange={(p) => onSettings({ folders: { vods: p } })} />
        <FolderField id="fr-lib" label="Media library" hint="Your SFX, images and music for edits" value={settings.folders.library} onChange={(p) => onSettings({ folders: { library: p } })} />
        <FolderField id="fr-out" label="Renders" value={settings.folders.renders} onChange={(p) => onSettings({ folders: { renders: p } })} />
      </div>
      <div className="ca-actions">
        <Button size="lg" variant="ghost" onClick={onBack}>
          Back
        </Button>
        <Button variant="primary" size="lg" onClick={onNext}>
          Continue
        </Button>
      </div>
    </>
  );
}

function ModelStep({ onNext }: { onNext: () => void }) {
  const ai = useRpc('ai.status', undefined, { onEvents: true });
  const jobs = useRpc('jobs.list', { limit: 20 }, { onEvents: true });
  const t1 = ai.data?.tier1;
  const running = (kind: string) => jobs.data?.find((j) => j.kind === kind && (j.state === 'running' || j.state === 'queued'));
  const busy = !!running('speech.install') || !!running('tier2.install');
  const allIn = !!ai.data?.speech?.available && !!ai.data?.tier2.available;
  const reload = () => {
    jobs.reload();
    ai.reload();
  };
  return (
    <>
      <h1 className="title">Download the models</h1>
      {t1 ? (
        t1.available ? (
          <Banner tone="signal" icon="check" compact>
            Apple on-device model: available. Most tasks already work.
          </Banner>
        ) : (
          <Banner tone="neutral" icon="info" compact>
            The Apple on-device model isn’t available on this Mac, so the Qwen download does more of the work.
          </Banner>
        )
      ) : null}
      {ai.data?.speech ? (
        <ModelCard
          name={ai.data.speech.name}
          sizeGb={ai.data.speech.size_gb ?? 1.5}
          available={ai.data.speech.available}
          kind="speech.install"
          method="ai.installSpeech"
          jobs={jobs.data}
          onChange={reload}
        >
          Turns what you say into text, for finding moments and for captions. Without it, it downloads during your first index.
        </ModelCard>
      ) : null}
      <ModelCard
        name="Qwen3.5 2B"
        sizeGb={ai.data?.tier2.size_gb ?? 2.4}
        available={!!ai.data?.tier2.available}
        kind="tier2.install"
        method="ai.installTier2"
        jobs={jobs.data}
        onChange={reload}
      >
        Lets the editor read video frames and screenshots, and backs up the Apple model.
      </ModelCard>
      <p className="caption ca-muted">One-time downloads. They stay on this Mac and never send your video anywhere.</p>
      <div className="ca-actions">
        <Button variant={allIn || busy ? 'primary' : 'ghost'} size="lg" onClick={onNext}>
          {allIn ? 'Continue' : busy ? 'Continue in background' : 'Skip for now'}
        </Button>
      </div>
    </>
  );
}

function ModelCard({ name, sizeGb, available, kind, method, jobs, onChange, children }: {
  name: string;
  sizeGb: number;
  available: boolean;
  kind: string;
  method: 'ai.installSpeech' | 'ai.installTier2';
  jobs: Job[] | undefined;
  onChange: () => void;
  children: ReactNode;
}) {
  const { client } = useDaemon();
  const [error, setError] = useState<string>();
  const job = jobs?.find((j) => j.kind === kind && (j.state === 'running' || j.state === 'queued'));
  const failed = !job ? jobs?.find((j) => j.kind === kind && j.state === 'failed' && j.updated_at * 1000 > Date.now() - 600_000) : undefined;
  const size = `${sizeGb} GB`;
  async function download() {
    setError(undefined);
    try {
      await client.call(method);
      onChange();
    } catch (e) {
      setError(plainError(e instanceof Error ? e.message : String(e)));
    }
  }
  return (
    <section className="ca-card ca-cardpad" aria-label={name}>
      <div className="ca-row">
        <span className="heading">{name}</span>
        <span className="ca-spacer" />
        <span className="timecode">{size}</span>
      </div>
      <span className="body ca-muted">{children}</span>
      {available ? (
        <Badge tone="signal" icon="check">
          Downloaded
        </Badge>
      ) : job ? (
        <>
          <Progress value={Math.round(job.progress * 100)} label="Downloading" detail={fmtEta(job.eta_s) ?? 'This can take a few minutes'} />
          <div className="ca-row">
            <Button size="sm" variant="ghost" onClick={() => void client.call('jobs.cancel', { id: job.id }).then(onChange)}>
              Cancel download
            </Button>
          </div>
        </>
      ) : (
        <div className="ca-row">
          <Button icon="download" onClick={() => void download()}>
            {`Download ${size}`}
          </Button>
        </div>
      )}
      {failed || error ? (
        <Banner tone="danger" icon="alert" compact>
          {`The download stopped: ${error ?? plainError(failed?.error)}. Try again, or skip and download it later in Settings.`}
        </Banner>
      ) : null}
    </section>
  );
}

const PRESETS = [
  { id: 'shorts_9x16', name: 'Vertical short', aspect: '9:16' },
  { id: 'shorts_1x1', name: 'Square short', aspect: '1:1' },
] as const;

function PresetStep({ settings, onSettings }: FirstRunProps) {
  const [pick, setPick] = useState<Settings['default_preset']>(settings.default_preset);
  const chosen = PRESETS.find((p) => p.id === pick);
  return (
    <>
      <h1 className="title">Make your first preset</h1>
      <p className="body ca-muted">A preset is a style for your edits: aspect, zooms, captions, pacing. You don’t need one: with none picked, your words decide. Or start from a built-in one; learning a style from videos you like comes in a later version.</p>
      <div className="ca-list" role="group" aria-label="Built-in presets">
        {PRESETS.map((p) => (
          <PresetCard key={p.id} name={p.name} aspect={p.aspect} refs={0} learned="Built in" selected={pick === p.id} onClick={() => setPick(p.id)} />
        ))}
      </div>
      <div className="ca-actions">
        <Button variant="primary" size="lg" onClick={() => void onSettings({ default_preset: pick, first_run_done: true })}>
          {chosen ? `Use ${chosen.name}` : 'Start with no style'}
        </Button>
      </div>
    </>
  );
}
