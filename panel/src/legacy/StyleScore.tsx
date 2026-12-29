import './StyleScore.css';

export interface StyleScoreProps {
  score: number;
  label?: string;
}

export function StyleScore({ score, label = 'style match vs references' }: StyleScoreProps) {
  return (
    <div className="ca-score">
      <span className="display">{score}</span>
      <span className="caption ca-muted">{label}</span>
    </div>
  );
}
