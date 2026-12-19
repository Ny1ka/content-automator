import type * as React from 'react';

export type IconName = 'check' | 'x' | 'plus' | 'play' | 'pause' | 'send' | 'undo' | 'clock' | 'alert' | 'info' | 'chevron-right' | 'chevron-down' | 'sliders' | 'film' | 'search' | 'zoom' | 'type' | 'sfx' | 'image' | 'music' | 'scissors' | 'lock' | 'layers' | 'chat' | 'refresh' | 'trash' | 'contrast' | 'list' | 'download' | 'messages' | 'laugh' | 'flag';
export type Tone = 'neutral' | 'signal' | 'range' | 'danger' | 'warn';
export type JobStatus = 'queued' | 'running' | 'done' | 'review' | 'failed' | 'paused';
export type ItemKind = 'zoom' | 'caption' | 'media' | 'sfx' | 'music' | 'cut' | 'effect' | 'clip' | 'range';

export interface IconProps { name: IconName; size?: number; label?: string; className?: string }
export declare function Icon(props: IconProps): React.ReactElement;

export interface ButtonProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, 'children'> { variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; size?: 'sm' | 'md' | 'lg'; icon?: IconName; iconRight?: IconName; loading?: boolean; children?: React.ReactNode }
export declare function Button(props: ButtonProps): React.ReactElement;

export interface IconButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> { icon: IconName; label: string; size?: 'sm' | 'md'; variant?: 'secondary' | 'primary'; active?: boolean }
export declare function IconButton(props: IconButtonProps): React.ReactElement;

export interface PanelHeaderProps { title?: string; connection?: 'connected' | 'offline' | 'headless'; actions?: React.ReactNode }
export declare function PanelHeader(props: PanelHeaderProps): React.ReactElement;

export interface TabItem { id: string; label: string; count?: number; icon?: IconName }
export interface TabsProps { items: TabItem[]; value?: string; defaultValue?: string; onChange?: (id: string) => void; label?: string }
export declare function Tabs(props: TabsProps): React.ReactElement;

export interface SegmentedControlProps { options: { value: string; label: string }[]; value?: string; defaultValue?: string; onChange?: (value: string) => void; label: string }
export declare function SegmentedControl(props: SegmentedControlProps): React.ReactElement;

export interface FieldProps { id: string; label: string; hint?: string; error?: string; children: React.ReactNode }
export declare function Field(props: FieldProps): React.ReactElement;
export interface TextFieldProps extends React.InputHTMLAttributes<HTMLInputElement> { mono?: boolean; invalid?: boolean }
export declare function TextField(props: TextFieldProps): React.ReactElement;
export interface TextAreaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> { invalid?: boolean }
export declare function TextArea(props: TextAreaProps): React.ReactElement;

export interface ToggleProps { label?: string; checked?: boolean; defaultChecked?: boolean; onChange?: (checked: boolean) => void; disabled?: boolean }
export declare function Toggle(props: ToggleProps): React.ReactElement;

export interface SliderProps { id?: string; label?: string; min: number; max: number; step?: number; value?: number; defaultValue?: number; onChange?: (value: number) => void; format?: (value: number) => string }
export declare function Slider(props: SliderProps): React.ReactElement;

export interface BadgeProps { tone?: Tone; icon?: IconName; dot?: boolean; className?: string; children?: React.ReactNode }
export declare function Badge(props: BadgeProps): React.ReactElement;
export interface StatusBadgeProps { status: JobStatus; children?: React.ReactNode }
export declare function StatusBadge(props: StatusBadgeProps): React.ReactElement;

export interface ProgressProps { value?: number; label?: string; detail?: string; tone?: 'danger' }
export declare function Progress(props: ProgressProps): React.ReactElement;

export interface BannerProps { tone?: 'neutral' | 'signal' | 'warn' | 'danger'; title?: string; icon?: IconName; compact?: boolean; action?: React.ReactNode; children?: React.ReactNode }
export declare function Banner(props: BannerProps): React.ReactElement;

export interface EmptyStateProps { title: string; icon?: IconName; action?: React.ReactNode; children?: React.ReactNode }
export declare function EmptyState(props: EmptyStateProps): React.ReactElement;

export interface ChipProps { kind?: ItemKind; icon?: IconName; meta?: string; selected?: boolean; locked?: boolean; onClick?: () => void; className?: string; children: React.ReactNode }
export declare function Chip(props: ChipProps): React.ReactElement;

export interface TimecodeProps { className?: string; children: React.ReactNode }
export declare function Timecode(props: TimecodeProps): React.ReactElement;

export interface TimelineItem { id: string; start: number; end: number; label: string; kind?: ItemKind }
export interface TimelineLane { name: string; items: TimelineItem[] }
export interface RangeTimelineProps { start: number; end: number; range?: [number, number]; lanes: TimelineLane[]; playhead?: number; selectedIds?: string[]; onItemClick?: (id: string) => void; tickStep?: number; allowLocked?: boolean }
export declare function RangeTimeline(props: RangeTimelineProps): React.ReactElement;

export interface Stage { name: string; status: 'done' | 'active' | 'pending' | 'failed' }
export declare function Stages(props: { stages: Stage[] }): React.ReactElement;

export interface JobRowProps { title: string; meta?: string; status: JobStatus; stages?: Stage[]; progress?: number; stage?: string; eta?: string; actions?: React.ReactNode; children?: React.ReactNode }
export declare function JobRow(props: JobRowProps): React.ReactElement;

export interface ThumbProps { src?: string; alt?: string; duration?: string; aspect?: string }
export declare function Thumb(props: ThumbProps): React.ReactElement;

export interface ClipSignal { icon: IconName; label: string }
export interface ClipCardProps { title: string; type: string; preset?: string; score?: string; start: string; end: string; duration?: string; thumbnail?: string; signals?: ClipSignal[]; status?: 'approved' | 'rejected'; selected?: boolean; onApprove?: () => void; onReject?: () => void }
export declare function ClipCard(props: ClipCardProps): React.ReactElement;

export interface PresetCardProps { name: string; aspect: '16:9' | '9:16' | '1:1' | '4:5'; refs: number; learned?: string; score?: number; selected?: boolean; onClick?: () => void }
export declare function PresetCard(props: PresetCardProps): React.ReactElement;

export interface ChatMessageProps { role: 'user' | 'editor'; meta?: string; children: React.ReactNode }
export declare function ChatMessage(props: ChatMessageProps): React.ReactElement;

export interface ComposerProps { context?: React.ReactNode; onSend?: (text: string) => void; placeholder?: string; disabled?: boolean; defaultValue?: string }
export declare function Composer(props: ComposerProps): React.ReactElement;

export interface PlanOp { verb: 'Remove' | 'Set' | 'Add' | 'Swap' | 'Trim' | 'Extend' | 'Regenerate' | 'Mute' | string; target: string; detail?: string }
export interface PlanPreviewProps { ops: PlanOp[]; range?: string; version: string; warning?: string; status?: 'pending' | 'applied'; onApply?: () => void; onDiscard?: () => void }
export declare function PlanPreview(props: PlanPreviewProps): React.ReactElement;

export interface Version { id: string; note: string; time: string; current?: boolean }
export interface VersionListProps { versions: Version[]; onRevert?: (id: string) => void }
export declare function VersionList(props: VersionListProps): React.ReactElement;

export interface MetricRowProps { label: string; value: number; min: number; max: number; unit?: string; scaleMin?: number; scaleMax?: number }
export declare function MetricRow(props: MetricRowProps): React.ReactElement;

export interface StyleScoreProps { score: number; label?: string }
export declare function StyleScore(props: StyleScoreProps): React.ReactElement;

declare global {
  interface Window {
    CA: {
      Icon: typeof Icon; Button: typeof Button; IconButton: typeof IconButton; PanelHeader: typeof PanelHeader; Tabs: typeof Tabs; SegmentedControl: typeof SegmentedControl;
      Field: typeof Field; TextField: typeof TextField; TextArea: typeof TextArea; Toggle: typeof Toggle; Slider: typeof Slider;
      Badge: typeof Badge; StatusBadge: typeof StatusBadge; Progress: typeof Progress; Banner: typeof Banner; EmptyState: typeof EmptyState;
      Chip: typeof Chip; Timecode: typeof Timecode; RangeTimeline: typeof RangeTimeline; Stages: typeof Stages;
      JobRow: typeof JobRow; Thumb: typeof Thumb; ClipCard: typeof ClipCard; PresetCard: typeof PresetCard;
      ChatMessage: typeof ChatMessage; Composer: typeof Composer; PlanPreview: typeof PlanPreview; VersionList: typeof VersionList;
      MetricRow: typeof MetricRow; StyleScore: typeof StyleScore; ICON_NAMES: IconName[];
    };
  }
}
