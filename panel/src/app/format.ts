export function fmtBytes(n: number): string {
  if (n < 1000) return `${n} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let v = n;
  let i = -1;
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000;
    i++;
  }
  return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
}

export function fmtEta(s: number | null | undefined): string | undefined {
  if (s == null || !Number.isFinite(s) || s < 0) return undefined;
  if (s < 60) return 'Under a minute left';
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min left`;
  const h = Math.floor(m / 60);
  return `${h} h ${m % 60} min left`;
}

export function fmtClock(epochS: number, now = Date.now()): string {
  const d = new Date(epochS * 1000);
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const today = new Date(now).toDateString() === d.toDateString();
  return today ? time : `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${time}`;
}

/** How long ago, as short as it goes: "now", "5m", "2h", "10d". */
export function ago(epochS: number, now = Date.now()): string {
  const m = Math.max(0, Math.floor((now / 1000 - epochS) / 60));
  return m < 1 ? 'now' : m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m / 60)}h` : `${Math.floor(m / 1440)}d`;
}

export function basename(p: string): string {
  return p.split('/').filter(Boolean).pop() ?? p;
}

/** The first line of an engine error, without the exception class name. */
export function plainError(e: string | null | undefined): string {
  if (!e) return 'Something went wrong. See the job log.';
  const line = e.split('\n')[0] ?? e;
  return line.replace(/^[A-Za-z_.]*(Error|Exception|Unavailable|Failed)?: /, '');
}
