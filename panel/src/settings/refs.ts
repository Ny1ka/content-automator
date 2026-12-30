import type { PresetRef } from '../api/types';
import { basename } from '../app/format';

export const MAX_REFS = 50; // matches styles/store.py: creator presets learn from many clips

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "Dec 18" from an ISO time, in the local time zone. */
export function shortDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : `${MONTHS[d.getMonth()]} ${d.getDate()}`;
}

/** A reference as people say it: the site and the video for a link, the file name for a file. */
export function refLabel(r: Pick<PresetRef, 'kind' | 'value'>): string {
  if (r.kind === 'file') return basename(r.value);
  try {
    const u = new URL(r.value);
    const host = u.hostname.replace(/^(www|m)\./, '');
    const site =
      /(^|\.)youtube\.com$|^youtu\.be$/.test(host) ? 'YouTube'
      : /(^|\.)tiktok\.com$/.test(host) ? 'TikTok'
      : /(^|\.)instagram\.com$/.test(host) ? 'Instagram'
      : /(^|\.)twitch\.tv$/.test(host) ? 'Twitch'
      : host;
    const id = u.searchParams.get('v') ?? u.pathname.split('/').filter(Boolean).pop() ?? '';
    return id ? `${site} · ${id}` : site;
  } catch {
    return r.value;
  }
}
