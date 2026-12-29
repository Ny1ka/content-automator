import './AspectGlyph.css';

/** A small frame in the edit's shape: tall, square or wide. */
export function AspectGlyph({ aspect = '16:9', size = 26 }: { aspect?: string; size?: number }) {
  const [w = 16, h = 9] = aspect.split(':').map(Number);
  const [W, H] = w >= h ? [size, Math.round((size * h) / w)] : [Math.round((size * w) / h), size];
  return (
    <span className="ca-aspect" aria-hidden style={{ width: `${size}px`, height: `${size}px` }}>
      <span className="ca-aspect__frame" style={{ width: `${W}px`, height: `${H}px` }} />
    </span>
  );
}
