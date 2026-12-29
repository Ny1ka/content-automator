import { useEffect, useRef, useState } from 'react';
import { host } from '../api/host';

/** Files dropped anywhere on the panel. True while some are held over it. */
export function useDrop(onPaths: (paths: string[]) => void): boolean {
  const [over, setOver] = useState(false);
  const take = useRef(onPaths);
  take.current = onPaths;
  useEffect(() => {
    const sub = host()?.onFileDrop;
    if (sub) {
      return sub((e) => {
        setOver(e.type === 'over');
        if (e.type === 'drop') take.current(e.paths);
      });
    }
    const files = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
    const onOver = (e: DragEvent) => {
      if (!files(e)) return;
      e.preventDefault();
      setOver(true);
    };
    const onLeave = (e: DragEvent) => e.relatedTarget === null && setOver(false);
    const onDrop = (e: DragEvent) => {
      if (!files(e)) return;
      e.preventDefault();
      setOver(false);
      take.current(Array.from(e.dataTransfer!.files).map((f) => host()?.pathForFile?.(f) ?? ''));
    };
    window.addEventListener('dragover', onOver);
    window.addEventListener('dragleave', onLeave);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('dragover', onOver);
      window.removeEventListener('dragleave', onLeave);
      window.removeEventListener('drop', onDrop);
    };
  }, []);
  return over;
}
