import type { ReactNode } from 'react';
import {
  Badge,
  Banner,
  Button,
  ChatMessage,
  Chip,
  ClipCard,
  Composer,
  EmptyState,
  Field,
  ICON_NAMES,
  Icon,
  IconButton,
  JobRow,
  MetricRow,
  PanelHeader,
  PlanPreview,
  PresetCard,
  Progress,
  RangeTimeline,
  SegmentedControl,
  SettingRow,
  SettingsSection,
  Slider,
  StatusBadge,
  StyleScore,
  Tabs,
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
      <PanelHeader connection="connected" actions={<IconButton icon="sliders" label="Settings" />} />
      <PanelHeader connection="offline" actions={<Button size="sm" icon="refresh">Retry</Button>} />
      <PanelHeader connection="headless" />
      <PanelHeader title="Settings" onBack={() => undefined} />
      <Tabs
        items={[
          { id: 'jobs', label: 'Jobs', count: 2 },
          { id: 'clips', label: 'Clips', count: 14 },
          { id: 'presets', label: 'Presets' },
          { id: 'polish', label: 'Polish' },
        ]}
        defaultValue="clips"
      />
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
            Open Resolve Studio 21.1 or later, or keep going headless.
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
            <SettingRow num="1" label="Rules" hint="Silence, loudness and layout rules" control={<Badge>Always on</Badge>} />
            <SettingRow num="2" label="Apple on-device model" hint="Available on this Mac" control={<Toggle defaultChecked />} />
            <SettingRow num="3" label="Qwen3.5 2B (local)" hint="Not downloaded · 2.4 GB" control={<Button size="sm" icon="download">Download</Button>} />
          </SettingsSection>
        </Section>

        <Section title="Editing">
          <div className="ca-row">
            <Chip kind="zoom" meta="1.25×">
              Zoom
            </Chip>
            <Chip kind="caption" selected onClick={() => undefined}>
              Captions
            </Chip>
            <Chip kind="sfx" locked>
              Whoosh
            </Chip>
            <Timecode>01:00:42:12</Timecode>
          </div>
          <RangeTimeline
            start={0}
            end={30}
            range={[8, 20]}
            playhead={12}
            selectedIds={['z1']}
            lanes={[
              { name: 'V1', items: [{ id: 'c1', start: 0, end: 14, label: 'clip_0001' }, { id: 'c2', start: 14, end: 30, label: 'clip_0002' }] },
              { name: 'Zoom', items: [{ id: 'z1', start: 9, end: 13, label: 'zoom 1.2×' }, { id: 'z2', start: 22, end: 26, label: 'zoom 1.2×' }] },
              { name: 'Captions', items: [{ id: 'k1', start: 2, end: 6, label: 'no way' }, { id: 'k2', start: 10, end: 15, label: 'he did that' }] },
            ]}
          />
        </Section>

        <Section title="Cards">
          <JobRow
            title="Index · RANKING STREAMERS"
            meta="2 h 22 min · 60 fps"
            status="running"
            stages={[
              { name: 'Proxy', status: 'done' },
              { name: 'Transcript', status: 'done' },
              { name: 'Vision', status: 'active' },
              { name: 'Layout', status: 'pending' },
            ]}
            progress={64}
            stage="Vision"
            eta="2 min left"
            actions={<Button size="sm" variant="ghost" icon="pause">Pause</Button>}
          />
          <JobRow title="Render · c02 shorts 9:16" meta="26.7 s" status="failed" progress={30} stage="Render" eta="Stopped" />
          <ClipCard
            title="Sketch is funny, he's there I think"
            type="Funny"
            preset="Shorts 9:16"
            score="0.91"
            start="1:52:53"
            end="1:53:20"
            duration="0:27"
            signals={[
              { icon: 'laugh', label: 'Laughter' },
              { icon: 'messages', label: 'Chat spike' },
            ]}
            status="approved"
            selected
          />
          <ClipCard title="Timmy's street clip" type="Funny" start="1:46:14" end="1:46:54" duration="0:40" status="rejected" />
          <PresetCard name="Shorts 9:16" aspect="9:16" refs={3} learned="learned today" score={92} selected />
          <PresetCard name="Shorts 1:1" aspect="1:1" refs={1} />
        </Section>

        <Section title="Polish">
          <ChatMessage role="user">Make the captions bigger and yellow between the In and Out points.</ChatMessage>
          <ChatMessage role="editor" meta="on this Mac">
            Two changes, both inside the range. Nothing else in the short moves.
          </ChatMessage>
          <PlanPreview
            range="00:42–01:10"
            version="v4"
            ops={[
              { verb: 'Set', target: 'caption_0007.size', detail: '72 → 88 px' },
              { verb: 'Set', target: 'caption_0007.fill', detail: 'white → yellow' },
            ]}
          />
          <PlanPreview range="00:42–01:10" version="v3" status="applied" ops={[{ verb: 'Remove', target: 'zoom_0003' }]} />
          <VersionList
            versions={[
              { id: 'v3', note: 'Removed the second zoom', time: '2 min ago', current: true },
              { id: 'v2', note: 'Bigger captions', time: '10 min ago' },
              { id: 'v1', note: 'First build', time: '1 h ago' },
            ]}
          />
          <Composer context={<Chip kind="range">00:42–01:10</Chip>} />
        </Section>

        <Section title="Quality">
          <StyleScore score={92} />
          <MetricRow label="Cuts per minute" value={14} min={10} max={18} />
          <MetricRow label="Zooms per minute" value={7} min={1} max={4} />
        </Section>

        <Section title="Empty">
          <EmptyState title="No clips yet" icon="search" action={<Button variant="primary">Detect clips</Button>}>
            Set In and Out points on the VOD timeline, then run Detect clips.
          </EmptyState>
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
