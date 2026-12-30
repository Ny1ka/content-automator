import type { AttachmentProps } from '../ui';

/** Something added to the next message. */
export interface Added {
  /** `clip`: a link to a Twitch clip, which is downloaded and edited. `twitch`: a whole stream's page, for its markers.
   *  `replay`: a stream's saved chat, a file from TwitchDownloader. */
  kind: 'footage' | 'clip' | 'style' | 'twitch' | 'replay';
  /** a path or a link */
  value: string;
}

export const VIDEO = ['mp4', 'mov', 'mkv', 'm4v', 'webm', 'flv', 'ts'];
const TWITCH_VOD = /^https?:\/\/(?:www\.|m\.)?twitch\.tv\/videos\/\d+/i;
const TWITCH_CLIP = /^https?:\/\/(?:clips\.twitch\.tv\/(?:embed\?clip=)?|(?:www\.|m\.)?twitch\.tv\/(?:[\w-]+\/)?clip\/)[\w-]+/i;
const LINK = /^https?:\/\/[^\s/]+\.[^\s/]+\S*$/i;

const REPLAY = /\.jsonl?$/i;

const last = (p: string) => p.replace(/\/+$/, '').split('/').pop() || p;

/** A path that can be footage: a video, or something without an extension (a folder). */
export function isFootage(path: string): boolean {
  const name = last(path);
  const dot = name.lastIndexOf('.');
  return dot <= 0 || VIDEO.includes(name.slice(dot + 1).toLowerCase()) || path.endsWith('/');
}

/** A file or folder that was picked or dropped. */
export function fromPath(path: string): Added | null {
  if (REPLAY.test(path)) return { kind: 'replay', value: path };
  return isFootage(path) ? { kind: 'footage', value: path } : null;
}

/** Pasted text that is only a link or a video's path becomes something added; anything else is just text. */
export function fromPaste(text: string): Added | null {
  const t = text.trim().replace(/^file:\/\//, '').replace(/^'(.*)'$/, '$1');
  if (TWITCH_VOD.test(t)) return { kind: 'twitch', value: t };
  if (TWITCH_CLIP.test(t)) return { kind: 'clip', value: t };
  if (LINK.test(t)) return { kind: 'style', value: t };
  if (/^(?:\/|~\/)[^\n]+$/.test(t) && (REPLAY.test(t) || VIDEO.includes(last(t).split('.').pop()!.toLowerCase()))) return fromPath(t);
  return null;
}

/** Without doubles, and with one Twitch page and one saved chat at most (a stream has one of each). */
export function withAdded(now: Added[], more: Added[]): Added[] {
  const out = [...now];
  for (const a of more) {
    if (out.some((x) => x.value === a.value)) continue;
    if (a.kind === 'twitch' || a.kind === 'replay') out.splice(0, out.length, ...out.filter((x) => x.kind !== a.kind));
    out.push(a);
  }
  return out;
}

export function asAttachment(a: Added): AttachmentProps {
  const link = a.value.includes('://');
  const name = link ? a.value.split('://')[1]!.replace(/^www\./, '').replace(/\/$/, '') : last(a.value);
  if (a.kind === 'twitch' || a.kind === 'replay') return { name, meta: 'Chat from this stream', icon: 'chat' };
  if (a.kind === 'clip') return { name, meta: 'Twitch clip', icon: 'film' };
  if (a.kind === 'style') return { name, meta: 'Style to copy' };
  return { name, icon: isFolder(a.value) ? 'folder' : 'film' };
}

const isFolder = (path: string) => !VIDEO.includes(last(path).split('.').pop()!.toLowerCase());

/** What the strip says while footage is added: that's what the message will use. */
export function addedLabel(added: Added[]): string | null {
  const footage = added.filter((a) => a.kind === 'footage' || a.kind === 'clip');
  if (!footage.length) return null;
  if (footage.length > 1) return `The ${footage.length} you added`;
  if (footage[0]!.kind === 'clip') return 'The clip you added';
  return isFolder(footage[0]!.value) ? 'The folder you added' : 'The video you added';
}
