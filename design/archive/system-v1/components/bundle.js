/* @ds-bundle: {"format":4,"namespace":"CA","components":[{"name":"Icon"},{"name":"Button"},{"name":"IconButton"},{"name":"PanelHeader"},{"name":"Tabs"},{"name":"SegmentedControl"},{"name":"Field"},{"name":"Toggle"},{"name":"Slider"},{"name":"Badge"},{"name":"Progress"},{"name":"Banner"},{"name":"EmptyState"},{"name":"Chip"},{"name":"Timecode"},{"name":"RangeTimeline"},{"name":"JobRow"},{"name":"ClipCard"},{"name":"PresetCard"},{"name":"ChatMessage"},{"name":"Composer"},{"name":"PlanPreview"},{"name":"VersionList"},{"name":"MetricRow"},{"name":"StyleScore"}]} */
(function () {
  var React = window.React;
  var h = React.createElement;
  var useState = React.useState;

  function cx() {
    var out = [];
    for (var i = 0; i < arguments.length; i++) { if (arguments[i]) out.push(arguments[i]); }
    return out.join(' ');
  }
  function omit(obj, keys) {
    var out = {};
    for (var k in obj) { if (Object.prototype.hasOwnProperty.call(obj, k) && keys.indexOf(k) < 0) out[k] = obj[k]; }
    return out;
  }

  var ICONS = {
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    play: '<path d="M8 5.5v13l10-6.5z"/>',
    pause: '<path d="M9 5v14M15 5v14"/>',
    send: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.01"/>',
    info: '<circle cx="12" cy="12" r="8"/><path d="M12 11v5M12 8v.01"/>',
    'chevron-right': '<path d="M9 6l6 6-6 6"/>',
    'chevron-down': '<path d="M6 9l6 6 6-6"/>',
    sliders: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9h4M3 15h4M17 9h4M17 15h4"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
    zoom: '<path d="M4 9V5h4M16 5h4v4M20 15v4h-4M8 19H4v-4"/><circle cx="12" cy="12" r="2.5"/>',
    type: '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
    sfx: '<path d="M4 10v4h3l5 4V6L7 10z"/><path d="M16 9.5a3.5 3.5 0 0 1 0 5M18.5 7a7 7 0 0 1 0 10"/>',
    image: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9.5" cy="10" r="1.5"/><path d="M20 16l-5-5-9 8"/>',
    music: '<path d="M9 17V6l10-2v11"/><circle cx="6.5" cy="17" r="2.5"/><circle cx="16.5" cy="15" r="2.5"/>',
    scissors: '<circle cx="6" cy="7" r="2.5"/><circle cx="6" cy="17" r="2.5"/><path d="M8 8.5L19 18M8 15.5L19 6"/>',
    lock: '<rect x="6" y="11" width="12" height="9" rx="2"/><path d="M9 11V8a3 3 0 0 1 6 0v3"/>',
    layers: '<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4"/>',
    chat: '<path d="M5 6h14v10h-9l-4 3v-3H5z"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.5M4 5v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5M20 19v-4h-4"/>',
    trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12"/>',
    contrast: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none"/>',
    list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
    download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    messages: '<path d="M4 5h12v8H8l-4 3z"/><path d="M16 9h4v8l-3-2h-6v-2"/>',
    laugh: '<circle cx="12" cy="12" r="8"/><path d="M8.5 13.5a4 4 0 0 0 7 0z"/><path d="M9 9.5v.01M15 9.5v.01"/>',
    flag: '<path d="M6 20V4h11l-2 4 2 4H6"/>'
  };

  function Icon(p) {
    var size = p.size || 16;
    return h('svg', {
      className: cx('ca-icon', p.className), width: size, height: size, viewBox: '0 0 24 24', fill: 'none',
      stroke: 'currentColor', strokeWidth: 1.75, strokeLinecap: 'round', strokeLinejoin: 'round',
      role: p.label ? 'img' : undefined, 'aria-label': p.label, 'aria-hidden': p.label ? undefined : true,
      focusable: 'false', dangerouslySetInnerHTML: { __html: ICONS[p.name] || '' }
    });
  }

  function Button(p) {
    var variant = p.variant || 'secondary';
    var size = p.size || 'md';
    var rest = omit(p, ['variant', 'size', 'icon', 'iconRight', 'loading', 'children', 'className', 'disabled']);
    return h('button', Object.assign({ type: 'button' }, rest, {
      className: cx('ca-btn', 'ca-btn--' + variant, 'ca-btn--' + size, p.loading && 'is-loading', p.className),
      disabled: p.disabled || p.loading, 'aria-busy': p.loading || undefined
    }),
      p.loading ? h('span', { className: 'ca-spinner', 'aria-hidden': true }) : (p.icon ? h(Icon, { name: p.icon, size: size === 'sm' ? 14 : 16 }) : null),
      p.children != null ? h('span', null, p.children) : null,
      p.iconRight ? h(Icon, { name: p.iconRight, size: 14 }) : null);
  }

  function IconButton(p) {
    var size = p.size || 'md';
    var rest = omit(p, ['icon', 'label', 'size', 'variant', 'className', 'active']);
    return h('button', Object.assign({ type: 'button' }, rest, {
      className: cx('ca-iconbtn', 'ca-iconbtn--' + size, p.variant && 'ca-iconbtn--' + p.variant, p.active && 'is-active', p.className),
      'aria-label': p.label, title: p.label, 'aria-pressed': p.active === undefined ? undefined : !!p.active
    }), h(Icon, { name: p.icon, size: size === 'sm' ? 14 : 16 }));
  }

  var STATUS = {
    queued: { tone: 'neutral', label: 'Queued' },
    running: { tone: 'signal', label: 'Running' },
    done: { tone: 'signal', label: 'Done', icon: 'check' },
    failed: { tone: 'danger', label: 'Failed', icon: 'alert' },
    review: { tone: 'warn', label: 'Needs review', icon: 'alert' },
    paused: { tone: 'neutral', label: 'Paused', icon: 'pause' }
  };

  function Badge(p) {
    var tone = p.tone || 'neutral';
    var mark = p.icon ? h(Icon, { name: p.icon, size: 12 }) : (p.dot === false ? null : h('span', { className: 'ca-badge__dot', 'aria-hidden': true }));
    return h('span', { className: cx('ca-badge', 'ca-badge--' + tone, p.className) }, mark, p.children);
  }

  function StatusBadge(p) {
    var s = STATUS[p.status] || STATUS.queued;
    return h(Badge, { tone: s.tone, icon: s.icon }, p.children || s.label);
  }

  function PanelHeader(p) {
    var states = { connected: ['signal', 'Resolve connected'], offline: ['danger', 'Resolve not found'], headless: ['neutral', 'Headless'] };
    var s = states[p.connection || 'connected'];
    return h('header', { className: 'ca-header' },
      h('span', { className: 'ca-header__name' }, p.title || 'Content Automator'),
      h('span', { className: 'ca-spacer' }),
      h(Badge, { tone: s[0], icon: s[0] === 'danger' ? 'alert' : undefined }, s[1]),
      p.actions || null);
  }

  function Tabs(p) {
    var internal = useState(p.defaultValue || (p.items[0] && p.items[0].id));
    var value = p.value !== undefined ? p.value : internal[0];
    function pick(id) { if (p.value === undefined) internal[1](id); if (p.onChange) p.onChange(id); }
    return h('div', { className: 'ca-tabs', role: 'tablist', 'aria-label': p.label || 'Sections' },
      p.items.map(function (it) {
        var selected = it.id === value;
        return h('button', { key: it.id, type: 'button', role: 'tab', 'aria-selected': selected, tabIndex: selected ? 0 : -1, className: 'ca-tab', onClick: function () { pick(it.id); } },
          it.icon ? h(Icon, { name: it.icon, size: 14 }) : null,
          h('span', null, it.label),
          it.count != null ? h('span', { className: 'ca-tab__count' }, it.count) : null);
      }));
  }

  function SegmentedControl(p) {
    var internal = useState(p.defaultValue || (p.options[0] && p.options[0].value));
    var value = p.value !== undefined ? p.value : internal[0];
    function pick(v) { if (p.value === undefined) internal[1](v); if (p.onChange) p.onChange(v); }
    return h('div', { className: 'ca-seg', role: 'radiogroup', 'aria-label': p.label },
      p.options.map(function (o) {
        return h('button', { key: o.value, type: 'button', role: 'radio', 'aria-checked': o.value === value, className: 'ca-seg__opt', onClick: function () { pick(o.value); } }, o.label);
      }));
  }

  function Field(p) {
    return h('div', { className: 'ca-field' },
      h('label', { className: 'ca-field__label', htmlFor: p.id }, p.label),
      p.children,
      p.error ? h('div', { className: 'ca-field__error', role: 'alert' }, h(Icon, { name: 'alert', size: 14 }), p.error)
        : (p.hint ? h('div', { className: 'ca-field__hint' }, p.hint) : null));
  }

  function TextField(p) {
    var rest = omit(p, ['mono', 'className', 'invalid']);
    return h('input', Object.assign({ type: 'text' }, rest, { className: cx('ca-input', p.mono && 'is-mono', p.className), 'aria-invalid': p.invalid || undefined }));
  }

  function TextArea(p) {
    var rest = omit(p, ['className', 'invalid']);
    return h('textarea', Object.assign({ rows: 3 }, rest, { className: cx('ca-input', 'ca-textarea', p.className), 'aria-invalid': p.invalid || undefined }));
  }

  function Toggle(p) {
    var internal = useState(!!p.defaultChecked);
    var on = p.checked !== undefined ? p.checked : internal[0];
    function flip() { if (p.checked === undefined) internal[1](!on); if (p.onChange) p.onChange(!on); }
    return h('label', { className: 'ca-toggle' },
      h('button', { type: 'button', role: 'switch', 'aria-checked': on, disabled: p.disabled, className: 'ca-toggle__track', onClick: flip },
        h('span', { className: 'ca-toggle__thumb' })),
      p.label ? h('span', null, p.label) : null);
  }

  function Slider(p) {
    var internal = useState(p.defaultValue != null ? p.defaultValue : (p.min || 0));
    var value = p.value !== undefined ? p.value : internal[0];
    var format = p.format || function (v) { return String(v); };
    return h('div', { className: 'ca-slider' },
      h('input', {
        type: 'range', min: p.min, max: p.max, step: p.step, value: value, 'aria-label': p.label, id: p.id,
        onChange: function (e) { var n = Number(e.target.value); if (p.value === undefined) internal[1](n); if (p.onChange) p.onChange(n); }
      }),
      h('output', { className: 'ca-slider__value ca-tc' }, format(value)));
  }

  function Progress(p) {
    var indeterminate = p.value == null;
    var pct = indeterminate ? null : Math.max(0, Math.min(100, p.value));
    return h('div', { className: 'ca-progress' },
      (p.label || p.detail) ? h('div', { className: 'ca-progress__row' },
        h('span', null, p.label),
        h('span', { className: 'ca-progress__detail' }, p.detail != null ? p.detail : (indeterminate ? '' : Math.round(pct) + '%'))) : null,
      h('div', {
        className: cx('ca-progress__track', indeterminate && 'is-indeterminate', p.tone === 'danger' && 'is-danger'),
        role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': indeterminate ? undefined : pct, 'aria-label': p.label || 'Progress'
      }, h('div', { className: 'ca-progress__fill', style: indeterminate ? undefined : { width: pct + '%' } })));
  }

  function Banner(p) {
    var tone = p.tone || 'neutral';
    var icon = p.icon || (tone === 'danger' || tone === 'warn' ? 'alert' : (tone === 'signal' ? 'check' : 'info'));
    return h('div', { className: cx('ca-banner', 'ca-banner--' + tone, p.compact && 'is-compact'), role: tone === 'danger' ? 'alert' : 'status' },
      h(Icon, { name: icon, size: p.compact ? 14 : 16, className: 'ca-banner__icon' }),
      h('div', { className: 'ca-banner__text' },
        p.title ? h('div', { className: 'ca-banner__title' }, p.title) : null,
        p.children ? h('div', { className: 'ca-banner__body' }, p.children) : null),
      p.action ? h('div', { className: 'ca-banner__action' }, p.action) : null);
  }

  function EmptyState(p) {
    return h('div', { className: 'ca-empty' },
      h('span', { className: 'ca-empty__icon', 'aria-hidden': true }, h(Icon, { name: p.icon || 'film', size: 20 })),
      h('div', { className: 'title' }, p.title),
      p.children ? h('p', { className: 'ca-empty__body' }, p.children) : null,
      p.action || null);
  }

  var KIND_ICON = { zoom: 'zoom', caption: 'type', sfx: 'sfx', media: 'image', music: 'music', cut: 'scissors', effect: 'contrast', clip: 'film', range: 'flag' };

  function Chip(p) {
    var icon = p.icon || KIND_ICON[p.kind];
    var interactive = !!p.onClick;
    return h(interactive ? 'button' : 'span', {
      type: interactive ? 'button' : undefined, onClick: p.onClick,
      className: cx('ca-chip', p.selected && 'is-selected', p.locked && 'is-locked', p.className),
      'aria-pressed': interactive ? !!p.selected : undefined
    },
      icon ? h(Icon, { name: icon, size: 14 }) : null,
      h('span', null, p.children),
      p.meta ? h('span', { className: 'ca-chip__meta' }, p.meta) : null,
      p.locked ? h(Icon, { name: 'lock', size: 12, label: 'Locked, outside range' }) : null);
  }

  function Timecode(p) {
    return h('span', { className: cx('ca-tc', 'timecode', p.className) }, p.children);
  }

  function fmt(seconds) {
    var m = Math.floor(seconds / 60), s = Math.floor(seconds % 60);
    return (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }

  function RangeTimeline(p) {
    var a = p.start, b = p.end, span = b - a;
    var range = p.range, selected = p.selectedIds || [], step = p.tickStep || 5;
    function at(t) { return ((t - a) / span * 100) + '%'; }
    function len(t0, t1) { return ((t1 - t0) / span * 100) + '%'; }
    function inRange(it) { return !range || (it.end > range[0] && it.start < range[1]); }
    var ticks = [];
    for (var t = Math.ceil(a / step) * step; t <= b; t += step) { if (t - a > span * 0.04 && b - t > span * 0.06) ticks.push(t); }
    return h('div', { className: 'ca-tl', role: 'group', 'aria-label': range ? 'Timeline, selected range ' + fmt(range[0]) + ' to ' + fmt(range[1]) : 'Timeline' },
      h('div', { className: 'ca-tl__ruler' },
        h('div', { className: 'ca-tl__gutter' }),
        h('div', { className: 'ca-tl__scale' }, ticks.map(function (tk) { return h('span', { key: tk, className: 'ca-tl__tick ca-tc', style: { left: at(tk) } }, fmt(tk)); }))),
      h('div', { className: 'ca-tl__body' },
        p.lanes.map(function (lane) {
          return h('div', { key: lane.name, className: 'ca-tl__lane' },
            h('div', { className: 'ca-tl__name label' }, lane.name),
            h('div', { className: 'ca-tl__track' }, lane.items.map(function (it) {
              var isSel = selected.indexOf(it.id) >= 0, locked = !inRange(it);
              return h('button', {
                key: it.id, type: 'button', disabled: locked && !p.allowLocked,
                className: cx('ca-tl__item', isSel && 'is-selected', locked && 'is-locked'),
                style: { left: at(it.start), width: len(it.start, it.end) },
                title: it.label + (locked ? ' (outside range, locked)' : ''), 'aria-pressed': isSel,
                onClick: p.onItemClick ? function () { p.onItemClick(it.id); } : undefined
              }, h('span', { className: 'ca-truncate' }, it.label));
            })));
        }),
        h('div', { className: 'ca-tl__overlay', 'aria-hidden': true },
          range ? h('div', { className: 'ca-tl__range', style: { left: at(range[0]), width: len(range[0], range[1]) } },
            h('span', { className: 'ca-tl__in' }), h('span', { className: 'ca-tl__out' })) : null,
          p.playhead != null ? h('div', { className: 'ca-tl__playhead', style: { left: at(p.playhead) } }) : null)));
  }

  function Stages(p) {
    return h('ol', { className: 'ca-stages' }, p.stages.map(function (s, i) {
      var mark = s.status === 'done' ? 'check' : (s.status === 'failed' ? 'x' : null);
      return h('li', { key: i, className: 'ca-stage is-' + s.status },
        h('span', { className: 'ca-stage__mark', 'aria-hidden': true }, mark ? h(Icon, { name: mark, size: 9 }) : null),
        h('span', null, s.name),
        h('span', { className: 'ca-visually-hidden' }, ', ' + s.status));
    }));
  }

  function JobRow(p) {
    return h('article', { className: 'ca-card ca-job' },
      h('header', { className: 'ca-job__head' },
        h('div', { className: 'ca-job__titles' },
          h('div', { className: 'heading ca-truncate' }, p.title),
          p.meta ? h('div', { className: 'caption ca-muted ca-truncate' }, p.meta) : null),
        h(StatusBadge, { status: p.status })),
      p.stages ? h(Stages, { stages: p.stages }) : null,
      p.progress !== undefined ? h(Progress, { value: p.progress, label: p.stage, detail: p.eta, tone: p.status === 'failed' ? 'danger' : undefined }) : null,
      p.children || null,
      p.actions ? h('footer', { className: 'ca-job__actions' }, p.actions) : null);
  }

  function Thumb(p) {
    return h('div', { className: 'ca-thumb', style: { aspectRatio: p.aspect || '16 / 9' } },
      p.src ? h('img', { src: p.src, alt: p.alt || '', style: { width: '100%', height: '100%', objectFit: 'cover' } }) : h(Icon, { name: 'film', size: 18 }),
      p.duration ? h('span', { className: 'ca-thumb__dur ca-tc' }, p.duration) : null);
  }

  function ClipCard(p) {
    return h('article', { className: cx('ca-card', 'ca-clip', p.selected && 'is-selected', p.status === 'rejected' && 'is-rejected') },
      h(Thumb, { duration: p.duration, src: p.thumbnail }),
      h('div', { className: 'ca-clip__body' },
        h('div', { className: 'ca-clip__top' },
          h(Badge, { dot: false }, p.type),
          p.preset ? h('span', { className: 'caption ca-faint ca-truncate' }, p.preset) : null,
          p.score != null ? h('span', { className: 'ca-clip__score ca-tc caption', title: 'Detection score' }, p.score) : null),
        h('div', { className: 'heading ca-clip__title' }, p.title),
        h('div', { className: 'ca-clip__range ca-tc caption' }, p.start + ' → ' + p.end),
        p.signals ? h('ul', { className: 'ca-signals', 'aria-label': 'Why it was picked' }, p.signals.map(function (s, i) {
          return h('li', { key: i }, h(Icon, { name: s.icon, size: 12 }), s.label);
        })) : null),
      h('div', { className: 'ca-clip__actions' },
        h(IconButton, { icon: 'check', label: 'Approve clip', size: 'sm', variant: 'secondary', active: p.status === 'approved', onClick: p.onApprove }),
        h(IconButton, { icon: 'x', label: 'Reject clip', size: 'sm', onClick: p.onReject })));
  }

  function AspectGlyph(p) {
    var parts = String(p.aspect || '16:9').split(':');
    var w = Number(parts[0]), hgt = Number(parts[1]), max = 26, W, H;
    if (w >= hgt) { W = max; H = Math.round(max * hgt / w); } else { H = max; W = Math.round(max * w / hgt); }
    return h('span', { className: 'ca-aspect', 'aria-hidden': true }, h('span', { className: 'ca-aspect__frame', style: { width: W + 'px', height: H + 'px' } }));
  }

  function PresetCard(p) {
    return h('button', { type: 'button', className: cx('ca-card', 'ca-preset', p.selected && 'is-selected'), 'aria-pressed': !!p.selected, onClick: p.onClick },
      h(AspectGlyph, { aspect: p.aspect }),
      h('span', { className: 'ca-preset__text' },
        h('span', { className: 'heading ca-truncate' }, p.name),
        h('span', { className: 'caption ca-muted ca-truncate' }, p.aspect + ' · ' + p.refs + ' reference' + (p.refs === 1 ? '' : 's') + (p.learned ? ' · ' + p.learned : ''))),
      p.score != null ? h('span', { className: 'ca-preset__score' }, h('span', { className: 'ca-tc' }, p.score), h('span', { className: 'caption ca-faint' }, 'match')) : null);
  }

  function ChatMessage(p) {
    var user = p.role === 'user';
    return h('div', { className: cx('ca-msg', user ? 'ca-msg--user' : 'ca-msg--editor') },
      user ? null : h('div', { className: 'label ca-faint' }, 'Editor' + (p.meta ? ' · ' + p.meta : '')),
      h('div', { className: 'ca-msg__body' }, p.children));
  }

  function Composer(p) {
    var text = useState(p.defaultValue || '');
    function submit(e) {
      e.preventDefault();
      if (!text[0].trim() || p.disabled) return;
      if (p.onSend) p.onSend(text[0]);
      text[1]('');
    }
    return h('form', { className: 'ca-composer', onSubmit: submit },
      p.context ? h('div', { className: 'ca-composer__ctx' }, p.context) : null,
      h('div', { className: 'ca-composer__row' },
        h('textarea', {
          className: 'ca-composer__input', rows: 2, value: text[0], disabled: p.disabled,
          placeholder: p.placeholder || 'Describe the change for this range…', 'aria-label': 'Polish request',
          onChange: function (e) { text[1](e.target.value); },
          onKeyDown: function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(e); } }
        }),
        h(IconButton, { icon: 'send', label: 'Send request', type: 'submit', variant: 'primary', disabled: p.disabled })));
  }

  function PlanPreview(p) {
    var applied = p.status === 'applied';
    var count = p.ops.length;
    return h('section', { className: 'ca-card ca-plan', 'aria-label': 'Plan preview' },
      h('header', { className: 'ca-plan__head' },
        h('span', { className: 'heading' }, 'Plan · ' + count + ' change' + (count === 1 ? '' : 's')),
        p.range ? h('span', { className: 'ca-plan__range ca-tc caption' }, p.range) : null),
      h('ol', { className: 'ca-plan__ops' }, p.ops.map(function (o, i) {
        return h('li', { key: i, className: 'ca-op' },
          h('span', { className: 'ca-op__verb' }, o.verb),
          h('span', { className: 'ca-op__target code' }, o.target),
          o.detail ? h('span', { className: 'ca-op__detail caption ca-muted' }, o.detail) : null);
      })),
      p.warning ? h(Banner, { tone: 'warn', compact: true, title: p.warning }) : null,
      h('footer', { className: 'ca-plan__foot' },
        applied ? h(Badge, { tone: 'signal', icon: 'check' }, 'Applied as ' + p.version)
          : h(React.Fragment, null,
            h('span', { className: 'caption ca-faint' }, 'Outside the range stays as is'),
            h('span', { className: 'ca-spacer' }),
            h(Button, { variant: 'ghost', size: 'sm', onClick: p.onDiscard }, 'Discard'),
            h(Button, { variant: 'primary', size: 'sm', onClick: p.onApply }, 'Apply as ' + p.version))));
  }

  function VersionList(p) {
    return h('ol', { className: 'ca-versions', 'aria-label': 'Versions' }, p.versions.map(function (v) {
      return h('li', { key: v.id, className: cx('ca-version', v.current && 'is-current') },
        h('span', { className: 'ca-version__id ca-tc caption' }, v.id),
        h('span', { className: 'ca-version__note ca-truncate' }, v.note),
        h('span', { className: 'caption ca-faint' }, v.time),
        v.current ? h(Badge, { tone: 'signal' }, 'Current')
          : h(Button, { variant: 'ghost', size: 'sm', icon: 'undo', onClick: function () { if (p.onRevert) p.onRevert(v.id); } }, 'Revert'));
    }));
  }

  function MetricRow(p) {
    var lo = p.min, hi = p.max, v = p.value, pad = (hi - lo) * 0.6 || 1;
    var a = p.scaleMin != null ? p.scaleMin : Math.min(lo, v) - pad;
    var b = p.scaleMax != null ? p.scaleMax : Math.max(hi, v) + pad;
    function pc(x) { return Math.max(0, Math.min(100, (x - a) / (b - a) * 100)); }
    var ok = v >= lo && v <= hi;
    var unit = p.unit || '';
    return h('div', { className: 'ca-metric' },
      h('div', { className: 'ca-metric__row' },
        h('span', { className: 'ca-metric__label' }, p.label),
        h('span', { className: 'ca-metric__value ca-tc caption' }, String(v) + unit),
        h(Badge, { tone: ok ? 'signal' : 'danger', icon: ok ? 'check' : 'alert' }, ok ? 'In range' : (v < lo ? 'Low' : 'High'))),
      h('div', { className: 'ca-metric__bar', 'aria-hidden': true },
        h('span', { className: 'ca-metric__band', style: { left: pc(lo) + '%', width: (pc(hi) - pc(lo)) + '%' } }),
        h('span', { className: cx('ca-metric__mark', !ok && 'is-off'), style: { left: pc(v) + '%' } })),
      h('div', { className: 'caption ca-faint' }, 'References ' + lo + '–' + hi + unit));
  }

  function StyleScore(p) {
    return h('div', { className: 'ca-score' },
      h('span', { className: 'display' }, p.score),
      h('span', { className: 'caption ca-muted' }, p.label || 'style match vs references'));
  }

  var CA = window.CA || (window.CA = {});
  Object.assign(CA, {
    Icon: Icon, Button: Button, IconButton: IconButton, PanelHeader: PanelHeader, Tabs: Tabs, SegmentedControl: SegmentedControl,
    Field: Field, TextField: TextField, TextArea: TextArea, Toggle: Toggle, Slider: Slider,
    Badge: Badge, StatusBadge: StatusBadge, Progress: Progress, Banner: Banner, EmptyState: EmptyState,
    Chip: Chip, Timecode: Timecode, RangeTimeline: RangeTimeline, Stages: Stages,
    JobRow: JobRow, Thumb: Thumb, ClipCard: ClipCard, PresetCard: PresetCard,
    ChatMessage: ChatMessage, Composer: Composer, PlanPreview: PlanPreview, VersionList: VersionList,
    MetricRow: MetricRow, StyleScore: StyleScore, ICON_NAMES: Object.keys(ICONS)
  });
})();
