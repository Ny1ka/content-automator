import { useEffect, useState } from 'react';
import { host } from '../api/host';
import { Button, Field, TextField } from '../ui';

export interface FolderFieldProps {
  id: string;
  label: string;
  value: string;
  hint?: string;
  onChange: (path: string) => void;
}

const isPath = (p: string) => p.startsWith('/') || p.startsWith('~');

/** A folder path with Choose (the macOS picker inside Resolve; typing the path in a browser). */
export function FolderField({ id, label, value, hint, onChange }: FolderFieldProps) {
  const chooser = host()?.chooseFolder;
  const [draft, setDraft] = useState(value);
  const [error, setError] = useState<string>();
  useEffect(() => setDraft(value), [value]);

  function commit(next: string) {
    const v = next.trim();
    if (v === value) return setError(undefined);
    if (!isPath(v)) return setError('Use a full path, like ~/Movies');
    setError(undefined);
    onChange(v);
  }

  return (
    <Field id={id} label={label} hint={error ? undefined : hint} error={error}>
      <div className="ca-row ca-folder">
        <TextField
          id={id}
          mono
          value={draft}
          readOnly={!!chooser}
          invalid={!!error}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => commit(draft)}
          onKeyDown={(e) => e.key === 'Enter' && commit(draft)}
        />
        {chooser ? (
          <Button
            size="sm"
            onClick={async () => {
              const p = await chooser(value);
              if (p) commit(p);
            }}
          >
            Choose
          </Button>
        ) : null}
      </div>
    </Field>
  );
}
