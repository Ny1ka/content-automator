import './Thinking.css';

export interface ThinkingProps {
  text: string;
}

/** One line with a sweep of light across it: the editor is working on what the line says. */
export function Thinking({ text }: ThinkingProps) {
  return (
    <span className="ca-thinking" role="status">
      {text}
    </span>
  );
}
