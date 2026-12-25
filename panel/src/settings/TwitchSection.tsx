import { useEffect, useState } from 'react';
import type { TwitchStart } from '../api/types';
import { useDaemon, useRpc } from '../app/daemon';
import { plainError } from '../app/format';
import { Banner, Button, Field, SettingRow, SettingsSection, TextField } from '../ui';
import './TwitchSection.css';

const POLL_MS = 5000;

/** Device-code login: the user types a short code on twitch.tv/activate; the daemon keeps the token in the Keychain. */
export function TwitchSection({ pollMs = POLL_MS }: { pollMs?: number }) {
  const { client } = useDaemon();
  const status = useRpc('twitch.status');
  const [clientId, setClientId] = useState('');
  const [code, setCode] = useState<TwitchStart | null>(null);
  const [error, setError] = useState<string>();
  const [setup, setSetup] = useState(false); // the Client ID field shows once you start connecting

  async function run(fn: () => Promise<unknown>) {
    setError(undefined);
    try {
      await fn();
    } catch (e) {
      setError(plainError(e instanceof Error ? e.message : String(e)));
    }
  }

  useEffect(() => {
    if (!code) return;
    const t = setInterval(() => {
      void run(async () => {
        const r = await client.call('twitch.connectPoll');
        if (r.state === 'pending') return;
        setCode(null);
        if (r.state === 'expired') setError('The code expired. Connect again to get a new one.');
        status.reload();
      });
    }, pollMs);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code, client, pollMs]);

  const s = status.data;
  const start = () =>
    run(async () => {
      const r = await client.call('twitch.connectStart', clientId.trim() ? { client_id: clientId.trim() } : {});
      setCode(r);
    });

  let body;
  if (s?.connected) {
    body = (
      <SettingRow
        label={`Connected as ${s.login ?? 'your account'}`}
        hint="Chat replays, markers and viewer clips are read when you add a Twitch link to a job"
        control={
          <Button size="sm" variant="ghost" onClick={() => run(async () => status.set(await client.call('twitch.disconnect')))}>
            Disconnect
          </Button>
        }
      />
    );
  } else if (code) {
    body = (
      <div className="ca-stack" role="status" aria-live="polite">
        <p className="caption" style={{ margin: 0 }}>
          On twitch.tv/activate, enter this code. This panel connects by itself once you approve.
        </p>
        <p className="display ca-twitch-code" aria-label={`Code ${code.user_code.split('').join(' ')}`}>
          {code.user_code}
        </p>
        <div className="ca-row">
          <Button size="sm" onClick={() => run(() => client.call('twitch.openActivate'))}>
            Open twitch.tv/activate
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setCode(null)}>
            Cancel
          </Button>
        </div>
      </div>
    );
  } else {
    body = (
      <>
        {s && !s.client_id_set && setup ? (
          <Field
            id="twitch-client"
            label="Client ID"
            hint="Register an app at dev.twitch.tv/console (category Application Integration, client type Public) and paste its client ID"
          >
            <TextField id="twitch-client" mono spellCheck={false} autoComplete="off" value={clientId} onChange={(e) => setClientId(e.target.value)} />
          </Field>
        ) : null}
        <SettingRow
          label="Not connected"
          hint="Clip detection works without Twitch, with fewer signals"
          control={
            <Button
              size="sm"
              disabled={!s || (setup && !s.client_id_set && !clientId.trim())}
              onClick={() => (s && !s.client_id_set && !setup ? setSetup(true) : void start())}
            >
              Connect Twitch
            </Button>
          }
        />
      </>
    );
  }

  return (
    <SettingsSection title="Twitch" hint="Reads chat replays, markers and viewer clips from your own channel. Read-only.">
      {body}
      {error ? (
        <Banner tone="danger" icon="alert" compact>
          {error}
        </Banner>
      ) : null}
    </SettingsSection>
  );
}
