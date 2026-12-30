// An in-memory stand-in for the engine daemon's JSON-RPC methods, shared by vitest and Playwright.
import type { ChatMessageData, ChatPart, ChatSource, ChatThread, ChatVersion, PlanPart, ClipCardData, ClipsPart, ResultView, WorkView } from '../src/chat/types';
import type { EditFootage, EditResult, EditUnderstanding, PolishOutcome, PolishRangeView, PolishSelection, PolishSuggestion, PolishVersion, AiStatus, MediaStatus, Candidate, EngineStatus, Job, ResolveStatus, Settings, Storage, TwitchStatus, VodFile, DetectResult, DetectedClip, Segment, PresetDetail, StyleValues, Aspect } from '../src/api/types';

export interface FakeState {
  /** the chats, newest first */
  chats: ChatThread[];
  versions: ChatVersion[];
  settings: Settings;
  jobs: Job[];
  resolve: ResolveStatus;
  ai: AiStatus;
  storage: Storage;
  media: Omit<MediaStatus, 'sources'>;
  vods: VodFile[];
  engine: EngineStatus;
  candidates: Candidate[];
  twitch: TwitchStatus;
  /** Twitch is still waiting for the user to enter the code */
  twitchWaits?: boolean;
  detect: DetectResult | null;
  presets: PresetDetail[];
  polish: FakePolish;
  edit: FakeEdit;
  calls: { method: string; params: Record<string, unknown> }[];
  /** Methods that get done but whose answer never arrives. */
  silent?: string[];
}

/** New edit: what the guidance reads back as, the footage's facts, and what a started edit does. */
export interface FakeEdit {
  understood: EditUnderstanding;
  footage: Omit<EditFootage, 'path' | 'name'>;
  /** 'running': the job sits at "Find…"; 'done': it finishes with `result` */
  startAs: 'running' | 'done';
  result: EditResult;
}

export const MOCKUP_GUIDANCE = 'A 60-second funny short of the part where I lose to the bot. Big captions, no music.';

export function editResult(): EditResult {
  return {
    style: 'funny_short',
    style_name: 'Funny short',
    understood: mockupUnderstanding(),
    deliverables: [{
      name: 'c0_funny_short', job: 'edit_3b66095d', video: '/Users/me/Movies/Content Automator/Renders/edit_3b66095d/c0_funny_short_v1.mp4',
      ir: '/x/v1.json', timeline: null, duration_s: 58, title: 'I can’t believe the bot beat me', window: [4360, 4418],
      style: { score: 88, measured: true, off: [], issues: [], warnings: [], retries: 0 },
      moment: { start: 4360, end: 4418, label: 'Where I lose to the bot' }, applied: ['captions bigger'], skipped: [{ ask: 'no music', why: 'There’s no music in this range.' }], version: 2,
    }],
    alternatives: [{ start: 2892, end: 2950, label: 'Where I lose to the bot' }, { start: 6903, end: 6961, label: 'Where I lose to the bot' }],
    target: 'ffmpeg',
  };
}

export function mockupUnderstanding(): EditUnderstanding {
  return {
    format: 'short', length_s: 60, count: 1, which: 'i lose to the bot', style: ['captions bigger', 'no music'], unread: [], notes: [],
    chips: [
      { kind: 'clip', icon: 'film', label: 'Short · 9:16' },
      { kind: 'range', icon: 'clock', label: 'About 60 s' },
      { kind: 'range', icon: 'search', label: 'Where I lose to the bot' },
      { kind: 'caption', icon: 'type', label: 'Captions bigger' },
      { kind: 'music', icon: 'music', label: 'No music' },
    ],
  };
}

export const NOW = 1_797_700_000; // fixed clock for stable screenshots

export function job(over: Partial<Job> & Pick<Job, 'id'>): Job {
  return {
    kind: 'index',
    params: { vod: '/Users/me/Movies/2026-12-18 stream.mp4' },
    state: 'queued',
    stage: null,
    progress: 0,
    eta_s: null,
    result: null,
    error: null,
    attempts: 0,
    created_at: NOW,
    updated_at: NOW,
    cancel_requested: false,
    ...over,
  };
}

function thumb(hue: number): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="240" height="135"><rect width="240" height="135" fill="hsl(${hue},35%,22%)"/><rect x="150" y="0" width="90" height="60" fill="hsl(${hue},25%,40%)"/><rect x="20" y="80" width="110" height="10" rx="5" fill="hsl(${hue},20%,55%)"/></svg>`;
  return `data:image/svg+xml;base64,${btoa(svg)}`;
}

export function clip(over: Partial<DetectedClip> & Pick<DetectedClip, 'id' | 'rank' | 'start' | 'end' | 'title'>): DetectedClip {
  return {
    type: 'funny',
    hook: '',
    preset: null,
    score: 0.5,
    signals: [{ icon: 'sfx', label: 'Loud reaction' }],
    snippet: '',
    segment: null,
    thumb: thumb(over.rank * 47),
    tier: 'tier1',
    model: 'apple-on-device',
    status: null,
    ...over,
  };
}

export function detectResult(): DetectResult {
  return {
    vod_hash: '0fdd7eeef912d0cd',
    vod: '/Users/me/Movies/RANKING STREAMERS.mp4',
    name: 'RANKING STREAMERS.mp4',
    created: NOW,
    seconds: 118,
    k: 15,
    tiers: { tier1: 4 },
    sources: ['chat', 'loud reactions', 'loudness', 'speech', 'viewer clips'],
    clips: [
      clip({ id: '39271-39659', rank: 1, start: 3927.1, end: 3965.9, score: 1, type: 'crazy', title: 'He checks his own Twitch numbers live', status: 'approved', signals: [{ icon: 'messages', label: 'Chat ×4.8' }, { icon: 'laugh', label: '31 laughs in chat' }, { icon: 'film', label: '3 viewer clips' }] }),
      clip({ id: '67733-67754', rank: 2, start: 6773.3, end: 6805.4, score: 0.7, title: 'Sketch is funny, he’s there', signals: [{ icon: 'sfx', label: 'Loud reactions ×2.0' }, { icon: 'type', label: 'Cue: “bro”' }] }),
      clip({ id: '63664-64084', rank: 3, start: 6366.4, end: 6408.4, score: 0.68, type: 'wholesome', title: 'Laser beam is better than Laser here', signals: [{ icon: 'messages', label: 'Chat ×3.2' }, { icon: 'flag', label: 'Marker: tier list' }] }),
      clip({ id: '18983-19189', rank: 4, start: 1898.3, end: 1918.9, score: 0.44, type: 'informational', title: 'Twitch vs YouTube stats', status: 'rejected', signals: [{ icon: 'type', label: 'Cue: “wait”' }] }),
    ],
  };
}

export function segments(): Segment[] {
  const s = (i: number, start: number, end: number, title: string, activity: string): Segment => ({ id: `detected-${i}`, start, end, title, activity, source: 'detected' });
  return [
    s(0, 0, 2144.07, 'Tier List', 'just_chatting'),
    s(1, 2144.07, 2531.7, 'Drake’s Stream', 'reacting'),
    s(2, 2531.7, 3268.9, 'Duke vs Toast', 'reacting'),
    s(3, 3268.9, 3883.35, 'Ranking of Kick Streamers', 'just_chatting'),
    s(4, 3883.35, 4316.21, 'Door Dash Wrapped', 'reacting'),
  ];
}

function parseClock(t: string): number {
  return t.split(':').reduce((a, p) => a * 60 + Number(p), 0);
}

/** The engine's sources in miniature (engine/segments.py). */
export function fakeSegments(source: string, text: string): Segment[] {
  const all = segments();
  if (source === 'detected') return all;
  if (source === 'markers') return [];
  if (source === 'timestamps') {
    const marks = text
      .split('\n')
      .map((l) => /^\s*\[?((?:\d{1,2}:)?\d{1,2}:\d{2})\]?\s*(?:[-–—:|.)]\s*)?(.*)$/.exec(l))
      .filter((m): m is RegExpExecArray => !!m)
      .map((m) => ({ t: parseClock(m[1] ?? "0"), title: (m[2] ?? "").trim() || `Part at ${m[1] ?? ""}` }))
      .sort((a, b) => a.t - b.t);
    if (!marks.length) throw new FakeRpcError(-32602, 'ValueError: no timestamps found; write one per line, like “1:02:15 Ranked games”');
    return marks.map((m, i) => ({ id: `timestamps-${i}`, start: m.t, end: marks[i + 1]?.t ?? 8498.68, title: m.title, activity: '', source: 'timestamps' }));
  }
  const words = text.toLowerCase().split(/\W+/).filter((w) => w.length > 2);
  if (!words.length) throw new FakeRpcError(-32602, 'ValueError: describe the part with a few words, like “talking about Riot internships”');
  return all
    .filter((s) => words.some((w) => s.title.toLowerCase().includes(w)))
    .map((s) => ({ ...s, source: 'find', hit: s.start + 140, snippet: 'we’re doing the door dash wrapped, look at this' }));
}

function style(aspect: Aspect, over: Partial<StyleValues> = {}): StyleValues {
  const [width, height] = aspect === '9:16' ? [1080, 1920] : aspect === '1:1' ? [1080, 1080] : [1920, 1080];
  return {
    format: { aspect, width, height, min_len_s: 15, max_len_s: 60 },
    pacing: { pause_mode: 'tighten', max_dead_air_s: 1 },
    zoom: { enabled: true, scale: 1.2, max_per_min: 6, style: 'smooth' },
    captions: { enabled: true, words_per_card: 3, position_y: 0.7, uppercase: true, animation: 'pop' },
    sfx: { enabled: true, gain_db: -12 },
    music: { enabled: false, gain_db: -20 },
    audio: { loudness_lufs: -14 },
    transitions: { kind: 'cut', duration_s: 0 },
    provenance: {},
    ...over,
  };
}

export function preset(slug: string, name: string, aspect: Aspect, over: Partial<PresetDetail> = {}): PresetDetail {
  return { slug, name, description: '', aspect, builtin: false, refs: 0, learned: null, score: null, style: style(aspect), style_md: '', references: [], folder: `/Users/me/Movies/Content Automator/Styles/${slug}`, ...over };
}

export function builtinPresets(): PresetDetail[] {
  return [
    preset('shorts_9x16', 'Vertical short', '9:16', { builtin: true }),
    preset('shorts_1x1', 'Square short', '1:1', { builtin: true, style: style('1:1', { zoom: { enabled: true, scale: 1.15, max_per_min: 5, style: 'punch' } }) }),
    preset('longform_16x9', 'Long-form', '16:9', { builtin: true, style: style('16:9', { captions: { enabled: false, words_per_card: 3, position_y: 0.8, uppercase: false, animation: 'none' }, music: { enabled: true, gain_db: -20 } }) }),
  ];
}

/** A learned preset with references and a score, for screenshots. */
export function learnedPreset(): PresetDetail {
  return preset('funny_short', 'Funny short', '9:16', {
    refs: 3,
    learned: '2026-12-18T20:00:00Z',
    score: 92,
    references: [
      { id: 'r1', kind: 'file', value: '/Users/me/Movies/refs/reel_0412.mp4', added: '2026-12-18T19:00:00Z', analyzed: '2026-12-18T20:00:00Z', status: 'measured' },
      { id: 'r2', kind: 'file', value: '/Users/me/Movies/refs/reel_0503.mp4', added: '2026-12-18T19:00:00Z', analyzed: '2026-12-18T20:00:00Z', status: 'measured' },
      { id: 'r3', kind: 'link', value: 'https://www.tiktok.com/@clips/video/7311', added: '2026-12-18T19:00:00Z', analyzed: null, status: 'needs_download' },
    ],
    style: style('9:16', { zoom: { enabled: true, scale: 1.25, max_per_min: 9, style: 'punch' }, inserts: { enabled: false, per_min: 1.6, placement: 'band' } }),
    learning: learning(),
    report: '/Users/me/Movies/Content Automator/Styles/funny_short/report.html',
    last_check: lastCheck(),
  });
}

export function lastCheck(): NonNullable<PresetDetail['last_check']> {
  const m = (name: string, label: string, value: number | null, lo: number, hi: number, unit: string, status: 'in' | 'low' | 'high' | 'na', note = '') => ({
    name, label, value, target: (lo + hi) / 2, lo, hi, unit, status, score: status === 'in' ? 1 : 0.4, source: 'references' as const, note,
  });
  return {
    score: 92,
    metrics: [
      m('zooms_per_min', 'Zooms per minute', 9.6, 6, 9, '', 'high'),
      m('cuts_per_min', 'Cuts per minute', 18.2, 14, 22, '', 'in'),
      m('zoom_scale', 'Zoom size', 1.25, 1.2, 1.3, '×', 'in'),
      m('caption_y', 'Caption height', 0.71, 0.65, 0.75, '', 'in'),
      m('inserts_per_min', 'Media inserts per minute', null, 1.5, 3, '', 'na', 'Inserts are off in this preset: turn them on to match the references'),
    ],
    qc: [{ code: 'check_spelling', severity: 'warn', t: null, message: 'Check the spelling of: Zywoo' }],
    video: '/Users/me/Movies/Content Automator/Renders/job/c01_no_way_funny_short_v1.mp4',
    checked: '2026-12-21T12:00:00Z',
  };
}

export function learning(): NonNullable<PresetDetail['learning']> {
  return {
    learned: '2026-12-18T20:00:00Z',
    references: 2,
    signature: ['zoom.punch_scale', 'captions.words_per_card', 'captions.size_px', 'captions.font', 'audio.sfx.repeated.asset'],
    values: {
      'zoom.punch_scale': { median: 1.25, min: 1.22, max: 1.28, n: 2 },
      'zoom.scale': { median: 0, min: 0, max: 0, n: 2 },
      'captions.words_per_card': { median: 3, min: 3, max: 3, n: 2 },
      'captions.size_px': { median: 84, min: 80, max: 88, n: 2 },
      'pacing.per_min': { median: 14, min: 6, max: 22, n: 2 },
      'inserts.per_min': { median: 2.1, min: 0.5, max: 4, n: 2 },
    },
    choices: { 'captions.font': '/System/Library/Fonts/Supplemental/Impact.ttf', 'audio.sfx.repeated.asset': 'whoosh' },
    rules: [
      { trigger: 'names', media: 'photo', share: 0.62, count: 5 },
      { trigger: 'reaction', media: 'meme', share: 0.71, count: 7 },
      { trigger: 'line', media: 'meme', share: 0.2, count: 2 },
      { trigger: 'line', media: 'clip', share: 0.4, count: 4 },
    ],
  };
}

function summary(p: PresetDetail) {
  const { style: _s, style_md: _m, references: _r, folder: _f, learning: _l, report: _p, last_check: _c, ...rest } = p;
  return { ...rest, refs: p.references.length };
}

function findPreset(st: FakeState, slug: unknown): PresetDetail {
  const p = st.presets.find((x) => x.slug === slug);
  if (!p) throw new FakeRpcError(-32602, `PresetError: there's no preset '${String(slug)}'`);
  return p;
}

function editable(st: FakeState, slug: unknown): PresetDetail {
  const p = findPreset(st, slug);
  if (p.builtin) throw new FakeRpcError(-32602, "PresetError: built-in presets can't be changed; duplicate it first");
  return p;
}

function makePreset(st: FakeState, name: string, base: string): PresetDetail {
  const n = name.trim().replace(/\s+/g, ' ');
  if (!n) throw new FakeRpcError(-32602, 'PresetError: give the preset a name');
  if (st.presets.some((p) => p.name.toLowerCase() === n.toLowerCase())) throw new FakeRpcError(-32602, `PresetError: there's already a preset called “${n}”`);
  const src = findPreset(st, base);
  let slug = n.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'preset';
  for (let i = 2; st.presets.some((p) => p.slug === slug); i++) slug = `${slug.replace(/_\d+$/, '')}_${i}`;
  const made = { ...structuredClone(src), slug, name: n, builtin: false, refs: 0, learned: null, score: null, references: [], learning: null, report: null, last_check: null, folder: `/Users/me/Movies/Content Automator/Styles/${slug}` };
  st.presets.push(made);
  return made;
}

export interface FakePolish {
  selection: PolishSelection;
  /** canned answers by request text; anything else gets `fallback` */
  outcomes: Record<string, PolishOutcome>;
  suggestions: PolishSuggestion[];
  dismissed: string[];
  /** apply jobs finish at once with this added to the result */
  applyExtra: Record<string, unknown>;
}

function polishVersions(): PolishVersion[] {
  return [
    { id: 'v3', version: 3, note: 'Swapped the meme', time: '2026-12-22T22:02:00-0500', current: true, base: 2 },
    { id: 'v2', version: 2, note: 'Cut the pause', time: '2026-12-22T21:58:00-0500', current: false, base: 1 },
    { id: 'v1', version: 1, note: 'Built with Vertical short', time: '2026-12-22T21:42:00-0500', current: false, base: null },
  ];
}

export function polishRange(over: Partial<PolishRangeView> = {}): PolishRangeView {
  return {
    job: 'job_ranking', deliverable: 'funny_short', version: 3, timeline: 'funny_short_v3', preset: 'shorts_9x16', fps: 60,
    range: { in: 240, out: 1140, in_s: 4, out_s: 19, label: '0:04.00–0:19.00' },
    view: { start_s: 2, end_s: 21 },
    chips: [
      { ids: ['zoom_0014'], kind: 'zoom', label: 'zoom_0014', meta: '1.25×' },
      { ids: ['media_0003'], kind: 'media', label: 'shocked cat', meta: null },
      { ids: ['cap_0088', 'cap_0089', 'cap_0090'], kind: 'caption', label: 'cap_0088–cap_0090', meta: '3 cards' },
      { ids: ['sfx_0021'], kind: 'sfx', label: 'boom', meta: null },
      { ids: ['music_0001'], kind: 'music', label: 'lofi bed', meta: '-18 dB' },
    ],
    lanes: [
      { name: 'Video', items: [{ id: 'clip_0001', start: 2, end: 11.5, label: 'A-roll' }, { id: 'clip_0002', start: 11.5, end: 21, label: 'A-roll' }] },
      { name: 'Zoom', items: [{ id: 'zoom_0013', start: 2.2, end: 3.6, label: 'zoom_0013' }, { id: 'zoom_0014', start: 8, end: 11, label: 'zoom_0014' }] },
      { name: 'Media', items: [{ id: 'media_0003', start: 14, end: 16, label: 'shocked cat' }] },
      { name: 'Captions', items: [{ id: 'cap_0087', start: 2, end: 3.5, label: 'cap_0087' }, { id: 'cap_0088', start: 5, end: 8, label: 'cap_0088' }, { id: 'cap_0089', start: 8, end: 11, label: 'cap_0089' }, { id: 'cap_0090', start: 11, end: 14, label: 'cap_0090' }] },
      { name: 'SFX', items: [{ id: 'sfx_0021', start: 13.6, end: 14.6, label: 'boom' }] },
      { name: 'Music', items: [{ id: 'music_0001', start: 2, end: 21, label: 'lofi bed' }] },
    ],
    transcript: 'wait wait that is not a real place no way',
    versions: polishVersions(),
    ...over,
  };
}

export function fakePolish(over: Partial<FakePolish> = {}): FakePolish {
  return {
    selection: { state: 'ok', ...polishRange(), reviews: [], slots: [] },
    outcomes: {
      'make it bigger': { kind: 'ask', question: 'Bigger: the captions or the zoom?', options: ['The captions', 'The zoom'], source: 'rule' },
      'add a vine boom': { kind: 'say', text: 'There’s no “vine boom” in your sound library. Add it to Library › sfx and ask again.', source: 'rule' },
      'turn the music down': {
        kind: 'plan', plan_id: '', source: 'rule', say: '', version: 4, range: '0:04.00–0:19.00', warnings: [],
        ops: [{ op: 'set_volume', item: 'music_0001', gain_db: -24 }],
        lines: [{ verb: 'Set', target: 'music_0001 volume −18 → −24 dB', detail: 'Only inside the range' }],
      },
    },
    suggestions: [],
    dismissed: [],
    applyExtra: {},
    ...over,
  };
}

const POLISH_PLAN: PolishOutcome = {
  kind: 'plan', plan_id: '', source: 'rule', say: '', version: 4, range: '0:04.00–0:19.00', warnings: [],
  ops: [{ op: 'remove', item: 'zoom_0014' }, { op: 'set_param', item: 'cap_0088', key: 'size_px', value: 80 }],
  lines: [
    { verb: 'Remove', target: 'zoom_0014', detail: '1.25× punch-in at 0:08.00' },
    { verb: 'Set', target: 'cap_0088–cap_0090 size 64 → 80', detail: 'Same font, colour and position' },
  ],
};

export const STREAMS: ChatSource = { label: 'Your last 3 streams', icon: 'folder', count: 3 };

let said = 0;
/** One chat message; its time is just before the fake clock's now unless given. */
export function say(role: 'user' | 'editor', parts: (ChatPart | string)[], created_at = NOW): ChatMessageData {
  return { id: `m${++said}`, thread: '', role, created_at, parts: parts.map((p) => (typeof p === 'string' ? { type: 'text', text: p } : p)) };
}

export function thread(id: string, title: string, messages: ChatMessageData[], over: Partial<ChatThread> = {}): ChatThread {
  return {
    id, title, updated_at: NOW, working: false, style: null, current: null, source: STREAMS, paused: false,
    messages: messages.map((m) => ({ ...m, thread: id })), ...over,
  };
}

export function work(over: Partial<WorkView> = {}): ChatPart {
  const steps: WorkView['steps'] = [
    { label: 'Reading your last 3 streams', status: 'done' },
    { label: 'Finding where you lose to the bot', status: 'active' },
    { label: 'Editing in your Funny short style', status: 'pending' },
    { label: 'Checking it matches the style', status: 'pending' },
  ];
  return { type: 'work', job_id: 'j1', view: { steps, eta: '4 min left', paused: false, summary: '', over: false, ...over } };
}

export function worked(summary = 'Edited in 7 min'): ChatPart {
  const w = work() as Extract<ChatPart, { type: 'work' }>;
  return { ...w, view: { ...w.view, steps: w.view.steps.map((s) => ({ ...s, status: 'done' })), eta: '', summary, over: true } };
}

export function result(over: Partial<ResultView> = {}): ChatPart {
  return {
    type: 'result', job: 'e1', deliverable: 'short_01', version: 1,
    view: {
      title: 'I can’t believe the bot beat me', range: '1:12:40–1:13:38', source: '2026-12-18 stream.mp4', duration: '0:58', aspect: '1080 / 1920',
      thumbnail: null, video: '/Users/me/Movies/Content Automator/Renders/bot.mp4', timeline: 'short_01_v1', version: 1, current: true, duration_s: 58, match: 'Matches Funny short', ...over,
    },
  };
}

export function plan(over: Partial<PlanPart> = {}): ChatPart {
  return {
    type: 'plan', plan_id: 'p1', status: 'open', n: null, undo: false,
    ops: [
      { kind: 'caption', label: 'Bigger captions', detail: '4 captions, 0:08 to 0:14', ask: 0 },
      { kind: 'zoom', label: 'Remove the zoom at 0:12', detail: '', ask: 1 },
    ],
    ...over,
  };
}

export function clips(over: Partial<ClipsPart> = {}): ChatPart {
  const card = (n: number, title: string, why: string, duration: string, more: Partial<ClipCardData> = {}): ClipCardData => ({
    key: `v1:clip_0${n}`, vod: 'v1', id: `clip_0${n}`, title, why, duration, thumbnail: null, picked: false, made: false, gone: false, ...more,
  });
  return {
    type: 'clips', more: true,
    clips: [
      card(1, 'I can’t believe the bot beat me', '1:12:40. You shout, and chat goes quiet', '0:58', { picked: true }),
      card(2, 'Chat guesses Peru in two seconds', '0:41:05. A long laugh', '0:27'),
      card(3, 'The one with the bridge', '2:03:18. You say “no way” three times', '0:34'),
    ],
    ...over,
  };
}

export const VERSIONS: ChatVersion[] = [
  { version: 2, n: 2, note: 'Bigger captions', time: new Date((NOW - 300) * 1000).toISOString(), current: true },
  { version: 1, n: 1, note: 'First version', time: new Date((NOW - 3600) * 1000).toISOString(), current: false },
];

export const ASKED = 'a 60 second short of where I lose to the bot, big captions';
export const UNDERSTOOD = 'A 60-second vertical short of where you lose to the bot, in your Funny short style. I’ll look through your last 3 streams.';

/** The spec's main example (docs/CHAT_UI_SPEC.md §12) once it's finished, and a few older ones. */
export function mockupChats(): ChatThread[] {
  const day = 86400;
  return [
    thread('t1', 'I can’t believe the bot beat me', [
      say('user', [ASKED]),
      say('editor', [UNDERSTOOD, worked()]),
      say('editor', ['Done. Three moments fit, and I used the best one.', result(), { type: 'text', text: 'The others are at 48:12 and 2:01:40.', suggest: ['Use 48:12 instead', 'Use 2:01:40 instead'] }]),
    ], { updated_at: NOW - 2 * 3600, current: { job: 'e1', deliverable: 'short_01', version: 1 } }),
    ...['The Door Dash part', 'Guesses Peru from one bollard', '5,000 points with 2 seconds left', 'Twitch vs YouTube stats'].map((title, i) =>
      thread(`t${i + 2}`, title, [say('user', [title]), say('editor', ['Done.'])], { updated_at: NOW - (10 + i) * day }),
    ),
  ];
}

export function fakeState(over: Partial<FakeState> = {}): FakeState {
  return {
    chats: [],
    versions: structuredClone(VERSIONS),
    edit: { understood: mockupUnderstanding(), footage: { duration_s: 8464, height: 1080, indexed: true }, startAs: 'running', result: editResult() },
    settings: {
      schema: 1,
      first_run_done: true,
      resource_mode: 'balanced',
      pause_while_live: true,
      paused_by_hand: false,
      default_preset: 'shorts_9x16',
      folders: { vods: '~/Movies', library: '~/Movies/Content Automator/Library', renders: '~/Movies/Content Automator/Renders', styles: '~/Movies/Content Automator/Styles' },
      ai: { tier1: true, tier2: true },
      media_sources: { commons: false, pexels: false, freesound: false },
      twitch: { client_id: '' },
      include: { captions: 'auto', zooms: 'auto', sounds: 'auto', pictures: 'auto', music: 'auto' },
      resolve: { open_edits: true, build_anyway: false },
      appearance: 'system',
    },
    jobs: [],
    resolve: { state: 'connected', product: 'DaVinci Resolve Studio', version: '21.0.3', studio: true, project: 'Stream edits' },
    ai: {
      speech: { enabled: true, available: false, name: 'Speech to text (Whisper)', size_gb: 2, install_job: null },
      tier1: { enabled: true, available: true, name: 'Apple on-device model' },
      tier2: { enabled: true, available: true, name: 'Qwen3.5 9B', size_gb: 6.8, install_job: null, supported: true, needs_gb: 24, using: 'Qwen3.5 9B' },
      tier3: { enabled: false, available: false, name: 'Cloud model' },
    },
    storage: {
      items: [
        { id: 'index', label: 'VOD indexes', detail: '1 VOD', bytes: 665_000_000 },
        { id: 'ai_cache', label: 'AI answers', detail: 'Saved model answers', bytes: 12_288 },
      ],
      clearable_bytes: 665_012_288,
    },
    media: {
      library: { folder: '/Users/me/Movies/Content Automator/Library', files: 23, by_folder: { memes: 9, reactions: 12, images: 2 }, embedded: 0, scan_job: null },
      clip: { installed: false, name: 'Picture search (MobileCLIP S0)', size_mb: 110, install_job: null },
      keys: { pexels: false, freesound: false },
    },
    vods: [
      { path: '/Users/me/Movies/2026-12-18 stream.mp4', name: '2026-12-18 stream.mp4', bytes: 9_400_000_000, mtime: NOW - 3600 },
      { path: '/Users/me/Movies/RANKING STREAMERS.mp4', name: 'RANKING STREAMERS.mp4', bytes: 3_100_000_000, mtime: NOW - 86400 },
    ],
    engine: { paused: false, pause_while_live: true, obs: { obs_running: false, streaming: false, recording: false }, resource_mode: 'balanced', workers: 1 },
    candidates: [
      { rank: 1, start: 3927.1, end: 3965.9, score: 138.3, signals: { loud: 577 }, cues: ['wait'], snippet: 'oh wait no youtube streaming maybe oh wait yeah oh why can’t i see oh here what what yeah this is fake', reason: 'strongest signal: loud' },
      { rank: 2, start: 1203.4, end: 1229.8, score: 97.1, signals: { spike: 80 }, cues: [], snippet: 'sketch is funny yeah he’s there i think', reason: 'strongest signal: spike' },
    ],
    twitch: { client_id_set: false, connected: false, login: null, pending: false },
    detect: null,
    presets: builtinPresets(),
    polish: fakePolish(),
    calls: [],
    ...over,
  };
}

export class FakeRpcError extends Error {
  constructor(
    readonly code: number,
    message: string,
  ) {
    super(message);
  }
}

let seq = 100;

export function handle(st: FakeState, method: string, params: Record<string, unknown>): unknown {
  st.calls.push({ method, params });
  switch (method) {
    case 'ping':
      return { ok: true, version: '0.2.0', pid: 1 };
    case 'settings.get':
      return st.settings;
    case 'settings.set': {
      const next = structuredClone(st.settings) as unknown as Record<string, unknown>;
      for (const [k, v] of Object.entries(params)) {
        if (!(k in next)) throw new FakeRpcError(-32602, `SettingsError: unknown setting '${k}'`);
        if (k === 'default_preset' && v !== 'none' && !st.presets.some((p) => p.slug === v)) throw new FakeRpcError(-32602, "ValueError: there's no preset with that id");
        next[k] = v && typeof v === 'object' ? { ...(next[k] as object), ...v } : v;
      }
      st.settings = next as unknown as Settings;
      return st.settings;
    }
    case 'chat.list':
      return { threads: st.chats.map(({ messages: _m, source: _s, paused: _p, ...t }) => t), source: STREAMS };
    case 'chat.get': {
      const t = st.chats.find((x) => x.id === params.id);
      if (!t) throw new FakeRpcError(-32602, `KeyError: ${String(params.id)}`);
      return structuredClone(t);
    }
    case 'chat.send': {
      const text = String(params.text ?? '');
      let t = st.chats.find((x) => x.id === params.thread);
      if (params.thread && !t) throw new FakeRpcError(-32602, `KeyError: ${String(params.thread)}`);
      if (!t) st.chats.unshift((t = thread(`n${++said}`, text, [])));
      const m = { ...say('user', text ? [text] : [], Date.now() / 1000), thread: t.id };
      t.messages.push(m);
      const { messages: _m, source: _s, paused: _p, ...summary } = t;
      return { thread: summary, message: m };
    }
    case 'chat.versions':
      return { versions: st.versions };
    case 'chat.use_version':
      st.versions = st.versions.map((v) => ({ ...v, current: v.version === params.version }));
      return { versions: st.versions };
    case 'chat.act':
      return { ok: true };
    case 'notify.here':
      return { ok: true };
    case 'chat.stop':
      return { stopped: 1 };
    case 'resolve.status':
      return st.resolve;
    case 'ai.status':
      return st.ai;
    case 'ai.installSpeech': {
      const j = job({ id: `j${seq++}`, kind: 'speech.install', params: {}, state: 'running', stage: 'speech:medium', progress: 0.2, eta_s: 90 });
      st.jobs.unshift(j);
      if (st.ai.speech) st.ai.speech.install_job = j.id;
      return j;
    }
    case 'ai.installTier2': {
      const j = job({ id: `j${seq++}`, kind: 'tier2.install', params: {}, state: 'running', stage: 'tier2:packages', progress: 0.38, eta_s: 180 });
      st.jobs.unshift(j);
      st.ai.tier2.install_job = j.id;
      return j;
    }
    case 'storage.get':
      return st.storage;
    case 'storage.clear': {
      const freed = st.storage.clearable_bytes;
      st.storage = { items: st.storage.items.map((i) => ({ ...i, bytes: 0, detail: i.id === 'index' ? '0 VODs' : i.detail })), clearable_bytes: 0 };
      return { ...st.storage, freed_bytes: freed };
    }
    case 'folders.inspect':
      return { path: String(params.path), exists: true, videos: 14 };
    case 'vods.list':
      return st.vods;
    case 'jobs.list':
      return st.jobs.filter((j) => !params.kind || j.kind === params.kind).slice(0, Number(params.limit ?? 100));
    case 'engine.status': {
      if (st.settings.paused_by_hand) return { ...st.engine, paused: true, reason: 'hand' };
      return { ...st.engine, reason: st.engine.paused ? 'live' : null };
    }
    case 'find.candidates':
      return { candidates: st.candidates.slice(0, Number(params.k ?? 15)) };
    case 'build.submit': {
      const j = job({ id: `j${seq++}`, kind: 'build', params: { ...params } });
      st.jobs.unshift(j);
      return j;
    }
    case 'files.reveal':
      return { ok: true };
    case 'clips.list':
      return st.detect;
    case 'clips.detect': {
      const j = job({ id: `j${seq++}`, kind: 'detect', params: { vod: String(params.vod), k: 15 }, state: 'running', stage: 'detect:label', progress: 0.4 });
      st.jobs.unshift(j);
      return j;
    }
    case 'clips.review': {
      const c = st.detect?.clips.find((x) => x.id === params.id);
      if (!c) throw new FakeRpcError(-32602, `KeyError: no detected clip ${String(params.id)}`);
      c.status = (params.status as DetectedClip['status']) ?? null;
      return { reviews: Object.fromEntries((st.detect?.clips ?? []).filter((x) => x.status).map((x) => [x.id, x.status])) };
    }
    case 'clips.preview':
      if (st.resolve.state !== 'connected') throw new FakeRpcError(-32603, 'RuntimeError: Open DaVinci Resolve to preview clips');
      return { project: 'Stream edits', timeline: 'CA review · RANKING STREAMERS', in: 0, out: 1 };
    case 'clips.video':
      return { path: `/Users/me/Library/previews/${String(params.id)}.mp4` };
    case 'segments.list':
      return { vod: st.detect?.vod ?? null, vod_hash: '0fdd7eeef912d0cd', segments: fakeSegments(String(params.source), String(params.text ?? '')) };
    case 'presets.list':
      return { presets: st.presets.map(summary) };
    case 'presets.get':
      return findPreset(st, params.slug);
    case 'presets.create':
      return summary(makePreset(st, String(params.name ?? ''), String(params.base ?? 'shorts_9x16')));
    case 'presets.duplicate': {
      const src = findPreset(st, params.slug);
      let name = params.name ? String(params.name) : `${src.name} copy`;
      for (let i = 2; !params.name && st.presets.some((p) => p.name === name); i++) name = `${src.name} copy ${i}`;
      return summary(makePreset(st, name, src.slug));
    }
    case 'presets.rename': {
      const p = editable(st, params.slug);
      const n = String(params.name).trim();
      if (n !== p.name && st.presets.some((x) => x.name.toLowerCase() === n.toLowerCase())) throw new FakeRpcError(-32602, `PresetError: there's already a preset called “${n}”`);
      p.name = n;
      return summary(p);
    }
    case 'presets.update': {
      const p = editable(st, params.slug);
      const patch = params.patch as Record<string, Record<string, unknown>>;
      const z = patch.zoom?.scale;
      if (typeof z === 'number' && (z <= 1 || z > 2)) throw new FakeRpcError(-32602, 'PresetError: zoom.scale: Input should be less than or equal to 2');
      const s = p.style as unknown as Record<string, Record<string, unknown>>;
      for (const [g, vals] of Object.entries(patch)) {
        if (g === 'description') continue;
        s[g] = { ...s[g], ...vals };
        for (const k of Object.keys(vals)) (p.style.provenance ??= {})[`${g}.${k}`] = 'hand';
      }
      return p;
    }
    case 'presets.delete': {
      const p = editable(st, params.slug);
      st.presets = st.presets.filter((x) => x !== p);
      return { ok: true, trash: `${p.folder.replace(/\/[^/]+$/, '')}/.trash/${p.slug}-20261221-120000` };
    }
    case 'presets.addRef': {
      const p = editable(st, params.slug);
      const v = String(params.value).trim();
      if (p.references.length >= 50) throw new FakeRpcError(-32602, 'PresetError: a preset learns from at most 50 references; remove one first');
      if (!/^https?:\/\/[^/]+\.[^/]+/.test(v) && !v.startsWith('/')) throw new FakeRpcError(-32602, 'PresetError: paste a YouTube, TikTok, Instagram, Twitch or other video link, or a video file');
      if (p.references.some((r) => r.value === v)) throw new FakeRpcError(-32602, 'PresetError: that reference is already in this preset');
      let n = 1;
      while (p.references.some((r) => r.id === `r${n}`)) n++;
      p.references.push({ id: `r${n}`, kind: v.startsWith('/') ? 'file' : 'link', value: v, added: '2026-12-21T12:00:00Z', analyzed: null });
      p.refs = p.references.length;
      return p;
    }
    case 'presets.removeRef': {
      const p = editable(st, params.slug);
      p.references = p.references.filter((r) => r.id !== params.id);
      p.refs = p.references.length;
      return p;
    }
    case 'presets.learn': {
      const p = editable(st, params.slug);
      if (!p.references.length) throw new FakeRpcError(-32602, 'ValueError: add a reference first');
      const running = st.jobs.find((j) => j.kind === 'learn' && j.params.slug === p.slug && (j.state === 'queued' || j.state === 'running'));
      if (running) return running;
      const j = job({ id: `j${seq++}`, kind: 'learn', params: { slug: p.slug, name: p.name }, state: 'running', stage: 'learn:measure:captions', progress: 0.3 });
      st.jobs.unshift(j);
      return j;
    }
    case 'presets.openReport': {
      const p = findPreset(st, params.slug);
      if (!p.report) throw new FakeRpcError(-32603, "FileNotFoundError: there's no style report yet: learn the style first");
      return { ok: true };
    }
    case 'presets.export': {
      const p = findPreset(st, params.slug);
      return { path: `/Users/me/Movies/Content Automator/Styles/Exports/${p.slug}.zip` };
    }
    case 'presets.import': {
      const path = String(params.path);
      if (!path.endsWith('.zip')) throw new FakeRpcError(-32602, "PresetError: that file isn't a preset .zip");
      const name = path.replace(/^.*\//, '').replace(/\.zip$/, '').replace(/_/g, ' ');
      return summary(makePreset(st, name.charAt(0).toUpperCase() + name.slice(1), 'shorts_9x16'));
    }
    case 'twitch.status':
      return st.twitch;
    case 'twitch.connectStart':
      if (params.client_id) st.twitch.client_id_set = true;
      if (!st.twitch.client_id_set) throw new FakeRpcError(-32602, "ValueError: add your Twitch app's client ID first");
      st.twitch.pending = true;
      return { user_code: 'WDJB-MJHT', verification_uri: 'https://www.twitch.tv/activate', expires_in: 1800 };
    case 'twitch.connectPoll':
      if (!st.twitch.pending) return { state: st.twitch.connected ? 'connected' : 'idle' };
      if (st.twitchWaits) return { state: 'pending' };
      st.twitch = { ...st.twitch, pending: false, connected: true, login: 'nyika' };
      return { state: 'connected', login: 'nyika' };
    case 'twitch.openActivate':
      return { ok: true };
    case 'media.status':
      return { ...st.media, sources: st.settings.media_sources };
    case 'media.scan': {
      const j = job({ id: `j${seq++}`, kind: 'library.scan', params: {}, state: 'running', stage: 'library:scan', progress: 0.2 });
      st.jobs.unshift(j);
      st.media.library.scan_job = j.id;
      return j;
    }
    case 'media.installClip': {
      const j = job({ id: `j${seq++}`, kind: 'clip.install', params: {}, state: 'running', stage: 'clip:download', progress: 0.1, eta_s: 40 });
      st.jobs.unshift(j);
      st.media.clip.install_job = j.id;
      return j;
    }
    case 'media.setKey': {
      const source = String(params.source) as keyof MediaStatus['keys'];
      if (!/^[A-Za-z0-9_-]{16,128}$/.test(String(params.key))) throw new Error('that doesn’t look like a key');
      st.media.keys[source] = true;
      return { keys: st.media.keys };
    }
    case 'media.clearKey':
      st.media.keys[String(params.source) as keyof MediaStatus['keys']] = false;
      return { keys: st.media.keys };
    case 'media.addLink': {
      const j = job({ id: `j${seq++}`, kind: 'library.link', params: { url: String(params.url) }, state: 'queued' });
      st.jobs.unshift(j);
      return j;
    }
    case 'twitch.disconnect':
      st.twitch = { ...st.twitch, connected: false, login: null, pending: false };
      return st.twitch;
    case 'polish.selection': {
      const sel = st.polish.selection;
      if (!params.job) return sel;
      const base = sel.state === 'ok' ? sel : { state: 'ok' as const, ...polishRange() };
      const a = Number(params.in ?? base.range.in);
      const b = Number(params.out ?? base.range.out);
      const cur = base.versions.find((v) => v.current)?.version ?? base.version;
      return { ...base, version: Number(params.version ?? cur), range: { in: a, out: b, in_s: a / 60, out_s: b / 60, label: `${(a / 60).toFixed(2)}–${(b / 60).toFixed(2)}` }, reviews: [], slots: [] };
    }
    case 'polish.request': {
      const out = structuredClone(st.polish.outcomes[String(params.text)] ?? POLISH_PLAN);
      if (out.kind === 'plan') {
        out.plan_id = `p${seq++}`;
        const sel = st.polish.selection;
        if (sel.state === 'ok') out.version = Math.max(...sel.versions.map((v) => v.version)) + 1;
      }
      return out;
    }
    case 'polish.apply': {
      const sel = st.polish.selection;
      if (sel.state !== 'ok') throw new FakeRpcError(-32602, 'KeyError: that plan expired or was already applied: ask again');
      const v = Math.max(...sel.versions.map((x) => x.version)) + 1;
      sel.versions = [{ id: `v${v}`, version: v, note: 'Polished', time: '2026-12-22T22:10:00-0500', current: true, base: sel.version }, ...sel.versions.map((x) => ({ ...x, current: false }))];
      const timeline = `${sel.deliverable}_v${v}`;
      const j = job({ id: `j${seq++}`, kind: 'polish.apply', params: { plan_id: params.plan_id }, state: 'done', progress: 1,
        result: { job: sel.job, deliverable: sel.deliverable, version: v, timeline, resolve: { mode: 'patch' }, versions: sel.versions, ...st.polish.applyExtra } });
      st.jobs.unshift(j);
      return { ...j, state: 'queued', result: null };
    }
    case 'polish.discard':
      return { ok: true };
    case 'polish.versions': {
      const sel = st.polish.selection;
      return { versions: 'versions' in sel ? sel.versions : [] };
    }
    case 'polish.revert': {
      const sel = st.polish.selection;
      if (!('versions' in sel)) throw new FakeRpcError(-32602, 'no versions');
      sel.versions = sel.versions.map((x) => ({ ...x, current: x.version === Number(params.version) }));
      return { version: Number(params.version), timeline: `${sel.deliverable}_v${String(params.version)}`, versions: sel.versions, resolve: 'switched' };
    }
    case 'polish.suggestions':
      return { preset: String(params.preset), editable: !findPreset(st, params.preset).builtin, suggestions: st.polish.suggestions.filter((x) => !st.polish.dismissed.includes(x.id)) };
    case 'polish.dismiss':
      st.polish.dismissed.push(String(params.id));
      return { ok: true };
    case 'edit.understand':
      return String(params.guidance ?? '').trim()
        ? st.edit.understood
        : { format: null, length_s: null, count: 1, which: null, style: [], unread: [], notes: [], chips: [] };
    case 'edit.footage': {
      const path = String(params.path ?? '').replace(/\/+$/, '');
      const name = path.split('/').pop() ?? '';
      if (!name.includes('.')) {
        // a folder: three recordings, the newest first, one of them indexed already
        const videos = ['2026-12-22 stream.mp4', '2026-12-20 stream.mp4', '2026-12-18 stream.mp4'].map((n, i) => ({
          path: `${path}/${n}`, name: n, duration_s: [7980, 10620, 8464][i]!, height: 1080, indexed: i === 2,
        }));
        return { folder: path, videos, more: 0 };
      }
      if (!/\.(mp4|mov|mkv|m4v|webm|flv|ts)$/i.test(path)) throw new FakeRpcError(-32602, 'ValueError: choose a video file for the footage');
      return { folder: null, videos: [{ path, name, ...st.edit.footage }], more: 0 };
    }
    case 'edit.start': {
      const done = st.edit.startAs === 'done';
      const j = job({ id: `j${seq++}`, kind: 'edit', params: { ...params }, state: done ? 'done' : 'running', stage: done ? 'edit:build:check' : 'edit:find',
        progress: done ? 1 : 0.58, eta_s: done ? null : 240, result: done ? (st.edit.result as unknown as Record<string, unknown>) : null });
      st.jobs.unshift(j);
      return { ...j, state: 'queued', result: null };
    }
    case 'edit.resolve': {
      const j = job({ id: `j${seq++}`, kind: 'edit.resolve', params: { ...params }, state: 'done', progress: 1, result: { timeline: `${String(params.deliverable)}_v2` } });
      st.jobs.unshift(j);
      return { ...j, state: 'queued', result: null };
    }
    case 'index.submit': {
      const j = job({ id: `j${seq++}`, params: { ...params, vod: String(params.vod) } });
      st.jobs.unshift(j);
      return j;
    }
    case 'jobs.cancel': {
      const j = st.jobs.find((x) => x.id === params.id);
      if (!j) throw new FakeRpcError(-32602, `KeyError: ${String(params.id)}`);
      if (j.state === 'queued') j.state = 'cancelled';
      else j.cancel_requested = true;
      return j;
    }
    default:
      throw new FakeRpcError(-32601, `unknown method '${method}'`);
  }
}

/** One JSON-RPC message in, one reply string out (null for notifications). */
export function reply(st: FakeState, raw: string): string | null {
  const req = JSON.parse(raw) as { id?: number; method: string; params?: Record<string, unknown> };
  try {
    const result = handle(st, req.method, req.params ?? {});
    return req.id == null ? null : JSON.stringify({ jsonrpc: '2.0', id: req.id, result });
  } catch (e) {
    const err = e instanceof FakeRpcError ? e : new FakeRpcError(-32603, String(e));
    return JSON.stringify({ jsonrpc: '2.0', id: req.id ?? null, error: { code: err.code, message: err.message } });
  }
}

/** A WebSocket look-alike for jsdom tests that answers from a FakeState. */
export function fakeWebSocketClass(st: FakeState, opts: { refuse?: () => boolean } = {}) {
  return class FakeWebSocket {
    static instances: FakeWebSocket[] = [];
    onopen: (() => void) | null = null;
    onmessage: ((e: { data: string }) => void) | null = null;
    onclose: (() => void) | null = null;
    onerror: (() => void) | null = null;
    closed = false;
    constructor(
      readonly url: string,
      readonly protocols?: string | string[],
    ) {
      FakeWebSocket.instances.push(this);
      setTimeout(() => {
        if (opts.refuse?.()) return this.close();
        this.onopen?.();
      }, 0);
    }
    send(data: string) {
      const out = reply(st, data);
      if (st.silent?.includes((JSON.parse(data) as { method: string }).method)) return;
      if (out) setTimeout(() => !this.closed && this.onmessage?.({ data: out }), 0);
    }
    emit(method: string, params: unknown) {
      this.onmessage?.({ data: JSON.stringify({ jsonrpc: '2.0', method, params }) });
    }
    close() {
      if (this.closed) return;
      this.closed = true;
      setTimeout(() => this.onclose?.(), 0);
    }
  };
}
