import { useEffect, useState } from 'react';
import { host } from '../api/host';
import { useDaemon, useRpc } from '../app/daemon';
import { plainError } from '../app/format';
import { EditResult } from '../ui';
import { Player } from './Player';
import type { ResultPart, ResultView } from './types';

export interface ResultProps {
  part: ResultPart;
  view: ResultView;
  enter: boolean;
  quiet?: boolean;
  /** Make the video of a version that only has a timeline. */
  onRender: () => void;
}

/** A finished edit. With Resolve open its main button opens it there, otherwise it plays, right here. */
export function Result({ part, view, enter, quiet, onRender }: ResultProps) {
  const { client } = useDaemon();
  const resolve = useRpc('resolve.status', undefined, { intervalMs: 5000 });
  const [opening, setOpening] = useState<string>();
  const [said, setSaid] = useState<string>();
  const jobs = useRpc('jobs.list', { limit: 20 }, { onEvents: true, skip: !opening, intervalMs: opening ? 1500 : undefined });
  const job = opening ? jobs.data?.find((j) => j.id === opening) : undefined;
  const busy = !!opening && (!job || job.state === 'queued' || job.state === 'running');
  const note =
    said ??
    (job?.state === 'done' ? `${String(job.result?.timeline ?? view.timeline)} is open in Resolve.`
    : job?.state === 'failed' ? `Couldn’t open it in Resolve: ${plainError(job.error)}`
    : undefined);
  const h = host();
  const video = view.video;
  const [playing, setPlaying] = useState(false);
  const [asked, setAsked] = useState(false); // Play was pressed before there was a video, which is being made
  useEffect(() => {
    if (!asked || !video) return;
    setAsked(false);
    setPlaying(true);
  }, [asked, video]);
  const elsewhere = () => {
    setPlaying(false);
    const failed = () => setSaid('Couldn’t play it. The video may have been moved.');
    if (video && h?.openPath) h.openPath(video).catch(failed);
    else failed();
  };
  const play =
    !h?.videoUrl && !h?.openPath ? undefined
    : () => {
        setSaid(undefined);
        if (!video) {
          onRender(); // pressed again, the engine knows it's on it, or tries again when that failed
          setAsked(true);
        } else if (h.videoUrl) setPlaying((on) => !on);
        else elsewhere();
      };
  const openInResolve = async () => {
    setSaid(undefined);
    try {
      setOpening((await client.call('edit.resolve', { job: part.job, deliverable: part.deliverable, version: part.version })).id);
    } catch (e) {
      setSaid(`Couldn’t open it in Resolve: ${plainError(e instanceof Error ? e.message : String(e))}`);
    }
  };
  const connected = resolve.data?.state === 'connected';
  return (
    <div className="ca-chat__result">
      <EditResult
        enter={enter}
        quiet={quiet}
        title={view.title}
        range={view.range}
        duration={view.duration}
        aspect={view.aspect}
        thumbnail={view.thumbnail ?? undefined}
        match={view.match ?? undefined}
        openLabel={connected ? 'Open in Resolve' : playing ? 'Close the video' : 'Play'}
        opening={busy}
        onPlay={play}
        onOpen={connected ? () => void openInResolve() : play}
        onReveal={
          video
            ? () => void client.call('files.reveal', { path: video }).catch(() => setSaid('Couldn’t find that video. It may have been moved.'))
            : undefined
        }
      />
      {playing && video ? <Player video={video} title={view.title} aspect={view.aspect} onFail={elsewhere} /> : null}
      {note ? (
        <p className="caption ca-muted" role="status">
          {note}
        </p>
      ) : null}
    </div>
  );
}
