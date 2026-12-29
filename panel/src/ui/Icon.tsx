import { cx } from './cx';

const ICONS = {
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  play: '<path d="M8 5.5v13l10-6.5z"/>',
  pause: '<path d="M9 5v14M15 5v14"/>',
  send: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
  alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.01"/>',
  info: '<circle cx="12" cy="12" r="8"/><path d="M12 11v5M12 8v.01"/>',
  'chevron-right': '<path d="M9 6l6 6-6 6"/>',
  'chevron-left': '<path d="M15 6l-6 6 6 6"/>', // only the old PanelHeader; `back` replaces it
  'chevron-down': '<path d="M6 9l6 6 6-6"/>',
  sliders: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
  film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
  zoom: '<path d="M4 9V5h4M16 5h4v4M20 15v4h-4M8 19H4v-4"/><circle cx="12" cy="12" r="2.5"/>',
  type: '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
  sfx: '<path d="M4 10v4h3l5 4V6L7 10z"/><path d="M16 9.5a3.5 3.5 0 0 1 0 5M18.5 7a7 7 0 0 1 0 10"/>',
  image: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9.5" cy="10" r="1.5"/><path d="M20 16l-5-5-9 8"/>',
  music: '<path d="M9 17V6l10-2v11"/><circle cx="6.5" cy="17" r="2.5"/><circle cx="16.5" cy="15" r="2.5"/>',
  scissors: '<circle cx="6" cy="7" r="2.5"/><circle cx="6" cy="17" r="2.5"/><path d="M8 8.5L19 18M8 15.5L19 6"/>',
  lock: '<rect x="6" y="11" width="12" height="9" rx="2"/><path d="M9 11V8a3 3 0 0 1 6 0v3"/>',
  layers: '<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4"/>',
  chat: '<path d="M5 6h14v10h-9l-4 3v-3H5z"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.5M4 5v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5M20 19v-4h-4"/>',
  trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12"/>',
  contrast: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  messages: '<path d="M4 5h12v8H8l-4 3z"/><path d="M16 9h4v8l-3-2h-6v-2"/>',
  laugh: '<circle cx="12" cy="12" r="8"/><path d="M8.5 13.5a4 4 0 0 0 7 0z"/><path d="M9 9.5v.01M15 9.5v.01"/>',
  flag: '<path d="M6 20V4h11l-2 4 2 4H6"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" stroke="none"/>',
  menu: '<path d="M5 9h14M5 15h9"/>',
  back: '<path d="M15 6l-6 6 6 6"/>',
  wand: '<path d="M5 19L15.5 8.5M13.5 6.5l4 4"/><path d="M18 3v3M16.5 4.5h3M7 5v3M5.5 6.5h3"/>',
  edit: '<path d="M13 5H7a2.5 2.5 0 0 0-2.5 2.5V17A2.5 2.5 0 0 0 7 19.5h9.5A2.5 2.5 0 0 0 19 17v-6"/><path d="M18.5 3.5l2 2L12 14l-3 1 1-3z"/>',
  minimize: '<rect x="4" y="5" width="16" height="14" rx="2.5"/><path d="M15 5v14M8 9.5l2.5 2.5L8 14.5"/>',
  folder: '<path d="M3.5 8a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
  gear: '<path d="M10.3 3.5h3.4l.6 2.5 1.8 1 2.5-.7 1.7 2.9-1.9 1.8v2l1.9 1.8-1.7 2.9-2.5-.7-1.8 1-.6 2.5h-3.4l-.6-2.5-1.8-1-2.5.7-1.7-2.9L5.6 13v-2L3.7 9.2l1.7-2.9 2.5.7 1.8-1z"/><circle cx="12" cy="12" r="2.7"/>',
} as const;

export type IconName = keyof typeof ICONS;
export const ICON_NAMES = Object.keys(ICONS) as IconName[];

export interface IconProps {
  name: IconName;
  size?: number;
  label?: string;
  className?: string;
}

/** Stroke icon on a 24px grid, drawn in currentColor. Decorative unless `label` is given. */
export function Icon({ name, size = 16, label, className }: IconProps) {
  return (
    <svg
      className={cx('ca-icon', className)}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
      // Static, trusted path data from the table above (never user input).
      dangerouslySetInnerHTML={{ __html: ICONS[name] ?? '' }}
    />
  );
}
