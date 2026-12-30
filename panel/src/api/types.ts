import type { ChatMethods } from '../chat/types';
import type { IconName } from '../ui';

// Shapes the engine daemon returns (ai-clipper/engine/daemon.py, panel_api.py, settings.py).

export type JobState = 'queued' | 'running' | 'done' | 'failed' | 'cancelled';

export interface Job {
  id: string;
  kind: string;
  params: Record<string, unknown>;
  state: JobState;
  stage: string | null;
  progress: number;
  eta_s: number | null;
  result: Record<string, unknown> | null;
  error: string | null;
  attempts: number;
  created_at: number;
  updated_at: number;
  cancel_requested: boolean;
}

export interface JobEvent {
  seq: number;
  job_id: string;
  type: string;
  data: Record<string, unknown>;
  ts: number;
}

export type ResourceMode = 'background' | 'balanced' | 'fast';

export interface Settings {
  schema: number;
  first_run_done: boolean;
  resource_mode: ResourceMode;
  pause_while_live: boolean;
  /** the "I'm streaming" switch: hold jobs until it's off (M7.2) */
  paused_by_hand: boolean;
  /** a preset slug (a builtin or one of the user's, M4.1), or 'none': the words decide */
  default_preset: string;
  folders: { vods: string; library: string; renders: string; styles: string };
  ai: { tier1: boolean; tier2: boolean };
  media_sources: { commons: boolean; pexels: boolean; freesound: boolean };
  twitch: { client_id: string };
  /** what edits without a style of the user's own include; 'auto' leaves it to the built-in style */
  include: Record<'captions' | 'zooms' | 'sounds' | 'pictures' | 'music', 'auto' | 'on' | 'off'>;
  resolve: { open_edits: boolean; build_anyway: boolean };
  /** outside Resolve; over Resolve the panel is always dark */
  appearance: 'system' | 'dark' | 'light';
}

/** A partial Settings, one level of nesting deep, as `settings.set` accepts it. */
export type SettingsPatch = {
  [K in keyof Settings]?: Settings[K] extends object ? Partial<Settings[K]> : Settings[K];
};

export interface ResolveStatus {
  state: 'connected' | 'offline' | 'missing';
  product?: string;
  version?: string;
  studio?: boolean;
  project?: string | null;
  error?: string;
}

export interface TierStatus {
  enabled: boolean;
  available: boolean;
  name: string;
  size_gb?: number;
  install_job?: string | null;
  /** tier2: whether this Mac has the memory for it, and how much it needs */
  supported?: boolean;
  needs_gb?: number;
  /** tier2: the model that runs today, which can be an earlier one until this one is downloaded */
  using?: string | null;
  /** tier2: whether it’s good enough to find “the part about…” (ADR 0049) */
  finds_parts?: boolean;
}

export interface AiStatus {
  /** the speech-to-text model indexing needs (M7.1: offered at first run) */
  speech?: TierStatus;
  tier1: TierStatus;
  tier2: TierStatus;
  tier3: TierStatus;
}

export interface StorageItem {
  id: string;
  label: string;
  detail: string;
  bytes: number;
}

export interface Storage {
  items: StorageItem[];
  clearable_bytes: number;
}

export interface FolderInfo {
  path: string;
  exists: boolean;
  videos: number;
}

export interface VodFile {
  path: string;
  name: string;
  bytes: number;
  mtime: number;
}

export interface EngineStatus {
  paused: boolean;
  /** why: the switch ("hand") or OBS live ("live") */
  reason?: 'hand' | 'live' | null;
  pause_while_live: boolean;
  obs: { obs_running: boolean; streaming: boolean; recording: boolean };
  resource_mode: ResourceMode;
  workers: number;
}

export interface Candidate {
  rank: number;
  start: number;
  end: number;
  score: number;
  signals: Record<string, number>;
  cues: string[];
  snippet: string;
  reason: string;
}

export type BuildTarget = 'auto' | 'resolve' | 'ffmpeg';

export type BuildPreset = string;

export interface BuildParams {
  vod: string;
  candidate?: number;
  window?: [number, number];
  presets?: BuildPreset[];
  target?: BuildTarget;
  resolve_project?: string;
  clip?: string;
  /** a long-form segment's title, and its activity (picks the music mood) */
  title?: string;
  kind?: string;
}

export interface Deliverable {
  name: string;
  video: string | null;
  ir: string;
  timeline: string | null;
  headless: boolean;
  duration_s: number | null;
  title: string | null;
}

export interface TwitchStatus {
  client_id_set: boolean;
  connected: boolean;
  login: string | null;
  pending: boolean;
}

export interface TwitchStart {
  user_code: string;
  verification_uri: string;
  expires_in: number;
}

export type ClipStatus = 'approved' | 'rejected';

export interface DetectedClip {
  id: string;
  rank: number;
  start: number;
  end: number;
  type: string;
  title: string;
  hook: string;
  preset: Settings['default_preset'] | null;
  score: number;
  signals: { icon: IconName; label: string }[];
  snippet: string;
  segment: { title: string; activity: string; game: string } | null;
  thumb: string | null;
  tier: string;
  model: string;
  status: ClipStatus | null;
}

export interface DetectResult {
  vod_hash: string;
  vod: string | null;
  name: string;
  created: number;
  seconds: number;
  k: number;
  tiers: Record<string, number>;
  sources: string[];
  clips: DetectedClip[];
}

export type SegmentSource = 'detected' | 'markers' | 'timestamps' | 'find';

export interface Segment {
  id: string;
  start: number;
  end: number;
  title: string;
  activity: string;
  source: SegmentSource;
  /** find only: where the best match is, and what's said there */
  hit?: number;
  snippet?: string;
}

export type Aspect = '9:16' | '1:1' | '16:9' | '4:5';

export interface PresetSummary {
  slug: string;
  name: string;
  description: string;
  aspect: Aspect;
  builtin: boolean;
  refs: number;
  /** ISO time Learn Style last ran */
  learned: string | null;
  /** 0–100 style match of recent output vs the references; null until measured */
  score: number | null;
}

/** Set by Learn Style. `needs_download` is from Phase 4, before links were downloaded. */
export type RefStatus = 'measured' | 'missing' | 'failed' | 'needs_download';

export interface PresetRef {
  id: string;
  kind: 'link' | 'file';
  value: string;
  added: string;
  analyzed: string | null;
  status?: RefStatus;
  error?: string;
}

/** One measured number across the references (styles/measure/measure.py `aggregate`). */
export interface LearnedValue {
  median: number;
  min: number;
  max: number;
  n: number;
}

/** What Learn Style found (styles/learn.py), kept in refs.json. */
export interface Learning {
  learned: string;
  references: number;
  /** fields every reference agrees on */
  signature: string[];
  values: Record<string, LearnedValue>;
  choices: Record<string, string>;
  rules: { trigger: string; media: string; share: number; count: number }[];
}

/** The parts of style.json the panel edits; the engine validates every change. */
export interface StyleValues {
  format: { aspect: Aspect; width: number; height: number; min_len_s: number; max_len_s: number };
  pacing: { pause_mode: 'silence' | 'tighten'; max_dead_air_s: number };
  zoom: { enabled: boolean; scale: number; max_per_min: number; style: 'smooth' | 'punch' };
  captions: { enabled: boolean; words_per_card: number; position_y: number; uppercase: boolean; animation: 'none' | 'pop' };
  sfx: { enabled: boolean; gain_db: number };
  music?: { enabled: boolean; gain_db: number };
  audio: { loudness_lufs: number };
  transitions?: { kind: 'cut' | 'fade' | 'dip' | 'whip' | 'zoom'; duration_s: number };
  /** pass 6 media inserts (Phase 5); learned from the references' inserts */
  inserts?: { enabled: boolean; per_min: number; placement: 'full' | 'band' | 'box' };
  provenance?: Record<string, 'builtin' | 'hand' | 'measured'>;
}

/** One style-check metric (styles/check.py `Result`). */
export interface CheckMetric {
  name: string;
  label: string;
  value: number | null;
  target: number;
  lo: number;
  hi: number;
  unit: string;
  status: 'in' | 'low' | 'high' | 'na';
  score: number;
  source: 'references' | 'preset';
  note: string;
}

export interface CheckIssue {
  code: string;
  severity: 'fail' | 'warn';
  t: number | null;
  message: string;
}

/** The latest output style check of an edit made with this preset. */
export interface LastCheck {
  score: number | null;
  metrics: CheckMetric[];
  qc: CheckIssue[];
  video: string;
  checked: string;
}

export interface PresetDetail extends PresetSummary {
  style: StyleValues;
  style_md: string;
  references: PresetRef[];
  folder: string;
  learning?: Learning | null;
  /** report.html in the preset folder, once learned */
  report?: string | null;
  last_check?: LastCheck | null;
}

export type StylePatch = { [K in keyof StyleValues]?: Partial<NonNullable<StyleValues[K]>> } & { description?: string };

/** The media library, the picture-search model and the online sources (Settings › Media, Phase 5). */
export interface MediaStatus {
  library: { folder: string; files: number; by_folder: Record<string, number>; embedded: number; scan_job: string | null };
  clip: { installed: boolean; name: string; size_mb: number; install_job: string | null };
  sources: Settings['media_sources'];
  /** whether a key is saved in the Keychain, per keyed source (never the key itself) */
  keys: { pexels: boolean; freesound: boolean };
}
export type KeyedSource = keyof MediaStatus['keys'];

/** Polish (Phase 6): a range of a built edit, its items, plans and versions (engine/polish.py). */
export type PolishChipKind = 'clip' | 'zoom' | 'media' | 'caption' | 'effect' | 'sfx' | 'music';
export interface PolishChip { ids: string[]; kind: PolishChipKind; label: string; meta: string | null }
export interface PolishLane { name: string; items: { id: string; start: number; end: number; label: string }[] }
export interface PolishVersion { id: string; version: number; note: string; time: string; current: boolean; base: number | null }
export interface PolishRange { in: number; out: number; in_s: number; out_s: number; label: string }
export interface PolishMarker { in: number; out: number; note: string }
export interface PolishSlot extends PolishMarker { id: string }
export interface PolishRangeView {
  job: string;
  deliverable: string;
  version: number;
  timeline: string;
  preset: string | null;
  fps: number;
  range: PolishRange;
  view: { start_s: number; end_s: number };
  chips: PolishChip[];
  lanes: PolishLane[];
  transcript: string;
  versions: PolishVersion[];
}
export type PolishSelection =
  | ({ state: 'ok'; in_out?: boolean; reviews?: PolishMarker[]; slots?: PolishSlot[] } & PolishRangeView)
  | { state: 'no_range'; job: string; deliverable: string; version: number; timeline: string; preset: string | null; versions: PolishVersion[] }
  | { state: 'not_ours'; timeline: string }
  | { state: 'offline' }
  | { state: 'no_timeline' };
export interface PolishSelect { job?: string; deliverable?: string; version?: number; in?: number; out?: number; targets?: string[] }
export interface PolishPlanLine { verb: string; target: string; detail: string }
export type PolishOutcome =
  | { kind: 'plan'; plan_id: string; ops: ({ op: string } & Record<string, unknown>)[]; lines: PolishPlanLine[]; warnings: string[]; version: number; source: string; say: string; range: string }
  | { kind: 'ask'; question: string; options: string[]; source: string }
  | { kind: 'say'; text: string; source: string };
/** polish.apply job result */
export interface PolishApplied {
  job: string;
  deliverable: string;
  version: number;
  timeline: string;
  video?: string;
  warning?: string;
  reconciled?: number;
  resolve_error?: string;
  resolve?: { mode?: string; timeline?: string };
  versions: PolishVersion[];
}
export interface PolishSuggestion { id: string; text: string; patch: StylePatch; evidence: number }

/** engine/edit.py `Understanding`: the guidance read back, with no AI. */
export interface EditUnderstanding {
  format: 'short' | 'long' | 'square' | null;
  length_s: number | null;
  count: number;
  which: string | null;
  style: string[];
  unread: string[];
  notes: string[];
  chips: { kind: string; icon: string; label: string }[];
}
export interface EditStart {
  /** one video, or several (a folder): New edit finds the right part in any of them */
  footage: string | string[];
  guidance?: string;
  /** a saved style's slug, or `refs` + `style_name` to learn a new one */
  style?: string;
  refs?: string[];
  style_name?: string;
  /** [start_s, end_s] of the (one) video: "Use 0:48:12 instead" */
  window?: [number, number];
  target?: 'auto' | 'resolve' | 'ffmpeg';
}
export interface EditFootage { path: string; name: string; duration_s: number | null; height: number | null; indexed: boolean }
/** edit.footage: a chosen file, or a folder's videos (newest first; `more` past the cap) */
export interface EditFootageList { folder: string | null; videos: EditFootage[]; more: number }
/** engine/panel_api.py `style_summary` */
export interface StyleCheck { score: number | null; measured: boolean; off: string[]; issues: string[]; warnings: string[]; retries: number }
export interface EditDeliverable {
  name: string;
  job: string;
  video: string | null;
  ir: string;
  timeline: string | null;
  duration_s: number | null;
  title: string | null;
  window: [number, number];
  style: StyleCheck | null;
  moment: { start: number; end: number; label: string };
  /** the video this edit came from */
  footage?: string;
  applied?: string[];
  skipped?: { ask: string; why: string }[];
  version?: number;
}
/** the `edit` job's result */
export interface EditResult {
  style: string;
  style_name: string;
  understood: EditUnderstanding;
  deliverables: EditDeliverable[];
  alternatives: { start: number; end: number; label: string; footage?: string }[];
  target: 'resolve' | 'ffmpeg';
  /** how many videos it looked through, and any it couldn't read */
  searched?: number;
  unreadable?: { path: string; why: string }[];
}

/** method -> [params, result] */
export interface Methods extends ChatMethods {
  ping: [Record<string, never>, { ok: boolean; version: string; pid: number }];
  'jobs.list': [{ states?: JobState[]; kind?: string; limit?: number }, Job[]];
  'jobs.cancel': [{ id: string }, Job];
  'index.submit': [{ vod: string; twitch_vod?: string; chat_path?: string }, Job];
  'resolve.status': [Record<string, never>, ResolveStatus];
  'settings.get': [Record<string, never>, Settings];
  'settings.set': [SettingsPatch, Settings];
  'ai.status': [Record<string, never>, AiStatus];
  'ai.installTier2': [Record<string, never>, Job];
  'ai.installSpeech': [Record<string, never>, Job];
  'storage.get': [Record<string, never>, Storage];
  'storage.clear': [Record<string, never>, Storage & { freed_bytes: number }];
  'folders.inspect': [{ path: string }, FolderInfo];
  'vods.list': [{ limit?: number }, VodFile[]];
  'engine.status': [Record<string, never>, EngineStatus];
  'find.candidates': [{ vod: string; k?: number }, { candidates: Candidate[] }];
  'build.submit': [BuildParams, Job];
  'files.reveal': [{ path: string }, { ok: boolean }];
  'clips.detect': [{ vod: string; k?: number }, Job];
  'clips.video': [{ vod: string; id: string }, { path: string }];
  'clips.list': [{ vod?: string }, DetectResult | null];
  'clips.review': [{ vod: string; id: string; status: ClipStatus | null }, { reviews: Record<string, ClipStatus> }];
  'clips.preview': [{ vod: string; id: string }, { project: string; timeline: string; in: number; out: number }];
  'segments.list': [{ vod: string; source: SegmentSource; text?: string }, { vod: string | null; vod_hash: string; segments: Segment[] }];
  'presets.list': [Record<string, never>, { presets: PresetSummary[] }];
  'presets.get': [{ slug: string }, PresetDetail];
  'presets.create': [{ name: string; base?: string }, PresetSummary];
  'presets.duplicate': [{ slug: string; name?: string }, PresetSummary];
  'presets.rename': [{ slug: string; name: string }, PresetSummary];
  'presets.update': [{ slug: string; patch: StylePatch }, PresetDetail];
  'presets.values': [{ slug: string; patch: StylePatch }, Record<string, unknown>];
  'presets.putBack': [{ slug: string; was: Record<string, unknown>; now: Record<string, unknown> }, Record<string, unknown>];
  'presets.delete': [{ slug: string }, { ok: boolean; trash: string }];
  'presets.addRef': [{ slug: string; value: string }, PresetDetail];
  'presets.removeRef': [{ slug: string; id: string }, PresetDetail];
  'presets.export': [{ slug: string; dest?: string }, { path: string }];
  'presets.import': [{ path: string }, PresetSummary];
  'presets.learn': [{ slug: string }, Job];
  'presets.openReport': [{ slug: string }, { ok: boolean }];
  'twitch.status': [Record<string, never>, TwitchStatus];
  'twitch.connectStart': [{ client_id?: string }, TwitchStart];
  'twitch.connectPoll': [Record<string, never>, { state: 'idle' | 'pending' | 'connected' | 'expired'; login?: string }];
  'twitch.openActivate': [Record<string, never>, { ok: boolean }];
  'twitch.disconnect': [Record<string, never>, TwitchStatus];
  'media.status': [Record<string, never>, MediaStatus];
  'media.scan': [Record<string, never>, Job];
  'media.installClip': [Record<string, never>, Job];
  'media.setKey': [{ source: KeyedSource; key: string }, { keys: MediaStatus['keys'] }];
  'media.clearKey': [{ source: KeyedSource }, { keys: MediaStatus['keys'] }];
  'media.addLink': [{ url: string }, Job];
  'polish.selection': [PolishSelect, PolishSelection];
  'polish.request': [Required<Pick<PolishSelect, 'job' | 'deliverable' | 'in' | 'out'>> & Pick<PolishSelect, 'version' | 'targets'> & { text: string }, PolishOutcome];
  'polish.apply': [{ plan_id: string }, Job];
  'polish.discard': [{ plan_id: string }, { ok: boolean }];
  'polish.versions': [{ job: string; deliverable: string }, { versions: PolishVersion[] }];
  'polish.revert': [{ job: string; deliverable: string; version: number }, { version: number; timeline: string; versions: PolishVersion[]; resolve?: string; resolve_error?: string }];
  'polish.suggestions': [{ preset: string }, { preset: string; editable: boolean; suggestions: PolishSuggestion[] }];
  'polish.dismiss': [{ preset: string; id: string; accepted?: boolean }, { ok: boolean }];
  'edit.understand': [{ guidance: string; style?: string }, EditUnderstanding];
  'edit.footage': [{ path: string }, EditFootageList];
  'edit.start': [EditStart, Job];
  /** `version`: which one to open; the current one without it. */
  /** This window shows the engine's notifications itself, so that a click on one opens its chat. `missed`: it couldn't
   *  show the last one, so the engine does. */
  'notify.here': [{ on: boolean; missed?: boolean }, { ok: boolean }];
  'edit.resolve': [{ job: string; deliverable: string; version?: number }, Job];
}
export type Method = keyof Methods;

/** Something finished or failed. `thread`: the chat it was asked for in. */
export interface EngineNotice {
  title: string;
  body: string;
  thread: string | null;
}
