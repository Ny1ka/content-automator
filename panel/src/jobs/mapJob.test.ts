import { job } from '../../tests/fakeDaemon';
import { jobTitle, mapJob, sortJobs } from './mapJob';

describe('mapJob', () => {
  it('maps a running index job to stages, progress and ETA', () => {
    const m = mapJob(job({ id: 'a', state: 'running', stage: 'index:shots', progress: 0.642, eta_s: 360 }));
    expect(m.title).toBe('Index · 2026-12-18 stream.mp4');
    expect(m.status).toBe('running');
    expect(m.progress).toBe(64);
    expect(m.stage).toBe('Finding cuts');
    expect(m.eta).toBe('6 min left');
    expect(m.stages?.map((s) => `${s.name}:${s.status}`)).toEqual(['Prepare:done', 'Listen:done', 'Watch:active', 'Understand:pending']);
  });

  it('says what failed in plain words, and marks the failed stage', () => {
    const m = mapJob(job({ id: 'b', state: 'failed', stage: 'index:audio', error: 'RuntimeError: ffmpeg could not read the file\nTraceback…' }));
    expect(m.meta).toBe('ffmpeg could not read the file');
    expect(m.stages?.[0]).toEqual({ name: 'Prepare', status: 'failed' });
  });

  it('labels the model download and finished jobs', () => {
    expect(mapJob(job({ id: 'c', kind: 'tier2.install', params: {}, state: 'running', stage: 'tier2:model', progress: 0.5 })).stages?.map((s) => s.status)).toEqual(['done', 'done', 'active']);
    const now = 1_797_700_000 * 1000;
    const done = mapJob(job({ id: 'd', state: 'done' }), now);
    expect(done.meta).toMatch(/^Finished /);
    expect(done.stages).toBeUndefined(); // finished and queued jobs are one line
    expect(mapJob(job({ id: 'q', state: 'queued' })).stages).toBeUndefined();
    expect(mapJob(job({ id: 'e', state: 'queued', cancel_requested: true })).meta).toBe('Cancelling');
  });

  it('sorts running, queued, failed, done and hides cancelled', () => {
    const order = sortJobs([
      job({ id: 'done', state: 'done' }),
      job({ id: 'x', state: 'cancelled' }),
      job({ id: 'fail', state: 'failed' }),
      job({ id: 'q', state: 'queued' }),
      job({ id: 'run', state: 'running' }),
    ]).map((j) => j.id);
    expect(order).toEqual(['run', 'q', 'fail', 'done']);
  });

  it('maps build stages from the compiler and shows held jobs as paused', () => {
    const b = mapJob(job({ id: 'b', kind: 'build', params: { vod: '/m/s.mp4', candidate: 3 }, state: 'running', stage: 'build:V4 captions', progress: 0.7 }));
    expect(b.title).toBe('Build · clip 3 · s.mp4');
    expect(b.stages?.map((s) => s.status)).toEqual(['done', 'active', 'pending']);
    const held = mapJob(job({ id: 'h', state: 'running', stage: 'index:audio', progress: 0.1 }), Date.now(), true);
    expect(held.status).toBe('paused');
    expect(held.meta).toBe('Paused while you’re live');
  });

  it('maps a learn job to its preset and stages', () => {
    const m = mapJob(job({ id: 'l', kind: 'learn', params: { slug: 'kai', name: 'Kai’s reels' }, state: 'running', stage: 'learn:measure:captions', progress: 0.4 }));
    expect(m.title).toBe('Learn style · Kai’s reels');
    expect(m.stage).toBe('Measure references');
    expect(m.stages?.map((s) => s.status)).toEqual(['active', 'pending', 'pending', 'pending', 'pending']);
  });

  it('says the style score of a finished build, and what to look at', () => {
    const style = { score: 74, measured: true, off: ['Zooms per minute', 'Cuts per minute'], issues: [], warnings: [], retries: 1 };
    const done = job({ id: 'b', kind: 'build', state: 'done', result: { target: 'ffmpeg', deliverables: [{ timeline: null, headless: false, style }] } });
    expect(mapJob(done, done.updated_at * 1000).meta).toMatch(/rendered with FFmpeg · style 74 · zooms per minute out of range \(\+1\)$/);
    const bad = { ...done, result: { deliverables: [{ timeline: null, headless: false, style: { ...style, issues: ['Black for 0.5 s'] } }] } };
    expect(mapJob(bad, done.updated_at * 1000).meta).toMatch(/style 74 · 1 problem to fix$/);
  });

  it('says how many slots a build left to fill and that credits were saved', () => {
    const slot = { query: 'Lisbon', line: 'this is Lisbon', start_s: 2.1 };
    const inserts = { placed: 2, slots: [slot], credits_file: '/r/c01.credits.txt' };
    const done = job({ id: 'b', kind: 'build', state: 'done', result: { deliverables: [{ timeline: null, headless: false, inserts }, { timeline: null, headless: false, inserts: { placed: 0, slots: [slot], credits_file: null } }] } });
    expect(mapJob(done, done.updated_at * 1000).meta).toMatch(/rendered with FFmpeg · 2 slots to fill · credits saved$/);
    expect(jobTitle(job({ id: 'c', kind: 'clip.install', params: {} }))).toBe('Download · picture search');
    expect(jobTitle(job({ id: 'l', kind: 'library.scan', params: {} }))).toBe('Scan · media library');
  });
});
