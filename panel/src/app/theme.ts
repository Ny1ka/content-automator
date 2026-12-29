/** The Resolve panel is always dark; the menu-bar app follows the Mac's appearance (M7.2), or
 * the one chosen in Settings. */
export type ThemeMode = 'dark' | 'light' | 'system';

export function systemTheme(): 'dark' | 'light' {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
}

/** Set `data-theme` on <html> now and, for 'system', whenever the appearance changes. Returns a stop function. */
export function applyTheme(mode: ThemeMode, root: HTMLElement = document.documentElement): () => void {
  if (mode !== 'system') {
    root.dataset.theme = mode;
    return () => {};
  }
  root.dataset.theme = systemTheme();
  const mq = window.matchMedia?.('(prefers-color-scheme: light)');
  if (!mq) return () => {};
  const on = () => {
    root.dataset.theme = systemTheme();
  };
  mq.addEventListener('change', on);
  return () => mq.removeEventListener('change', on);
}
