import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from 'react';

const ITEMS = '[role^="menuitem"]';

/** Open/close for a small menu: focus moves in and back out, arrows move, Escape and a click elsewhere close. */
export function useMenu<T extends HTMLElement>(initial = false) {
  const [open, setOpen] = useState(initial);
  const box = useRef<T>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(initial);

  const close = useCallback((refocus = true) => {
    setOpen(false);
    if (refocus) opener.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open]);

  useEffect(() => {
    if (open && !wasOpen.current) box.current?.querySelector<HTMLElement>(ITEMS)?.focus();
    wasOpen.current = open;
  }, [open]);

  const onKeyDown = (e: KeyboardEvent) => {
    if (!open) return;
    if (e.key === 'Escape') {
      e.stopPropagation();
      close();
      return;
    }
    if (e.key === 'Tab') {
      setOpen(false);
      return;
    }
    const items = [...(box.current?.querySelectorAll<HTMLElement>(ITEMS) ?? [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: at + 1, ArrowUp: at < 0 ? items.length - 1 : at - 1, Home: 0, End: items.length - 1 }[e.key];
    if (to === undefined || !items.length) return;
    e.preventDefault();
    items[(to + items.length) % items.length]?.focus();
  };

  return { open, setOpen, close, box, opener, onKeyDown };
}
