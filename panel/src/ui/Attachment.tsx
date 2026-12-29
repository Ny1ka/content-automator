import { Icon, type IconName } from './Icon';
import './Attachment.css';

export interface AttachmentProps {
  name: string;
  meta?: string;
  icon?: IconName;
  onRemove?: () => void;
}

/** A video, folder or link added to a message. */
export function Attachment({ name, meta, icon = 'film', onRemove }: AttachmentProps) {
  return (
    <div className="ca-file">
      <span className="ca-file__icon" aria-hidden>
        <Icon name={icon} size={16} />
      </span>
      <span className="ca-file__text">
        <span className="ca-file__name ca-truncate" title={name}>
          {name}
        </span>
        {meta ? <span className="caption ca-file__meta ca-truncate">{meta}</span> : null}
      </span>
      {onRemove ? (
        <button type="button" className="ca-file__x" aria-label={`Remove ${name}`} onClick={onRemove}>
          <Icon name="x" size={12} />
        </button>
      ) : null}
    </div>
  );
}
