import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RpcClient } from '../api/rpc';
import { fakePolish, fakeState, learnedPreset, fakeWebSocketClass, polishRange, type FakeState } from '../../tests/fakeDaemon';
import { App } from '../app/App';
import { gainWarning, parseTs, planSay, versionRows } from './format';

function mount(st: FakeState) {
  window.location.hash = '#/tabs/edit'; // the old screens are behind Settings
  const WS = fakeWebSocketClass(st);
  const client = new RpcClient(async () => ({ url: 'ws://127.0.0.1:1', token: 't' }), { WebSocket: WS as unknown as typeof WebSocket });
  render(<App client={client} />);
}

async function openPolish(st: FakeState) {
  mount(st);
  await userEvent.click(await screen.findByRole('tab', { name: 'Polish' }));
}

async function ask(text: string) {
  const box = await screen.findByRole('textbox', { name: 'Polish request' });
  await userEvent.type(box, `${text}{Enter}`);
}

const calls = (st: FakeState, m: string) => st.calls.filter((c) => c.method === m);

describe('Polish tab', () => {
  it('asks for a range when Resolve has none, and reads the selection again', async () => {
    const st = fakeState();
    st.polish.selection = { state: 'offline' };
    await openPolish(st);
    expect(await screen.findByText('Nothing to polish')).toBeInTheDocument();
    const before = calls(st, 'polish.selection').length;
    st.polish.selection = { state: 'ok', ...polishRange(), reviews: [], slots: [] };
    await userEvent.click(screen.getByRole('button', { name: 'Read selection' }));
    expect(await screen.findByText('funny_short · v3')).toBeInTheDocument();
    expect(calls(st, 'polish.selection').length).toBeGreaterThan(before);
  });

  it('says when the timeline is not one it built', async () => {
    const st = fakeState();
    st.polish.selection = { state: 'not_ours', timeline: 'Timeline 1' };
    await openPolish(st);
    expect(await screen.findByText('This timeline wasn’t built here')).toBeInTheDocument();
    expect(screen.getByText(/“Timeline 1” has no edit to polish/)).toBeInTheDocument();
  });

  it('plans a change on the clicked items, holds the composer, and applies it as the next version', async () => {
    const st = fakeState();
    await openPolish(st);
    expect(await screen.findByText('Range 0:04.00–0:19.00')).toBeInTheDocument();
    const chip = screen.getByRole('button', { name: /^zoom_0014\s*1\.25×$/ });
    await userEvent.click(chip);
    expect(chip).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('1 item')).toBeInTheDocument();

    await ask('no zoom here');
    const plan = await screen.findByRole('region', { name: 'Plan preview' });
    expect(within(plan).getByText('Plan · 2 changes')).toBeInTheDocument();
    expect(screen.getByText('2 changes, all inside the range. Nothing else in the edit moves.')).toBeInTheDocument();
    expect(calls(st, 'polish.request')[0]!.params).toMatchObject({ job: 'job_ranking', deliverable: 'funny_short', in: 240, out: 1140, targets: ['zoom_0014'], text: 'no zoom here' });
    expect(screen.getByRole('textbox', { name: 'Polish request' })).toBeDisabled();
    expect(screen.getByPlaceholderText('Apply or discard the plan to continue')).toBeInTheDocument();

    await userEvent.click(within(plan).getByRole('button', { name: 'Apply as v4' }));
    expect(await within(plan).findByText('Applied as v4')).toBeInTheDocument();
    expect(calls(st, 'polish.apply')[0]!.params.plan_id).toMatch(/^p\d+/);
    expect(await screen.findByText('funny_short_v4 is open in Resolve.')).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Versions' })).getAllByRole('listitem')).toHaveLength(4));
  });

  it('discards a plan and lets you ask again', async () => {
    const st = fakeState();
    await openPolish(st);
    await ask('no zoom here');
    const plan = await screen.findByRole('region', { name: 'Plan preview' });
    await userEvent.click(within(plan).getByRole('button', { name: 'Discard' }));
    expect(await screen.findByText('Discarded. Nothing changed.')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Plan preview' })).toBeNull();
    expect(screen.getByRole('textbox', { name: 'Polish request' })).toBeEnabled();
    expect(calls(st, 'polish.discard')).toHaveLength(1);
  });

  it('answers a clarifying question with one click, and shows refusals as replies', async () => {
    const st = fakeState();
    await openPolish(st);
    await ask('make it bigger');
    expect(await screen.findByText('Bigger: the captions or the zoom?')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'The zoom' }));
    expect(calls(st, 'polish.request').map((c) => c.params.text)).toEqual(['make it bigger', 'The zoom']);
    await userEvent.click(within(await screen.findByRole('region', { name: 'Plan preview' })).getByRole('button', { name: 'Discard' }));
    await ask('add a vine boom');
    expect(await screen.findByText(/no “vine boom” in your sound library/)).toBeInTheDocument();
  });

  it('warns before a volume change goes to Resolve, which can’t script clip volume', async () => {
    const st = fakeState();
    await openPolish(st);
    await ask('turn the music down');
    expect(await screen.findByText(/Resolve can’t change clip volume from a script/)).toBeInTheDocument();
  });

  it('says when hand edits in Resolve were kept, or when the polish went to a fresh timeline', async () => {
    const st = fakeState();
    st.polish.applyExtra = { reconciled: 4, version: 5, timeline: 'funny_short_v5' };
    await openPolish(st);
    await ask('no zoom here');
    await userEvent.click(within(await screen.findByRole('region', { name: 'Plan preview' })).getByRole('button', { name: /Apply as/ }));
    expect(await screen.findByText('Kept your hand edits in Resolve as v4, then applied this on top.')).toBeInTheDocument();
  });

  it('offers a preset change from repeated corrections and only changes the preset on Update', async () => {
    const st = fakeState();
    st.presets.push(learnedPreset());
    st.polish.selection = { state: 'ok', ...polishRange({ preset: 'funny_short' }), reviews: [], slots: [] };
    st.polish.suggestions = [{ id: 'zoom.down', text: 'Make Vertical short’s zooms smaller (1.25× → 1.15×)?', patch: { zoom: { scale: 1.15 } }, evidence: 3 }];
    await openPolish(st);
    expect(await screen.findByText('Make Vertical short’s zooms smaller (1.25× → 1.15×)?')).toBeInTheDocument();
    expect(calls(st, 'presets.update')).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Update preset' }));
    await waitFor(() => expect(calls(st, 'presets.update')[0]!.params).toEqual({ slug: 'funny_short', patch: { zoom: { scale: 1.15 } } }));
    expect(calls(st, 'polish.dismiss')[0]!.params).toEqual({ preset: 'funny_short', id: 'zoom.down' });
    await waitFor(() => expect(screen.queryByText(/zooms smaller/)).toBeNull());
  });

  it('a built-in preset’s suggestion can only be dismissed, with a hint to duplicate it', async () => {
    const st = fakeState();
    st.polish.suggestions = [{ id: 'zoom.down', text: 'Make the zooms smaller?', patch: { zoom: { scale: 1.15 } }, evidence: 3 }];
    await openPolish(st);
    expect(await screen.findByText(/duplicate it in Presets to change it/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Update preset' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    await waitFor(() => expect(screen.queryByText('Make the zooms smaller?')).toBeNull());
  });

  it('plans and applies a review pass, one marker at a time', async () => {
    const st = fakeState();
    st.polish = fakePolish();
    st.polish.selection = {
      state: 'ok', ...polishRange(), slots: [],
      reviews: [{ in: 300, out: 420, note: 'no zoom here' }, { in: 900, out: 1000, note: 'make it bigger' }],
    };
    await openPolish(st);
    expect(await screen.findByText('Review notes (2)')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Plan all notes' }));
    const first = await screen.findByRole('region', { name: 'Review note: no zoom here' });
    expect(await within(first).findByText('Plan · 2 changes')).toBeInTheDocument();
    const second = screen.getByRole('region', { name: 'Review note: make it bigger' });
    expect(within(second).getByText(/Open the range to answer/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Apply all 1' }));
    expect(await within(first).findByText('Applied as v4')).toBeInTheDocument();
    expect(calls(st, 'polish.apply')).toHaveLength(1);
  });

  it('reverts to an earlier version', async () => {
    const st = fakeState();
    await openPolish(st);
    const list = await screen.findByRole('list', { name: 'Versions' });
    const v2 = within(list).getByText('Cut the pause').closest('li')!;
    await userEvent.click(within(v2).getByRole('button', { name: 'Revert' }));
    await waitFor(() => expect(calls(st, 'polish.revert')[0]!.params).toEqual({ job: 'job_ranking', deliverable: 'funny_short', version: 2 }));
  });

  it('lists slots to fill and opens one outside the range', async () => {
    const st = fakeState();
    st.polish.selection = { state: 'ok', ...polishRange(), reviews: [], slots: [{ in: 1500, out: 1600, note: 'Fill this slot: Lisbon (“this is Lisbon”)', id: 'media_0007' }] };
    await openPolish(st);
    await userEvent.click(await screen.findByText('Slots to fill (1)'));
    await userEvent.click(screen.getByRole('button', { name: 'Open this slot' }));
    await waitFor(() => expect(calls(st, 'polish.selection').at(-1)!.params).toMatchObject({ in: 1500, out: 1600, targets: ['media_0007'] }));
  });
});

describe('polish format', () => {
  it('reads the engine timestamp with its colon-less offset', () => {
    expect(parseTs('2026-12-22T22:02:00-0500')).toBe(Date.parse('2026-12-23T03:02:00Z') / 1000);
    expect(parseTs('')).toBeNull();
    const rows = versionRows([{ id: 'v1', version: 1, note: '', time: 'junk', current: true, base: null }]);
    expect(rows[0]).toEqual({ id: 'v1', note: 'Saved version', time: '', current: true });
  });

  it('uses the model’s sentence when it gave one, and warns about gain only for Resolve', () => {
    const plan = { kind: 'plan' as const, plan_id: 'p', source: 'tier1', say: 'Zoom 1.5× on the scream.', version: 2, range: '', warnings: [], ops: [{ op: 'set_param', key: 'gain_db', item: 'sfx_1' }], lines: [] };
    expect(planSay(plan)).toBe('Zoom 1.5× on the scream.');
    expect(gainWarning(plan, true)).toMatch(/clip volume/);
    expect(gainWarning(plan, false)).toBe('');
  });
});
