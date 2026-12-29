import type { IconName } from '../ui';
import type { ItemKind } from '../ui/kinds';
import type { WorkStep } from '../ui';

// What the engine's chat methods return (ai-clipper/chat/service.py). Each part says what to draw.

export interface ChatSummary {
  id: string;
  title: string;
  updated_at: number;
  working: boolean;
  style: string | null;
  current: { job: string; deliverable: string; version: number } | null;
}

/** What the next message will use, for the strip. `count` 0: there are no recordings yet. */
export interface ChatSource {
  label: string;
  icon: IconName;
  count: number;
}

export interface ChatAction {
  id: string;
  label: string;
  args?: Record<string, unknown>;
}

export interface TextPart {
  type: 'text';
  text: string;
  /** a question's choices; picking one sends its words */
  options?: string[];
  /** things to say next, as buttons */
  suggest?: string[];
  /** buttons that do something (`chat.act`) */
  actions?: ChatAction[];
}

export interface FilesPart {
  type: 'files';
  files: { name: string; meta: string; ref: boolean }[];
}

export interface WorkView {
  steps: WorkStep[];
  eta: string;
  paused: boolean;
  summary: string;
  over: boolean;
}

export interface WorkPart {
  type: 'work';
  job_id: string | null;
  view: WorkView;
}

/** `view` is null when the edit's files are gone. */
export interface ResultPart {
  type: 'result';
  job: string;
  deliverable: string;
  version: number;
  view: ResultView | null;
}

export interface ResultView {
  title: string;
  range: string;
  source: string;
  duration: string;
  aspect: string;
  thumbnail: string | null;
  video: string | null;
  timeline: string;
  /** as the user counts them: the first one they saw is 1 */
  version: number;
  /** the version that's open now */
  current: boolean;
  duration_s?: number;
  match: string | null;
}

/** A part of an edit: picked here with two handles, or read from Resolve's timeline. */
export interface ChatRange {
  in_s: number;
  out_s: number;
  /** what to change there; without one, the message says it */
  note?: string;
  /** the edit it's in, and the version it was picked in: its times mean nothing in another */
  job?: string;
  deliverable?: string;
  version?: number;
}

export interface RangePart {
  type: 'range';
  ranges: ChatRange[];
}

/** What a change will do. `undone`: it was made, but they went back to before it. */
export interface PlanPart {
  type: 'plan';
  plan_id: string;
  /** `ask`: which ask a line answers, for leaving it out. `said`: the words it came from, when it was a guess. */
  ops: { kind: ItemKind; label: string; detail: string; ask?: number; said?: string }[];
  status: 'open' | 'applying' | 'applied' | 'undone' | 'discarded' | 'expired';
  /** the version it became */
  n: number | null;
  undo: boolean;
}

/** One moment to pick. */
export interface ClipCardData {
  key: string;
  vod: string;
  id: string;
  title: string;
  /** when it was, and why it stood out */
  why: string;
  duration: string;
  thumbnail: string | null;
  picked: boolean;
  /** a video was made from it */
  made: boolean;
  /** the stream it's from was cleared from storage, so it can't be played */
  gone: boolean;
}

export interface ClipsPart {
  type: 'clips';
  clips: ClipCardData[];
  /** there are others after these */
  more: boolean;
}

export type ChatPart = TextPart | FilesPart | WorkPart | ResultPart | RangePart | PlanPart | ClipsPart;

export interface ChatVersion {
  version: number;
  n: number;
  note: string;
  time: string;
  current: boolean;
}

export interface ChatMessageData {
  id: string;
  thread: string;
  role: 'user' | 'editor';
  created_at: number;
  parts: ChatPart[];
}

export interface ChatThread extends ChatSummary {
  messages: ChatMessageData[];
  source: ChatSource;
  paused: boolean;
}

export interface ChatSend {
  thread?: string | null;
  text: string;
  footage?: string[];
  refs?: string[];
  ranges?: ChatRange[];
  style?: string;
  /** This send's own name: sent again after a lost connection, it isn't answered twice. */
  key?: string;
}

export type ChatEvent =
  | { thread: string; type: 'message'; message: ChatMessageData }
  | { thread: string; type: 'work'; message: string; index: number; view: WorkView }
  | { thread: string; type: 'thread'; summary: ChatSummary }
  | { thread: string; type: 'deleted' };

export interface ChatMethods {
  'chat.list': [{ limit?: number; query?: string }, { threads: ChatSummary[]; source: ChatSource }];
  'chat.get': [{ id: string }, ChatThread];
  'chat.send': [ChatSend, { thread: ChatSummary; message: ChatMessageData }];
  'chat.act': [{ message: string; action: string; args?: Record<string, unknown> }, { ok: boolean }];
  'chat.stop': [{ thread: string }, { stopped: number }];
  'chat.versions': [{ thread: string }, { versions: ChatVersion[] }];
  'chat.use_version': [{ thread: string; version: number }, { versions: ChatVersion[] }];
  'chat.rename': [{ id: string; title: string }, ChatSummary];
  'chat.delete': [{ id: string }, { ok: boolean }];
}
