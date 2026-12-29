import type { IconName } from '../ui';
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
  version: number;
  current: number;
  match: string | null;
}

export type ChatPart = TextPart | FilesPart | WorkPart | ResultPart | { type: 'range' };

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
  'chat.rename': [{ id: string; title: string }, ChatSummary];
  'chat.delete': [{ id: string }, { ok: boolean }];
}
