import type { ReactNode } from 'react';
import {
  Badge,
  Banner,
  Button,
  ChatMessage,
  Chip,
  ClipCard,
  Field,
  ICON_NAMES,
  Icon,
  IconButton,
  MetricRow,
  PanelBar,
  Progress,
  SegmentedControl,
  SettingRow,
  SettingsSection,
  Slider,
  StatusBadge,
  TextArea,
  TextField,
  Timecode,
  Toggle,
  VersionList,
} from '../ui';
import './Gallery.css';

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="ca-gallery__section" aria-labelledby={`g-${title}`}>
      <h2 id={`g-${title}`} className="heading">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** Every ported component in its main states. Playwright screenshots this page at 360 and 560 px (#/gallery). */
export function Gallery() {
  return (
    <div className="ca-gallery">
      <PanelBar title="Content Automator" onSettings={() => undefined} onNew={() => undefined} />
      <main className="ca-gallery__body">
        <h1 className="title">Components</h1>

        <Section title="Buttons">
          <div className="ca-row">
            <Button variant="primary" icon="play">Build 2</Button>
            <Button>Open in Resolve</Button>
            <Button variant="ghost">Discard</Button>
            <Button variant="danger" icon="trash">Clear cache</Button>
          </div>
          <div className="ca-row">
            <Button size="sm">Small</Button>
            <Button size="lg" variant="primary">Connect Resolve</Button>
            <Button loading>Rendering</Button>
            <Button disabled>Disabled</Button>
          </div>
          <div className="ca-row">
            <IconButton icon="refresh" label="Retry" />
            <IconButton icon="check" label="Approve clip" variant="secondary" active />
            <IconButton icon="send" label="Send request" variant="primary" />
            <IconButton icon="x" label="Reject clip" size="sm" />
          </div>
        </Section>

        <Section title="Status">
          <div className="ca-row">
            {(['queued', 'running', 'done', 'review', 'failed', 'paused'] as const).map((s) => (
              <StatusBadge key={s} status={s} />
            ))}
          </div>
          <div className="ca-row">
            <Badge tone="range" icon="flag">
              00:42–01:10
            </Badge>
            <Badge tone="warn" icon="alert">
              Low confidence
            </Badge>
            <Badge dot={false}>Funny</Badge>
          </div>
          <Progress value={64} label="Indexing · vision" detail="6 min left" />
          <Progress label="Preparing" />
          <Progress value={30} label="Render failed" tone="danger" />
          <Banner tone="danger" title="Can't reach DaVinci Resolve." action={<Button size="sm">Retry</Button>}>
            Open Resolve Studio 21.1 or later.
          </Banner>
          <Banner tone="signal" title="Built in Resolve as shorts_9x16_v2" />
          <Banner tone="warn" compact title="Two captions overlap the facecam." />
          <Banner title="On this Mac">Detection and polish run on this Mac. Nothing is uploaded.</Banner>
        </Section>

        <Section title="Forms">
          <Field id="g-vod" label="VOD folder" hint="Where your stream recordings land.">
            <TextField id="g-vod" defaultValue="~/Movies/Streams" mono />
          </Field>
          <Field id="g-title" label="Clip title" error="Keep titles under 80 characters.">
            <TextField id="g-title" invalid defaultValue="Guesses Peru from one bollard" />
          </Field>
          <Field id="g-notes" label="Notes">
            <TextArea id="g-notes" placeholder="Anything the editor should know" />
          </Field>
          <SegmentedControl
            label="Resource mode"
            options={[
              { value: 'bg', label: 'Background' },
              { value: 'bal', label: 'Balanced' },
              { value: 'fast', label: 'Fast' },
            ]}
            defaultValue="bal"
          />
          <Toggle label="Pause while I'm live" defaultChecked />
          <Toggle label="Use cloud models" />
          <Slider label="Zoom strength" min={1} max={2} step={0.05} defaultValue={1.25} format={(v) => `${v.toFixed(2)}×`} />
        </Section>

        <Section title="Settings">
          <SettingsSection title="AI models" hint="The editor tries these in order.">
            <SettingRow label="Rules" hint="Silence, loudness and layout rules" control={<Badge>Always on</Badge>} />
            <SettingRow label="Apple on-device model" hint="Available on this Mac" control={<Toggle defaultChecked />} />
            <SettingRow label="Qwen3.5 9B (local)" hint="Not downloaded · 6.8 GB" control={<Button size="sm" icon="download">Download</Button>} />
          </SettingsSection>
        </Section>

        <Section title="Editing">
          <div className="ca-row">
            <Chip kind="zoom" label="Zoom" />
            <Chip kind="caption" label="Captions" onClick={() => undefined} />
            <Chip kind="range" label="0:42 to 1:10" onRemove={() => undefined} />
            <Timecode>01:00:42:12</Timecode>
          </div>
        </Section>

        <Section title="Cards">
          <ClipCard title="Sketch is funny, he's there I think" why="1:52:53. Laughter and a chat spike" duration="0:27" status="approved" onToggle={() => undefined} />
          <ClipCard title="Timmy's street clip" why="1:46:14. Laughter" duration="0:40" onToggle={() => undefined} />
        </Section>

        <Section title="Changes">
          <ChatMessage role="user">Make the captions bigger and yellow.</ChatMessage>
          <ChatMessage role="editor">Two changes, both in that part. Nothing else moves.</ChatMessage>
          <VersionList
            versions={[
              { id: 'v3', note: 'Removed the second zoom', time: '2 min ago', current: true },
              { id: 'v2', note: 'Bigger captions', time: '10 min ago' },
              { id: 'v1', note: 'First build', time: '1 h ago' },
            ]}
          />
        </Section>

        <Section title="Quality">
          <MetricRow label="Cuts per minute" value={14} min={10} max={18} />
          <MetricRow label="Zooms per minute" value={7} min={1} max={4} />
        </Section>

        <Section title="Icons">
          <div className="ca-gallery__icons">
            {ICON_NAMES.map((n) => (
              <span key={n} className="ca-gallery__icon caption ca-muted">
                <Icon name={n} />
                {n}
              </span>
            ))}
          </div>
        </Section>
      </main>
    </div>
  );
}
