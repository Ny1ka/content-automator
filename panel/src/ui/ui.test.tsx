import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import * as UI from '.';
import {
  AspectGlyph,
  Attachment,
  Badge,
  Banner,
  Button,
  ChatMessage,
  Chip,
  ClipCard,
  Composer,
  ContextStrip,
  Disclosure,
  EdgeTab,
  EditList,
  EditResult,
  Field,
  Icon,
  IconButton,
  MetricRow,
  PanelBar,
  PlanPreview,
  PlusMenu,
  Progress,
  SegmentedControl,
  SettingRow,
  Slider,
  StatusBadge,
  TextField,
  Thinking,
  Timecode,
  Toggle,
  VersionList,
  WorkSteps,
} from '.';

describe('parity with the design-system bundle', () => {
  it('exports every component the reference bundle puts on window.CA', () => {
    const bundle = readFileSync(resolve(__dirname, '../../../design/system-v2/components/bundle.js'), 'utf8');
    const m = bundle.match(/Object\.assign\(CA, \{([\s\S]*?)\}\);/);
    const names = (m?.[1] ?? '').split(',').map((s) => s.split(':')[0]!.trim()).filter(Boolean);
    expect(names.length).toBeGreaterThan(25);
    // Scene and Backdrop only dress the reference screenshots (a fake Resolve, a wallpaper).
    for (const n of names.filter((x) => x !== 'Scene' && x !== 'Backdrop')) expect(UI).toHaveProperty(n);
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
});

describe('navigation', () => {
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
  it('Timecode uses the mono style', () => {
    render(<Timecode>01:00:42:12</Timecode>);
    expect(screen.getByText('01:00:42:12')).toHaveClass('ca-tc', 'timecode');
  });
});

describe('polish', () => {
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

describe('the chat', () => {
  it('ChatMessage says who is talking, and only streams a reply that just arrived', () => {
    const { container, rerender } = render(<ChatMessage role="editor" text="Done in 2:41." />);
    expect(screen.getByText('Editor:')).toHaveClass('ca-visually-hidden');
    expect(container.querySelector('.ca-word')).toBeNull();
    rerender(<ChatMessage role="editor" text="Done in 2:41." stream />);
    expect(container.querySelectorAll('.ca-word')).toHaveLength(3);
    expect(container.querySelector('.ca-msg__body')).toHaveTextContent('Done in 2:41.');
  });

  it('Composer sends on Enter, keeps Shift+Enter, never sends blank text or a half-typed composition', () => {
    const onSend = vi.fn();
    render(<Composer onSend={onSend} />);
    const box = screen.getByRole('textbox', { name: 'Message the editor' });
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    fireEvent.change(box, { target: { value: '   ' } });
    fireEvent.keyDown(box, { key: 'Enter' });
    fireEvent.change(box, { target: { value: 'bigger captions' } });
    fireEvent.keyDown(box, { key: 'Enter', shiftKey: true });
    fireEvent.keyDown(box, { key: 'Enter', isComposing: true });
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.keyDown(box, { key: 'Enter' });
    expect(onSend).toHaveBeenCalledWith('bigger captions');
    expect(box).toHaveValue('');
  });

  it('Composer shows Stop while it works, and Send again once there is text', () => {
    const onStop = vi.fn();
    render(<Composer working onStop={onStop} />);
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(onStop).toHaveBeenCalledOnce();
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'the other game' } });
    expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled();
  });

  it('Composer sends attachments without text, and lets a pasted link become one', () => {
    const onSend = vi.fn();
    const onRemove = vi.fn();
    const onPaste = vi.fn(() => true);
    render(<Composer onSend={onSend} attachments={[{ name: 'a.mkv', meta: 'Footage' }]} onRemoveAttachment={onRemove} onPasteText={onPaste} />);
    fireEvent.paste(screen.getByRole('textbox'), { clipboardData: { getData: () => 'https://twitch.tv/videos/1' } });
    expect(onPaste).toHaveBeenCalledWith('https://twitch.tv/videos/1');
    fireEvent.click(screen.getByRole('button', { name: 'Remove a.mkv' }));
    expect(onRemove).toHaveBeenCalledWith(0);
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(onSend).toHaveBeenCalledWith('');
  });

  it('PlusMenu works from the keyboard: opens, goes into a list and back out, closes on Escape', async () => {
    const onPick = vi.fn();
    render(
      <PlusMenu
        onPick={onPick}
        items={[
          { id: 'video', label: 'Add video', icon: 'film' },
          { id: 'style', label: 'Style', icon: 'wand', items: [{ id: 'style:tt', label: 'TikTok', aspect: '9:16', checked: true }] },
        ]}
      />,
    );
    const add = screen.getByRole('button', { name: 'Add' });
    await userEvent.click(add);
    expect(screen.getByRole('menuitem', { name: 'Add video' })).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}{Enter}');
    expect(screen.getByRole('menuitemradio', { name: 'TikTok' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('menuitemradio', { name: 'TikTok' })).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}{Enter}');
    expect(screen.getByRole('menuitem', { name: 'Style' })).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).toBeNull();
    expect(add).toHaveFocus();
    await userEvent.click(add);
    await userEvent.click(screen.getByRole('menuitem', { name: 'Add video' }));
    expect(onPick).toHaveBeenCalledWith('video');
  });

  it('ContextStrip shows the footage, the style, and a range that can be cleared', async () => {
    const onClearRange = vi.fn();
    const onStyle = vi.fn();
    render(
      <ContextStrip
        source="Streams folder"
        range="0:00–0:03"
        onClearRange={onClearRange}
        onStyle={onStyle}
        styles={[{ id: 'none', label: 'As I describe it', aspect: '' }, { id: 'tt', label: 'TikTok', aspect: '9:16', checked: true }]}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Stop using the range' }));
    expect(onClearRange).toHaveBeenCalledOnce();
    await userEvent.click(screen.getByRole('button', { name: 'Style: TikTok' }));
    await userEvent.click(screen.getByRole('menuitemradio', { name: 'As I describe it' }));
    expect(onStyle).toHaveBeenCalledWith('none');
  });

  it('WorkSteps is one line that opens to every step', () => {
    render(<WorkSteps eta="About 3 min left" steps={[{ label: 'Found the moment', status: 'done' }, { label: 'Adding captions', status: 'active' }]} />);
    const line = screen.getByRole('button', { name: /Adding captions/ });
    expect(line).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(line);
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByText(', done')).toHaveClass('ca-visually-hidden');
  });

  it('WorkSteps says when it is paused, and sums up when it is done', () => {
    const { rerender } = render(<WorkSteps paused eta="About 3 min left" steps={[{ label: 'Adding captions', status: 'active' }]} />);
    expect(screen.getByText('Paused')).toBeInTheDocument();
    expect(screen.queryByText('About 3 min left')).toBeNull();
    rerender(<WorkSteps summary="Edited in 2:41" steps={[{ label: 'Adding captions', status: 'done' }]} />);
    expect(screen.getByRole('button', { name: 'Edited in 2:41' })).toBeInTheDocument();
  });

  it('EditResult opens, plays and reveals the edit; Open is quiet when a plan has the main button', () => {
    const onOpen = vi.fn();
    const onPlay = vi.fn();
    const props = { title: 'Bot battle', range: '1:12:04–1:13:01', match: 'Matches TikTok', onOpen, onPlay, onReveal: vi.fn() };
    const { rerender } = render(<EditResult {...props} />);
    const open = screen.getByRole('button', { name: 'Open in Resolve' });
    expect(open).toHaveClass('ca-btn--primary');
    fireEvent.click(open);
    fireEvent.click(screen.getByRole('button', { name: 'Play' }));
    expect(onOpen).toHaveBeenCalledOnce();
    expect(onPlay).toHaveBeenCalledOnce();
    rerender(<EditResult {...props} quiet openLabel="Open video" />);
    expect(screen.getByRole('button', { name: 'Open video' })).toHaveClass('ca-btn--secondary');
  });

  it('PlanPreview lists the changes, then says which version they became, with Undo', () => {
    const onApply = vi.fn();
    const onUndo = vi.fn();
    const ops = [{ kind: 'caption' as const, label: 'Bigger captions', detail: '64 to 84' }];
    const { rerender } = render(<PlanPreview ops={ops} version="v4" onApply={onApply} onDiscard={vi.fn()} />);
    expect(screen.getByRole('region', { name: 'Plan' })).toHaveTextContent('Bigger captions64 to 84');
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }));
    expect(onApply).toHaveBeenCalledOnce();
    rerender(<PlanPreview ops={ops} version="v4" status="applied" onUndo={onUndo} />);
    expect(screen.getByText('Applied as v4')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(onUndo).toHaveBeenCalledOnce();
  });

  it('ClipCard picks on the card and plays on the picture', () => {
    const onToggle = vi.fn();
    const onPlay = vi.fn();
    render(<ClipCard title="Guesses Peru" why="Big laugh" duration="0:27" status="approved" onToggle={onToggle} onPlay={onPlay} />);
    const pick = screen.getByRole('button', { name: /^Guesses Peru/ });
    expect(pick).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(pick);
    fireEvent.click(screen.getByRole('button', { name: 'Play Guesses Peru, 0:27' }));
    expect(onToggle).toHaveBeenCalledOnce();
    expect(onPlay).toHaveBeenCalledOnce();
  });

  it('EditList shows the newest few and offers the rest', () => {
    const onAll = vi.fn();
    const items = [1, 2, 3, 4].map((n) => ({ id: `t${n}`, label: `Edit ${n}`, when: 'Now', working: n === 1 }));
    render(<EditList items={items} limit={3} total={12} onAll={onAll} />);
    expect(screen.getByRole('img', { name: 'Working' })).toBeInTheDocument();
    expect(screen.queryByText('Edit 4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'View all (12)' }));
    expect(onAll).toHaveBeenCalledOnce();
  });

  it('PanelBar names every button', () => {
    render(<PanelBar title="Bot battle" onBack={vi.fn()} onNew={vi.fn()} onSettings={vi.fn()} onMinimize={vi.fn()} />);
    for (const name of ['Back', 'New edit', 'Settings', 'Minimize to the edge']) expect(screen.getByRole('button', { name })).toBeInTheDocument();
  });

  it('EdgeTab says what is happening while the panel is away', () => {
    const { rerender } = render(<EdgeTab open state="working" />);
    expect(screen.getByRole('button', { name: 'Open Content Automator, working' })).toBeInTheDocument();
    rerender(<EdgeTab open state="done" />);
    expect(screen.getByRole('button', { name: 'Open Content Automator, edit ready' })).toBeInTheDocument();
  });

  it('Thinking is announced; Attachment and AspectGlyph render', () => {
    render(
      <>
        <Thinking text="Looking" />
        <Attachment name="vod.mkv" meta="Footage" />
        <AspectGlyph aspect="9:16" />
        <Chip label="0:00-0:03" kind="range" />
      </>,
    );
    expect(screen.getByRole('status')).toHaveTextContent('Looking');
    expect(screen.getByText('vod.mkv')).toBeInTheDocument();
    expect(screen.getByText('0:00-0:03')).toBeInTheDocument();
  });

  it('SettingRow is a page link, a pick, a switch or a button', () => {
    const go = vi.fn();
    const flip = vi.fn();
    render(
      <>
        <SettingRow kind="link" label="Folders" value="2" onClick={go} />
        <SettingRow kind="pick" label="TikTok" checked onClick={go} />
        <SettingRow kind="toggle" label="Sounds" checked onChange={flip} />
        <SettingRow kind="button" label="Storage" action="Free up space" onClick={go} />
      </>,
    );
    fireEvent.click(screen.getByRole('button', { name: /Folders/ }));
    fireEvent.click(screen.getByRole('button', { name: 'TikTok' }));
    fireEvent.click(screen.getByRole('button', { name: 'Free up space' }));
    expect(go).toHaveBeenCalledTimes(3);
    fireEvent.click(screen.getByRole('switch', { name: 'Sounds' }));
    expect(flip).toHaveBeenCalledWith(false);
  });
});
