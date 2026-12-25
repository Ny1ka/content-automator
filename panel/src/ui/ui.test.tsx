import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import * as UI from '.';
import {
  Disclosure,
  Badge,
  Banner,
  Button,
  ChatMessage,
  Chip,
  ClipCard,
  Composer,
  EmptyState,
  Field,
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
  Slider,
  StatusBadge,
  StyleScore,
  Tabs,
  TextField,
  Timecode,
  Toggle,
  VersionList,
} from '.';

describe('parity with the design-system bundle', () => {
  it('exports every component the reference bundle puts on window.CA', () => {
    const bundle = readFileSync(resolve(__dirname, '../../../design/system/components/bundle.js'), 'utf8');
    const m = bundle.match(/Object\.assign\(CA, \{([\s\S]*?)\}\);/);
    const names = (m?.[1] ?? '').split(',').map((s) => s.split(':')[0]!.trim()).filter(Boolean);
    expect(names.length).toBeGreaterThan(25);
    for (const n of names) expect(UI).toHaveProperty(n);
  });
});

describe('Icon', () => {
  it('is decorative by default and an img with a label', () => {
    const { container, rerender } = render(<Icon name="check" />);
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    rerender(<Icon name="lock" label="Locked" />);
    expect(screen.getByRole('img', { name: 'Locked' })).toHaveClass('ca-icon');
  });
});

describe('Button', () => {
  it('uses variant/size classes and becomes busy while loading', () => {
    const onClick = vi.fn();
    const { rerender } = render(<Button variant="primary" size="lg" onClick={onClick}>Build 2</Button>);
    const b = screen.getByRole('button', { name: 'Build 2' });
    expect(b).toHaveClass('ca-btn', 'ca-btn--primary', 'ca-btn--lg');
    fireEvent.click(b);
    expect(onClick).toHaveBeenCalledOnce();
    rerender(<Button loading>Rendering</Button>);
    const busy = screen.getByRole('button', { name: 'Rendering' });
    expect(busy).toBeDisabled();
    expect(busy).toHaveAttribute('aria-busy', 'true');
    expect(busy.querySelector('.ca-spinner')).not.toBeNull();
  });

  it('IconButton is labelled and reports pressed state only when given', () => {
    const { rerender } = render(<IconButton icon="check" label="Approve clip" />);
    expect(screen.getByRole('button', { name: 'Approve clip' })).not.toHaveAttribute('aria-pressed');
    rerender(<IconButton icon="check" label="Approve clip" active />);
    expect(screen.getByRole('button', { name: 'Approve clip' })).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('status', () => {
  it('StatusBadge always shows a word', () => {
    render(<StatusBadge status="failed" />);
    expect(screen.getByText('Failed').closest('.ca-badge')).toHaveClass('ca-badge--danger');
  });

  it('Badge shows a dot unless an icon or dot=false', () => {
    const { container, rerender } = render(<Badge>Queued</Badge>);
    expect(container.querySelector('.ca-badge__dot')).not.toBeNull();
    rerender(<Badge dot={false}>Funny</Badge>);
    expect(container.querySelector('.ca-badge__dot')).toBeNull();
  });

  it('PanelHeader names the connection state in words', () => {
    render(<PanelHeader connection="offline" />);
    expect(screen.getByText('Resolve not found')).toBeInTheDocument();
  });

  it('Progress is determinate with a value and indeterminate without', () => {
    const { rerender } = render(<Progress value={140} label="Indexing" />);
    expect(screen.getByRole('progressbar', { name: 'Indexing' })).toHaveAttribute('aria-valuenow', '100');
    expect(screen.getByText('100%')).toBeInTheDocument();
    rerender(<Progress label="Preparing" />);
    const bar = screen.getByRole('progressbar', { name: 'Preparing' });
    expect(bar).not.toHaveAttribute('aria-valuenow');
    expect(bar).toHaveClass('is-indeterminate');
  });

  it('Banner danger is an alert, others are status', () => {
    const { rerender } = render(<Banner tone="danger" title="Can't reach DaVinci Resolve." />);
    expect(screen.getByRole('alert')).toHaveTextContent("Can't reach DaVinci Resolve.");
    rerender(<Banner tone="signal" title="Built" />);
    expect(screen.getByRole('status')).toHaveTextContent('Built');
  });

  it('EmptyState renders title, body and action', () => {
    render(<EmptyState title="No clips yet" action={<Button>Detect clips</Button>}>Set In and Out points.</EmptyState>);
    expect(screen.getByText('No clips yet')).toHaveClass('title');
    expect(screen.getByRole('button', { name: 'Detect clips' })).toBeInTheDocument();
  });
});

describe('navigation', () => {
  const items = [
    { id: 'jobs', label: 'Jobs' },
    { id: 'clips', label: 'Clips', count: 3 },
    { id: 'presets', label: 'Presets' },
  ];

  it('Tabs select on click and keep one tab stop', () => {
    const onChange = vi.fn();
    render(<Tabs items={items} onChange={onChange} />);
    const tabs = screen.getAllByRole('tab');
    expect(tabs.map((t) => t.tabIndex)).toEqual([0, -1, -1]);
    fireEvent.click(tabs[1]!);
    expect(onChange).toHaveBeenCalledWith('clips');
    expect(tabs[1]).toHaveAttribute('aria-selected', 'true');
  });

  it('Tabs move with arrow keys, Home and End (keyboard-only use)', () => {
    render(<Tabs items={items} />);
    const list = screen.getByRole('tablist');
    fireEvent.keyDown(list, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: /Clips/ })).toHaveAttribute('aria-selected', 'true');
    expect(document.activeElement).toBe(screen.getByRole('tab', { name: /Clips/ }));
    fireEvent.keyDown(list, { key: 'End' });
    expect(screen.getByRole('tab', { name: 'Presets' })).toHaveAttribute('aria-selected', 'true');
    fireEvent.keyDown(list, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: 'Jobs' })).toHaveAttribute('aria-selected', 'true');
    fireEvent.keyDown(list, { key: 'ArrowLeft' });
    expect(screen.getByRole('tab', { name: 'Presets' })).toHaveAttribute('aria-selected', 'true');
  });

  it('Tabs respect a controlled value', () => {
    render(<Tabs items={items} value="presets" />);
    fireEvent.click(screen.getByRole('tab', { name: 'Jobs' }));
    expect(screen.getByRole('tab', { name: 'Presets' })).toHaveAttribute('aria-selected', 'true');
  });

  it('SegmentedControl is a radiogroup', () => {
    const onChange = vi.fn();
    render(
      <SegmentedControl
        label="Resource mode"
        options={[
          { value: 'bg', label: 'Background' },
          { value: 'fast', label: 'Fast' },
        ]}
        onChange={onChange}
      />,
    );
    const group = screen.getByRole('radiogroup', { name: 'Resource mode' });
    fireEvent.click(within(group).getByRole('radio', { name: 'Fast' }));
    expect(onChange).toHaveBeenCalledWith('fast');
    expect(within(group).getByRole('radio', { name: 'Fast' })).toHaveAttribute('aria-checked', 'true');
  });
});

describe('forms', () => {
  it('Field labels its control and shows an error as an alert', () => {
    render(
      <Field id="f1" label="Clip title" error="Too long.">
        <TextField id="f1" invalid />
      </Field>,
    );
    expect(screen.getByLabelText('Clip title')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('alert')).toHaveTextContent('Too long.');
  });

  it('Toggle is a switch', () => {
    const onChange = vi.fn();
    render(<Toggle label="Pause while I'm live" onChange={onChange} />);
    const sw = screen.getByRole('switch');
    fireEvent.click(sw);
    expect(sw).toHaveAttribute('aria-checked', 'true');
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it('Slider formats its value', () => {
    render(<Slider label="Zoom" min={1} max={2} step={0.05} defaultValue={1.25} format={(v) => `${v.toFixed(2)}×`} />);
    fireEvent.change(screen.getByRole('slider', { name: 'Zoom' }), { target: { value: '1.5' } });
    expect(screen.getByText('1.50×')).toBeInTheDocument();
  });
});

describe('editing', () => {
  it('Chip is a toggle button only when clickable, and names a lock', () => {
    const { rerender } = render(<Chip kind="zoom">Zoom</Chip>);
    expect(screen.queryByRole('button')).toBeNull();
    rerender(<Chip kind="zoom" selected onClick={() => undefined}>Zoom</Chip>);
    expect(screen.getByRole('button', { name: 'Zoom' })).toHaveAttribute('aria-pressed', 'true');
    rerender(<Chip kind="sfx" locked>Whoosh</Chip>);
    expect(screen.getByRole('img', { name: 'Locked, outside range' })).toBeInTheDocument();
  });

  it('Timecode uses the mono style', () => {
    render(<Timecode>01:00:42:12</Timecode>);
    expect(screen.getByText('01:00:42:12')).toHaveClass('ca-tc', 'timecode');
  });

  it('RangeTimeline locks items outside the range', () => {
    const onItemClick = vi.fn();
    render(
      <RangeTimeline
        start={0}
        end={30}
        range={[8, 20]}
        onItemClick={onItemClick}
        lanes={[{ name: 'Zoom', items: [{ id: 'in', start: 9, end: 13, label: 'zoom in' }, { id: 'out', start: 22, end: 26, label: 'zoom out' }] }]}
      />,
    );
    expect(screen.getByRole('group', { name: 'Timeline, selected range 00:08 to 00:20' })).toBeInTheDocument();
    const inside = screen.getByRole('button', { name: 'zoom in' });
    const outside = screen.getByRole('button', { name: 'zoom out' });
    expect(outside).toBeDisabled();
    expect(outside).toHaveClass('is-locked');
    fireEvent.click(inside);
    expect(onItemClick).toHaveBeenCalledWith('in');
    expect(inside.style.left).toBe('30%');
  });
});

describe('cards', () => {
  it('JobRow shows status, stages with their state for screen readers, and progress', () => {
    render(
      <JobRow title="Index" status="running" progress={50} stage="Vision" stages={[{ name: 'Proxy', status: 'done' }, { name: 'Vision', status: 'active' }]} />,
    );
    expect(screen.getByText('Running')).toBeInTheDocument();
    expect(screen.getByText(', done')).toHaveClass('ca-visually-hidden');
    expect(screen.getByRole('progressbar', { name: 'Vision' })).toHaveAttribute('aria-valuenow', '50');
  });

  it('ClipCard explains the pick and exposes approve/reject', () => {
    const onApprove = vi.fn();
    render(
      <ClipCard
        title="Guesses Peru from one bollard"
        type="Funny"
        start="1:52:53"
        end="1:53:20"
        signals={[{ icon: 'laugh', label: 'Laughter' }]}
        status="approved"
        onApprove={onApprove}
      />,
    );
    expect(screen.getByRole('list', { name: 'Why it was picked' })).toHaveTextContent('Laughter');
    const approve = screen.getByRole('button', { name: 'Approve clip' });
    expect(approve).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(approve);
    expect(onApprove).toHaveBeenCalledOnce();
    expect(screen.getByText('1:52:53 → 1:53:20')).toBeInTheDocument();
  });

  it('PresetCard pluralizes references', () => {
    const { rerender } = render(<PresetCard name="Shorts" aspect="9:16" refs={1} />);
    expect(screen.getByText('9:16 · 1 reference')).toBeInTheDocument();
    rerender(<PresetCard name="Shorts" aspect="9:16" refs={3} learned="learned today" selected />);
    expect(screen.getByText('9:16 · 3 references · learned today')).toBeInTheDocument();
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('polish', () => {
  it('ChatMessage labels the editor', () => {
    render(<ChatMessage role="editor" meta="on this Mac">Two changes.</ChatMessage>);
    expect(screen.getByText('Editor · on this Mac')).toBeInTheDocument();
  });

  it('Composer sends on Enter, keeps Shift+Enter, never sends blank text', () => {
    const onSend = vi.fn();
    render(<Composer onSend={onSend} />);
    const box = screen.getByRole('textbox', { name: 'Polish request' });
    fireEvent.change(box, { target: { value: '   ' } });
    fireEvent.keyDown(box, { key: 'Enter' });
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: 'bigger captions' } });
    fireEvent.keyDown(box, { key: 'Enter', shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.keyDown(box, { key: 'Enter' });
    expect(onSend).toHaveBeenCalledWith('bigger captions');
    expect(box).toHaveValue('');
  });

  it('PlanPreview counts changes and switches to an applied badge', () => {
    const onApply = vi.fn();
    const ops = [{ verb: 'Set', target: 'caption_0007.size' }];
    const { rerender } = render(<PlanPreview ops={ops} version="v4" onApply={onApply} />);
    expect(screen.getByText('Plan · 1 change')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Apply as v4' }));
    expect(onApply).toHaveBeenCalledOnce();
    rerender(<PlanPreview ops={[...ops, ...ops]} version="v4" status="applied" />);
    expect(screen.getByText('Plan · 2 changes')).toBeInTheDocument();
    expect(screen.getByText('Applied as v4')).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('VersionList reverts non-current versions', () => {
    const onRevert = vi.fn();
    render(
      <VersionList
        onRevert={onRevert}
        versions={[
          { id: 'v2', note: 'Bigger captions', time: 'now', current: true },
          { id: 'v1', note: 'First build', time: '1 h ago' },
        ]}
      />,
    );
    expect(screen.getAllByRole('button')).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: 'Revert' }));
    expect(onRevert).toHaveBeenCalledWith('v1');
  });
});

describe('quality', () => {
  it('MetricRow says in range / high / low in words', () => {
    const { rerender } = render(<MetricRow label="Cuts per minute" value={14} min={10} max={18} />);
    expect(screen.getByText('In range')).toBeInTheDocument();
    rerender(<MetricRow label="Zooms" value={7} min={1} max={4} />);
    expect(screen.getByText('High')).toBeInTheDocument();
    rerender(<MetricRow label="Zooms" value={0} min={1} max={4} unit="/min" />);
    expect(screen.getByText('Low')).toBeInTheDocument();
    expect(screen.getByText('References 1–4/min')).toBeInTheDocument();
  });

  it('StyleScore shows the number in display type', () => {
    render(<StyleScore score={92} />);
    expect(screen.getByText('92')).toHaveClass('display');
  });
});

describe('Disclosure', () => {
  it('starts closed, names itself, and opens', async () => {
    render(
      <Disclosure title="Fine-tune" hint="Zoom size, caption size">
        <p>inside</p>
      </Disclosure>,
    );
    const summary = screen.getByText('Fine-tune').closest('summary')!;
    const details = summary.parentElement as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(screen.getByText('Zoom size, caption size')).toBeInTheDocument();
    await userEvent.click(summary); // keyboard opening is native <details>, checked in the e2e run
    expect(details.open).toBe(true);
  });
});
