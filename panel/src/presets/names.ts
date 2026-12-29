import { useRpc } from '../app/daemon';

/** Builtin names, for before the list loads (and for an older engine without presets.list). */
export const BUILTIN_NAMES: Record<string, string> = {
  shorts_9x16: 'Vertical short',
  shorts_1x1: 'Square short',
  longform_16x9: 'Long-form',
};

/** slug → the name the user sees. */
export function usePresetNames(): (slug: string) => string {
  const list = useRpc('presets.list');
  const names = new Map((list.data?.presets ?? []).map((p) => [p.slug, p.name]));
  // "No style" still starts these screens' builds from the vertical short (panel_api.default_preset)
  return (slug) => names.get(slug === 'none' ? 'shorts_9x16' : slug) ?? BUILTIN_NAMES[slug === 'none' ? 'shorts_9x16' : slug] ?? slug;
}
