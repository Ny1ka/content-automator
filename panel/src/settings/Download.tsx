import { useState, type ReactNode } from 'react';
import { useDaemon, useRpc } from '../app/daemon';
import { fmtEta, plainError } from '../app/format';
import { Banner, Button, Progress, SettingRow } from '../ui';

export interface DownloadProps {
  label: string;
  /** What it's for, said before and after it's here. */
  hint: ReactNode;
  /** "6.8 GB" */
  size: string;
  here: boolean;
  /** The job that gets it, and the method that starts that job. */
  kind: 'tier2.install' | 'speech.install' | 'clip.install';
  method: 'ai.installTier2' | 'ai.installSpeech' | 'media.installClip';
  /** What the row holds once it's here (a switch, a badge). */
  children: ReactNode;
  onChange?: () => void;
}

const JUST_NOW_MS = 600_000;

/** Something that can be downloaded: the button, then how far it is and a way to stop it until the job is over (the
 * files can all be there before that), then its own control. */
export function Download({ label, hint, size, here, kind, method, children, onChange }: DownloadProps) {
  const { client } = useDaemon();
  const jobs = useRpc('jobs.list', { kind, limit: 5 }, { onEvents: true });
  const [error, setError] = useState<string>();
  const mine = jobs.data ?? [];
  const job = mine.find((j) => j.state === 'running' || j.state === 'queued');
  const failed = !job && !here ? mine.find((j) => j.state === 'failed' && j.updated_at * 1000 > Date.now() - JUST_NOW_MS) : undefined;
  const run = async (what: () => Promise<unknown>) => {
    setError(undefined);
    try {
      await what();
      jobs.reload();
      onChange?.();
    } catch (e) {
      setError(plainError(e instanceof Error ? e.message : String(e)));
    }
  };
  const problem = error ?? (failed ? `The download stopped: ${plainError(failed.error)}` : undefined);
  return (
    <>
      <SettingRow
        label={label}
        hint={here ? hint : <>{`${size} · `}{hint}</>}
        control={
          job ? (
            <Button size="sm" aria-label={`Stop downloading ${label}`} disabled={job.cancel_requested} onClick={() => void run(() => client.call('jobs.cancel', { id: job.id }))}>
              Stop
            </Button>
          ) : here ? children : (
            <Button size="sm" icon="download" aria-label={`Download ${label}`} onClick={() => void run(() => client.call(method))}>
              Download
            </Button>
          )
        }
      />
      {job ? <Progress value={Math.round(job.progress * 100)} label={job.state === 'queued' ? 'Waiting to start' : 'Downloading'} detail={fmtEta(job.eta_s)} /> : null}
      {problem ? (
        <Banner tone="danger" icon="alert" compact>
          {problem}
        </Banner>
      ) : null}
    </>
  );
}
