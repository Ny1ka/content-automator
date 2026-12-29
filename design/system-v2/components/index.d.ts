import type * as React from 'react';

export type IconName = 'check' | 'x' | 'plus' | 'play' | 'pause' | 'send' | 'undo' | 'clock' | 'alert' | 'info' | 'chevron-right' | 'chevron-down' | 'sliders' | 'film' | 'search' | 'zoom' | 'type' | 'sfx' | 'image' | 'music' | 'scissors' | 'lock' | 'layers' | 'chat' | 'refresh' | 'trash' | 'contrast' | 'list' | 'download' | 'messages' | 'laugh' | 'flag' | 'stop' | 'menu' | 'back' | 'wand' | 'edit' | 'gear' | 'folder' | 'minimize';
export type Tone = 'neutral' | 'signal' | 'range' | 'danger' | 'warn';
export type JobStatus = 'queued' | 'running' | 'done' | 'review' | 'failed' | 'paused';
export type ItemKind = 'zoom' | 'caption' | 'media' | 'sfx' | 'music' | 'cut' | 'effect' | 'clip' | 'range';

export interface IconProps { name: IconName; size?: number; label?: string; className?: string }
export declare function Icon(props: IconProps): React.ReactElement;

export interface ButtonProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, 'children'> { variant?: 'primary' | 'secondary' | 'ghost' | 'danger'; size?: 'sm' | 'md' | 'lg'; icon?: IconName; iconRight?: IconName; loading?: boolean; children?: React.ReactNode }
export declare function Button(props: ButtonProps): React.ReactElement;

export interface IconButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> { icon: IconName; label: string; size?: 'sm' | 'md'; variant?: 'secondary' | 'primary'; active?: boolean }
export declare function IconButton(props: IconButtonProps): React.ReactElement;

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

export interface ChipProps { label: string; kind?: ItemKind; icon?: IconName; onRemove?: () => void; onClick?: () => void }
export declare function Chip(props: ChipProps): React.ReactElement;

export interface TimecodeProps { className?: string; children: React.ReactNode }
export declare function Timecode(props: TimecodeProps): React.ReactElement;

export type SceneName = 'road' | 'map' | 'chat' | 'short';
export interface SceneProps { name: SceneName }
export declare function Scene(props: SceneProps): React.ReactElement;
export interface ThumbProps { src?: string; alt?: string; duration?: string; aspect?: string; scene?: SceneName; play?: boolean; onPlay?: () => void }
export declare function Thumb(props: ThumbProps): React.ReactElement;

export interface ClipCardProps { title: string; why: string; duration?: string; thumbnail?: string; scene?: SceneName; status?: 'approved' | 'none'; enter?: boolean; onToggle?: () => void }
export declare function ClipCard(props: ClipCardProps): React.ReactElement;

export interface EditResultProps { title: string; range: string; duration?: string; aspect?: string; thumbnail?: string; scene?: SceneName; match?: string; openLabel?: string; quiet?: boolean; enter?: boolean; onPlay?: () => void; onOpen?: () => void; onReveal?: () => void }
export declare function EditResult(props: EditResultProps): React.ReactElement;

export interface ChatMessageProps { role: 'user' | 'editor'; text?: string; children?: React.ReactNode; enter?: boolean; stream?: boolean }
export declare function ChatMessage(props: ChatMessageProps): React.ReactElement;

export interface ThinkingProps { text: string }
export declare function Thinking(props: ThinkingProps): React.ReactElement;

export interface WorkStep { label: string; status: 'pending' | 'active' | 'done' | 'failed' }
export interface WorkStepsProps { steps: WorkStep[]; eta?: string; paused?: boolean; summary?: string; defaultOpen?: boolean }
export declare function WorkSteps(props: WorkStepsProps): React.ReactElement;

export interface AttachmentProps { name: string; meta?: string; icon?: IconName; scene?: SceneName; onRemove?: () => void }
export declare function Attachment(props: AttachmentProps): React.ReactElement;

export interface PlusMenuItem { id: string; label: string; icon?: IconName; aspect?: string; value?: string; checked?: boolean; items?: PlusMenuItem[] }
export interface PlusMenuProps { items: PlusMenuItem[]; onPick?: (id: string) => void; defaultOpen?: boolean }
export declare function PlusMenu(props: PlusMenuProps): React.ReactElement;

export interface ComposerProps { placeholder?: string; value?: string; defaultValue?: string; onChange?: (text: string) => void; onSend?: (text: string) => void; menu?: PlusMenuItem[]; onMenu?: (id: string) => void; menuOpen?: boolean; attachments?: AttachmentProps[]; onRemoveAttachment?: (index: number) => void; working?: boolean; onStop?: () => void; maxHeight?: number; label?: string }
export declare function Composer(props: ComposerProps): React.ReactElement;

export interface EditItem { id: string; label: string; when?: string; working?: boolean }
export interface EditListProps { items: EditItem[]; limit?: number; onPick?: (id: string) => void; onAll?: () => void }
export declare function EditList(props: EditListProps): React.ReactElement;

export interface PanelBarProps { title: string; onBack?: () => void; onSettings?: () => void; onNew?: () => void; onMinimize?: () => void; windowed?: boolean }
export declare function PanelBar(props: PanelBarProps): React.ReactElement;

export interface EdgeTabProps { open: boolean; state?: 'idle' | 'working' | 'done'; onClick?: () => void }
export declare function EdgeTab(props: EdgeTabProps): React.ReactElement;

export interface ContextStripProps { source: string; icon?: IconName; range?: string; onClearRange?: () => void; styles?: { id: string; label: string; aspect: string; checked?: boolean }[]; onStyle?: (id: string) => void }
export declare function ContextStrip(props: ContextStripProps): React.ReactElement;

export interface BackdropProps { name: 'editor' | 'desktop' }
export declare function Backdrop(props: BackdropProps): React.ReactElement;

export interface SettingRowProps { kind?: 'link' | 'toggle' | 'pick' | 'button' | 'text'; label: string; hint?: string; value?: string; icon?: IconName; aspect?: string; action?: string; checked?: boolean; on?: boolean; onClick?: () => void; onChange?: (checked: boolean) => void }
export declare function SettingRow(props: SettingRowProps): React.ReactElement;

export interface PlanOp { kind: ItemKind; label: string; detail?: string }
export interface PlanPreviewProps { ops: PlanOp[]; version: string; warning?: string; status?: 'open' | 'applied'; enter?: boolean; onApply?: () => void; onDiscard?: () => void; onUndo?: () => void }
export declare function PlanPreview(props: PlanPreviewProps): React.ReactElement;

export interface Version { id: string; note: string; time: string; current?: boolean }
export interface VersionListProps { versions: Version[]; onRevert?: (id: string) => void }
export declare function VersionList(props: VersionListProps): React.ReactElement;

export interface MetricRowProps { label: string; value: number; min: number; max: number; unit?: string; scaleMin?: number; scaleMax?: number }
export declare function MetricRow(props: MetricRowProps): React.ReactElement;

declare global {
  interface Window {
    CA: {
      Attachment: typeof Attachment; Backdrop: typeof Backdrop; Badge: typeof Badge; Banner: typeof Banner; Button: typeof Button; ChatMessage: typeof ChatMessage; Chip: typeof Chip; ClipCard: typeof ClipCard; Composer: typeof Composer; ContextStrip: typeof ContextStrip; EdgeTab: typeof EdgeTab; EditList: typeof EditList; EditResult: typeof EditResult; Field: typeof Field; Icon: typeof Icon; IconButton: typeof IconButton; MetricRow: typeof MetricRow; PanelBar: typeof PanelBar; PlanPreview: typeof PlanPreview; PlusMenu: typeof PlusMenu; Progress: typeof Progress; Scene: typeof Scene; SegmentedControl: typeof SegmentedControl; SettingRow: typeof SettingRow; Slider: typeof Slider; StatusBadge: typeof StatusBadge; TextArea: typeof TextArea; TextField: typeof TextField; Thinking: typeof Thinking; Thumb: typeof Thumb; Timecode: typeof Timecode; Toggle: typeof Toggle; VersionList: typeof VersionList; WorkSteps: typeof WorkSteps; ICON_NAMES: IconName[];
    };
  }
}
