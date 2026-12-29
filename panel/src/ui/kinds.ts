import type { IconName } from './Icon';

export type ItemKind = 'zoom' | 'caption' | 'media' | 'sfx' | 'music' | 'cut' | 'effect' | 'clip' | 'range';

export const KIND_ICON: Record<ItemKind, IconName> = {
  zoom: 'zoom',
  caption: 'type',
  sfx: 'sfx',
  media: 'image',
  music: 'music',
  cut: 'scissors',
  effect: 'contrast',
  clip: 'film',
  range: 'flag',
};
