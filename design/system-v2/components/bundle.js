/* @ds-bundle: {"format":4,"namespace":"CA","components":[{"name":"Composer"},{"name":"PlusMenu"},{"name":"Attachment"},{"name":"ContextStrip"},{"name":"ChatMessage"},{"name":"Thinking"},{"name":"WorkSteps"},{"name":"EditResult"},{"name":"ClipCard"},{"name":"PlanPreview"},{"name":"VersionList"},{"name":"PanelBar"},{"name":"EdgeTab"},{"name":"EditList"},{"name":"SettingRow"},{"name":"Button"},{"name":"IconButton"},{"name":"Chip"},{"name":"Badge"},{"name":"Toggle"},{"name":"SegmentedControl"},{"name":"Slider"},{"name":"Field"},{"name":"Progress"},{"name":"Banner"},{"name":"MetricRow"},{"name":"Timecode"},{"name":"Icon"},{"name":"Scene"},{"name":"Backdrop"}]} */
(function () {
  var React = window.React;
  var h = React.createElement;
  var useState = React.useState;
  var useRef = React.useRef;
  var useEffect = React.useEffect;
  var useLayoutEffect = React.useLayoutEffect;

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
    stop: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" stroke="none"/>',
    menu: '<path d="M5 9h14M5 15h9"/>',
    back: '<path d="M15 6l-6 6 6 6"/>',
    wand: '<path d="M5 19L15.5 8.5M13.5 6.5l4 4"/><path d="M18 3v3M16.500 4.500h3M7 5v3M5.500 6.500h3"/>',
    edit: '<path d="M13 5H7a2.500 2.500 0 0 0-2.500 2.500V17A2.500 2.500 0 0 0 7 19.500h9.500A2.500 2.500 0 0 0 19 17v-6"/><path d="M18.500 3.500l2 2L12 14l-3 1 1-3z"/>',
    minimize: '<rect x="4" y="5" width="16" height="14" rx="2.500"/><path d="M15 5v14M8 9.500l2.500 2.500L8 14.500"/>',
    folder: '<path d="M3.500 8a2 2 0 0 1 2-2h4l2 2.500h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    gear: '<path d="M10.300 3.500h3.400l.6 2.500 1.800 1 2.500-.7 1.700 2.900-1.900 1.800v2l1.900 1.800-1.700 2.900-2.500-.7-1.800 1-.6 2.500h-3.400l-.6-2.500-1.800-1-2.500.7-1.700-2.900L5.600 13v-2L3.700 9.200l1.700-2.900 2.500.7 1.800-1z"/><circle cx="12" cy="12" r="2.700"/>',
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
      h('button', { type: 'button', role: 'switch', 'aria-checked': on, 'aria-label': p.label ? undefined : p.name, disabled: p.disabled, className: 'ca-toggle__track', onClick: flip },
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

  var KIND_ICON = { zoom: 'zoom', caption: 'type', sfx: 'sfx', media: 'image', music: 'music', cut: 'scissors', effect: 'contrast', clip: 'film', range: 'flag' };

  function Chip(p) {
    var icon = p.icon || KIND_ICON[p.kind], tag = p.onClick ? 'button' : 'span';
    return h(tag, { type: p.onClick ? 'button' : undefined, onClick: p.onClick, className: cx('ca-chip', p.kind === 'range' && 'is-range') },
      icon ? h(Icon, { name: icon, size: 14 }) : null, h('span', { className: 'ca-truncate' }, p.label || p.children),
      p.onRemove ? h('button', { type: 'button', className: 'ca-chip__x', 'aria-label': 'Remove ' + (p.label || p.children), onClick: p.onRemove }, h(Icon, { name: 'x', size: 12 })) : null);
  }

  function Timecode(p) {
    return h('span', { className: cx('ca-tc', 'timecode', p.className) }, p.children);
  }

  function Thumb(p) {
    return h('div', { className: 'ca-thumb', style: { aspectRatio: p.aspect || '16 / 9' } },
      p.src ? h('img', { src: p.src, alt: p.alt || '', style: { width: '100%', height: '100%', objectFit: 'cover' } }) : (p.scene ? h(Scene, { name: p.scene }) : h(Icon, { name: 'film', size: 18 })),
      p.play ? h('button', { type: 'button', className: 'ca-thumb__play', 'aria-label': 'Play', onClick: p.onPlay }, h(Icon, { name: 'play', size: 18 })) : null,
      p.duration ? h('span', { className: 'ca-thumb__dur ca-tc' }, p.duration) : null);
  }

  function ClipCard(p) {
    var on = p.status === 'approved';
    return h('button', { type: 'button', className: cx('ca-clip', on && 'is-approved', p.enter && 'is-entering'), 'aria-pressed': on, onClick: p.onToggle },
      h(Thumb, { duration: p.duration, src: p.thumbnail, scene: p.scene }),
      h('span', { className: 'ca-clip__body' },
        h('span', { className: 'ca-clip__title' }, p.title),
        h('span', { className: 'caption ca-muted' }, p.why)),
      h('span', { className: 'ca-clip__tick', 'aria-hidden': true }, h(Icon, { name: 'check', size: 14 })));
  }

  function AspectGlyph(p) {
    var parts = String(p.aspect || '16:9').split(':');
    var w = Number(parts[0]), hgt = Number(parts[1]), max = p.size || 26, W, H;
    if (w >= hgt) { W = max; H = Math.round(max * hgt / w); } else { H = max; W = Math.round(max * w / hgt); }
    return h('span', { className: 'ca-aspect', 'aria-hidden': true, style: { width: max + 'px', height: max + 'px' } }, h('span', { className: 'ca-aspect__frame', style: { width: W + 'px', height: H + 'px' } }));
  }

  function ChatMessage(p) {
    var user = p.role === 'user', body = p.text != null ? p.text : p.children;
    if (p.stream && typeof body === 'string') {
      body = body.split(' ').map(function (w, i) {
        return h(React.Fragment, { key: i }, i ? ' ' : null, h('span', { className: 'ca-word', style: { animationDelay: 'calc(var(--stagger-word) * ' + i + ')' } }, w));
      });
    }
    return h('div', { className: cx('ca-msg', user ? 'ca-msg--user' : 'ca-msg--editor', p.enter && 'is-entering') },
      h('div', { className: 'ca-msg__body' }, body));
  }

  function SendButton(p) {
    var state = p.working ? 'working' : (p.ready ? 'ready' : 'empty');
    return h('button', { type: p.working ? 'button' : 'submit', className: 'ca-send is-' + state, disabled: !p.working && !p.ready, 'aria-label': p.working ? 'Stop' : 'Send', onClick: p.working ? p.onStop : undefined },
      h('span', { className: 'ca-send__arrow', 'aria-hidden': true }, h(Icon, { name: 'send', size: 18 })),
      h('span', { className: 'ca-send__stop', 'aria-hidden': true }, h(Icon, { name: 'stop', size: 18 })));
  }

  function Composer(p) {
    var internal = useState(p.defaultValue || '');
    var text = p.value !== undefined ? p.value : internal[0];
    var area = useRef(null), last = useRef(0);
    function set(v) { if (p.value === undefined) internal[1](v); if (p.onChange) p.onChange(v); }
    useLayoutEffect(function () {
      var el = area.current; if (!el) return;
      var max = p.maxHeight || 160;
      el.style.transition = 'none'; el.style.height = '0px';
      var next = Math.min(Math.max(el.scrollHeight, 20), max);
      el.style.overflowY = el.scrollHeight > max ? 'auto' : 'hidden';
      el.style.height = (last.current || next) + 'px';
      void el.offsetHeight;
      el.style.transition = ''; el.style.height = next + 'px';
      last.current = next;
    }, [text]);
    function submit(e) {
      e.preventDefault();
      if (!text.trim() || p.working) return;
      if (p.onSend) p.onSend(text.trim());
      set('');
    }
    var files = p.attachments || [];
    return h('form', { className: 'ca-composer', onSubmit: submit },
      files.length ? h('div', { className: 'ca-composer__files' }, files.map(function (f, i) {
        return h(Attachment, Object.assign({ key: f.name }, f, { onRemove: p.onRemoveAttachment ? function () { p.onRemoveAttachment(i); } : undefined }));
      })) : null,
      h('textarea', {
        ref: area, className: 'ca-composer__input', rows: 1, value: text,
        placeholder: p.placeholder || 'Say what you want', 'aria-label': p.label || 'Message the editor',
        onChange: function (e) { set(e.target.value); },
        onKeyDown: function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(e); } }
      }),
      h('div', { className: 'ca-composer__bar' },
        h(PlusMenu, { items: p.menu || [], onPick: p.onMenu, defaultOpen: p.menuOpen }),
        h('span', { className: 'ca-spacer' }),
        h(SendButton, { ready: !!text.trim(), working: p.working, onStop: p.onStop })));
  }

  function PlusMenu(p) {
    var open = useState(!!p.defaultOpen), sub = useState(null), box = useRef(null);
    useEffect(function () {
      if (!open[0]) return;
      function away(e) { if (box.current && !box.current.contains(e.target)) close(); }
      document.addEventListener('pointerdown', away);
      return function () { document.removeEventListener('pointerdown', away); };
    }, [open[0]]);
    function close() { open[1](false); sub[1](null); }
    function row(o, nested) {
      return h('button', { key: o.id, type: 'button', role: nested ? 'menuitemradio' : 'menuitem', 'aria-checked': nested ? !!o.checked : undefined, 'aria-haspopup': o.items ? 'menu' : undefined, className: 'ca-menu__item',
        onClick: function () { if (o.items) sub[1](o.id); else { if (p.onPick) p.onPick(o.id); close(); } } },
        o.aspect ? h(AspectGlyph, { aspect: o.aspect, size: 18 }) : h(Icon, { name: o.icon || 'film', size: 18 }),
        h('span', { className: 'ca-menu__label' }, o.label),
        o.value ? h('span', { className: 'ca-menu__value' }, o.value) : null,
        o.items ? h(Icon, { name: 'chevron-right', size: 14 }) : (o.checked ? h(Icon, { name: 'check', size: 16 }) : null));
    }
    var parent = p.items.filter(function (o) { return o.id === sub[0]; })[0];
    return h('div', { className: 'ca-plus', ref: box, onKeyDown: function (e) { if (e.key === 'Escape') close(); } },
      h('button', { type: 'button', className: cx('ca-iconbtn', 'ca-iconbtn--md', 'ca-plus__btn', open[0] && 'is-open'), 'aria-label': 'Add', 'aria-haspopup': 'menu', 'aria-expanded': open[0], onClick: function () { if (open[0]) close(); else open[1](true); } }, h(Icon, { name: 'plus', size: 20 })),
      open[0] ? h('div', { className: 'ca-menu', role: 'menu', 'aria-label': parent ? parent.label : 'Add' },
        h('div', { key: parent ? parent.id : 'root', className: cx('ca-menu__page', parent && 'is-sub') },
          parent ? h('button', { type: 'button', className: 'ca-menu__item ca-menu__back', onClick: function () { sub[1](null); } }, h(Icon, { name: 'back', size: 18 }), h('span', { className: 'ca-menu__label' }, parent.label)) : null,
          (parent ? parent.items : p.items).map(function (o) { return row(o, !!parent); }))) : null);
  }

  function Attachment(p) {
    return h('div', { className: 'ca-file' },
      h('span', { className: 'ca-file__icon', 'aria-hidden': true }, p.scene ? h(Scene, { name: p.scene }) : h(Icon, { name: p.icon || 'film', size: 16 })),
      h('span', { className: 'ca-file__text' }, h('span', { className: 'ca-file__name ca-truncate' }, p.name), p.meta ? h('span', { className: 'caption ca-file__meta ca-truncate' }, p.meta) : null),
      p.onRemove ? h('button', { type: 'button', className: 'ca-file__x', 'aria-label': 'Remove ' + p.name, onClick: p.onRemove }, h(Icon, { name: 'x', size: 12 })) : null);
  }

  function Thinking(p) {
    return h('span', { className: 'ca-thinking', role: 'status' }, p.text || p.children);
  }

  function WorkSteps(p) {
    var open = useState(!!p.defaultOpen);
    var now = p.steps.filter(function (s) { return s.status === 'active' || s.status === 'failed'; })[0];
    return h('div', { className: 'ca-work' },
      h('button', { type: 'button', className: cx('ca-work__line', open[0] && 'is-open'), 'aria-expanded': open[0], onClick: function () { open[1](!open[0]); } },
        p.paused && now ? h('span', null, now.label) : now ? (now.status === 'failed' ? h('span', { className: 'ca-work__failed' }, now.label) : h(Thinking, { key: now.label, text: now.label })) : h('span', null, p.summary),
        now && (p.paused || p.eta) ? h('span', { className: 'ca-tc caption' }, p.paused ? 'Paused' : p.eta) : null,
        h(Icon, { name: 'chevron-right', size: 14 })),
      open[0] ? h('ol', { className: 'ca-steps' }, p.steps.map(function (s) {
        return h('li', { key: s.label, className: 'ca-step is-' + s.status },
          h('span', { className: 'ca-step__mark', 'aria-hidden': true }, s.status === 'done' ? h(Icon, { name: 'check', size: 14 }) : (s.status === 'failed' ? h(Icon, { name: 'alert', size: 14 }) : h('span', { className: 'ca-step__dot' }))),
          h('span', null, s.label),
          h('span', { className: 'ca-visually-hidden' }, ', ' + s.status));
      })) : null);
  }

  function EditResult(p) {
    return h('article', { className: cx('ca-result', p.enter && 'is-entering') },
      h(Thumb, { aspect: p.aspect || '9 / 16', duration: p.duration, src: p.thumbnail, scene: p.scene, play: true, onPlay: p.onPlay }),
      h('div', { className: 'ca-result__body' },
        h('div', { className: 'title' }, p.title),
        h('div', { className: 'caption ca-muted ca-tc' }, p.range),
        p.match ? h('div', { className: 'caption ca-result__match' }, h(Icon, { name: 'check', size: 14 }), p.match) : null,
        h('div', { className: 'ca-result__actions' },
          h(Button, { variant: p.quiet ? 'secondary' : 'primary', onClick: p.onOpen }, p.openLabel || 'Open in Resolve'),
          h(Button, { onClick: p.onReveal }, 'Show in Finder'))));
  }

  function ContextStrip(p) {
    var open = useState(false), box = useRef(null), styles = p.styles || [];
    var current = styles.filter(function (o) { return o.checked; })[0];
    useEffect(function () {
      if (!open[0]) return;
      function away(e) { if (box.current && !box.current.contains(e.target)) open[1](false); }
      document.addEventListener('pointerdown', away);
      return function () { document.removeEventListener('pointerdown', away); };
    }, [open[0]]);
    return h('div', { className: 'ca-strip', ref: box, onKeyDown: function (e) { if (e.key === 'Escape') open[1](false); } },
      h('span', { className: cx('ca-strip__source', p.range && 'is-range') }, h(Icon, { name: p.range ? 'flag' : (p.icon || 'folder'), size: 16 }), h('span', { className: 'ca-truncate' }, p.range || p.source),
        p.range && p.onClearRange ? h('button', { type: 'button', className: 'ca-x', 'aria-label': 'Stop using the range', onClick: p.onClearRange }, h(Icon, { name: 'x', size: 12 })) : null),
      current ? h('button', { type: 'button', className: cx('ca-strip__style', open[0] && 'is-open'), 'aria-haspopup': 'menu', 'aria-expanded': open[0], 'aria-label': 'Style: ' + current.label, onClick: function () { open[1](!open[0]); } }, current.label, h(Icon, { name: 'chevron-down', size: 14 })) : null,
      open[0] ? h('div', { className: 'ca-menu is-right', role: 'menu', 'aria-label': 'Style' }, styles.map(function (o) {
        return h('button', { key: o.id, type: 'button', role: 'menuitemradio', 'aria-checked': !!o.checked, className: 'ca-menu__item', onClick: function () { if (p.onStyle) p.onStyle(o.id); open[1](false); } },
          o.aspect ? h(AspectGlyph, { aspect: o.aspect, size: 16 }) : h(Icon, { name: 'chat', size: 16 }), h('span', { className: 'ca-menu__label' }, o.label), o.checked ? h(Icon, { name: 'check', size: 16 }) : null);
      })) : null);
  }

  function PanelBar(p) {
    return h('header', { className: 'ca-bar' },
      p.windowed ? h('span', { className: 'ca-lights', 'aria-hidden': true }, h('i'), h('i'), h('i')) : null,
      p.onBack ? h(IconButton, { icon: 'back', label: 'Back', onClick: p.onBack }) : null,
      h('h2', { className: cx('ca-bar__title ca-truncate', p.onBack && 'has-back') }, p.title),
      p.onSettings ? h(IconButton, { icon: 'gear', label: 'Settings', onClick: p.onSettings }) : null,
      p.onNew ? h(IconButton, { icon: 'edit', label: 'New edit', onClick: p.onNew }) : null,
      p.onMinimize ? h(IconButton, { icon: 'minimize', label: 'Minimize to the edge', onClick: p.onMinimize }) : null);
  }

  function EdgeTab(p) {
    var say = p.state === 'working' ? ', working' : (p.state === 'done' ? ', edit ready' : '');
    return h('button', { type: 'button', className: cx('ca-edge', p.open && 'is-open'), 'aria-label': 'Open Content Automator' + say, inert: p.open ? undefined : '', onClick: p.onClick },
      h('span', { className: 'ca-panel__glass' }),
      h(Icon, { name: 'chat', size: 18 }),
      p.state === 'working' ? h('span', { className: 'ca-spinner', 'aria-hidden': true }) : (p.state === 'done' ? h('span', { className: 'ca-edge__dot', 'aria-hidden': true }) : null));
  }

  function EditList(p) {
    var shown = p.limit ? p.items.slice(0, p.limit) : p.items;
    return h('nav', { className: 'ca-edits', 'aria-label': 'Past edits' },
      shown.map(function (it) {
        return h('button', { key: it.id, type: 'button', className: 'ca-edits__row', onClick: function () { if (p.onPick) p.onPick(it.id); } },
          h('span', { className: 'ca-truncate' }, it.label),
          it.working ? h('span', { className: 'ca-spinner', role: 'img', 'aria-label': 'Working' }) : h('span', { className: 'ca-edits__when' }, it.when));
      }),
      p.limit && p.items.length > p.limit ? h('button', { type: 'button', className: 'ca-edits__row ca-edits__all', onClick: p.onAll }, 'View all (' + p.items.length + ')') : null);
  }

  function SettingRow(p) {
    var text = [p.aspect ? h(AspectGlyph, { key: 'a', aspect: p.aspect, size: 18 }) : (p.icon ? h(Icon, { key: 'i', name: p.icon, size: 18 }) : null),
      h('span', { key: 't', className: 'ca-setting__text' }, h('span', null, p.label), p.hint ? h('span', { className: 'caption ca-muted' }, p.hint) : null)];
    if (p.kind === 'toggle') return h('div', { className: 'ca-setting' }, text, h(Toggle, { defaultChecked: p.on, checked: p.checked, onChange: p.onChange, name: p.label }));
    if (p.kind === 'button') return h('div', { className: 'ca-setting' }, text, h(Button, { size: 'sm', onClick: p.onClick }, p.action));
    if (p.kind === 'text') return h('div', { className: 'ca-setting' }, text, p.value ? h('span', { className: 'ca-setting__value ca-truncate' }, p.value) : null);
    return h('button', { type: 'button', className: 'ca-setting is-link', onClick: p.onClick, 'aria-pressed': p.kind === 'pick' ? !!p.checked : undefined }, text,
      p.value ? h('span', { className: 'ca-setting__value ca-truncate' }, p.value) : null,
      p.kind === 'pick' ? (p.checked ? h(Icon, { name: 'check', size: 16 }) : null) : h(Icon, { name: 'chevron-right', size: 14 }));
  }

  var CAM = '<rect x="236" y="0" width="84" height="62" fill="CAMBG"/><circle cx="278" cy="29" r="13" fill="#8d5a3b"/><path d="M250 62c2-18 14-22 28-22s26 4 28 22z" fill="SHIRT"/><path d="M264 28a14 14 0 0 1 28 0" fill="none" stroke="#1c1c1c" stroke-width="4"/>';
  function cam(bg, shirt) { return CAM.replace('CAMBG', bg).replace('SHIRT', shirt); }
  var SCENES = {
    road: '<rect width="320" height="180" fill="#9cc3d9"/><path d="M0 92l70-34 58 26 72-40 120 52v84H0z" fill="#7d9a86"/><rect y="104" width="320" height="76" fill="#b99b62"/><path d="M148 104h22l74 76H76z" fill="#6d6a66"/><path d="M158 112h3l2 14h-7zM156 136h7l3 20h-13z" fill="#efe6cf"/><rect x="56" y="92" width="6" height="40" fill="#e9e4d6"/><rect x="56" y="98" width="6" height="8" fill="#c2452f"/>' + cam('#33415c', '#d8d3c4'),
    map: '<rect width="320" height="180" fill="#a9cfe3"/><path d="M18 34l52-14 40 18 6 34-28 20-10 40-24-6-20-44z" fill="#cddfae"/><path d="M150 30l74-12 66 26 14 48-40 22-20 38-34-14-22-48-34-20z" fill="#e6dfb4"/><path d="M118 130l30-6 16 26-20 20-26-12z" fill="#cddfae"/><path d="M96 96L214 70" stroke="#23262b" stroke-width="3" stroke-dasharray="6 6"/><circle cx="96" cy="96" r="8" fill="#d4472f"/><circle cx="214" cy="70" r="8" fill="#23262b"/>' + cam('#5b4632', '#d8d3c4'),
    chat: '<rect width="320" height="180" fill="#23363a"/><rect x="24" y="28" width="150" height="16" rx="8" fill="#5f9c92"/><rect x="24" y="54" width="186" height="16" rx="8" fill="#3f6f6b"/><rect x="24" y="80" width="112" height="16" rx="8" fill="#e2c06b"/><rect x="24" y="106" width="170" height="16" rx="8" fill="#3f6f6b"/><rect x="24" y="132" width="132" height="16" rx="8" fill="#5f9c92"/>' + cam('#7a3f34', '#d8d3c4'),
    short: '<rect width="180" height="320" fill="#9cc3d9"/><path d="M0 196l46-24 40 16 48-30 46 24v60H0z" fill="#7d9a86"/><rect y="216" width="180" height="104" fill="#b99b62"/><path d="M82 216h18l58 104H18z" fill="#6d6a66"/><path d="M89 226h4l2 18h-8zM86 258h10l4 30H82z" fill="#efe6cf"/><rect width="180" height="118" fill="#33415c"/><path d="M36 118c4-34 28-42 54-42s50 8 54 42z" fill="#d8d3c4"/><circle cx="90" cy="54" r="27" fill="#8d5a3b"/><path d="M61 52a29 29 0 0 1 58 0" fill="none" stroke="#1c1c1c" stroke-width="7"/><circle cx="90" cy="65" r="6" fill="#4a2417"/><rect x="28" y="136" width="124" height="24" rx="5" fill="#ffffff"/><rect x="40" y="144" width="42" height="8" rx="4" fill="#1a1a1a"/><rect x="88" y="144" width="52" height="8" rx="4" fill="#c2452f"/>'
  };
  SCENES.editor = '<rect width="1440" height="900" fill="#1b1b1e"/><rect width="1440" height="44" fill="#242428"/><g fill="#5a5a60"><rect x="20" y="18" width="70" height="8" rx="4"/><rect x="108" y="18" width="46" height="8" rx="4"/><rect x="172" y="18" width="58" height="8" rx="4"/></g><rect x="0" y="44" width="312" height="486" fill="#212125"/><rect x="20" y="66" width="90" height="8" rx="4" fill="#77777d"/><svg x="20" y="96" width="130" height="74" viewBox="0 0 320 180">@@road@@</svg><rect x="20" y="176" width="84" height="7" rx="3.500" fill="#5a5a60"/><svg x="162" y="96" width="130" height="74" viewBox="0 0 320 180">@@map@@</svg><rect x="162" y="176" width="64" height="7" rx="3.500" fill="#5a5a60"/><svg x="20" y="200" width="130" height="74" viewBox="0 0 320 180">@@chat@@</svg><rect x="20" y="280" width="96" height="7" rx="3.500" fill="#5a5a60"/><svg x="162" y="200" width="130" height="74" viewBox="0 0 320 180">@@road@@</svg><rect x="162" y="280" width="70" height="7" rx="3.500" fill="#5a5a60"/><svg x="20" y="304" width="130" height="74" viewBox="0 0 320 180">@@map@@</svg><rect x="20" y="384" width="58" height="7" rx="3.500" fill="#5a5a60"/><svg x="162" y="304" width="130" height="74" viewBox="0 0 320 180">@@chat@@</svg><rect x="162" y="384" width="90" height="7" rx="3.500" fill="#5a5a60"/><rect x="313" y="44" width="746" height="486" fill="#151517"/><svg x="345" y="80" width="682" height="384" viewBox="0 0 320 180">@@road@@</svg><g fill="#8a8a90"><path d="M676 490l16 9-16 9z"/><rect x="640" y="491" width="4" height="16"/><path d="M660 491v16l-14-8z"/><path d="M712 491v16l14-8z"/><rect x="728" y="491" width="4" height="16"/></g><rect x="1060" y="44" width="380" height="486" fill="#212125"/><rect x="1080" y="66" width="76" height="8" rx="4" fill="#77777d"/><svg x="1080" y="96" width="340" height="190" viewBox="0 0 320 180">@@map@@</svg><rect x="1080" y="330" width="340" height="152" fill="#0f0f11"/><rect x="1090" y="426" width="2" height="52" fill="#d4574c"/><rect x="1093" y="448" width="2" height="30" fill="#d4574c"/><rect x="1096" y="456" width="2" height="22" fill="#d4574c"/><rect x="1099" y="425" width="2" height="53" fill="#d4574c"/><rect x="1102" y="431" width="2" height="47" fill="#d4574c"/><rect x="1105" y="455" width="2" height="23" fill="#d4574c"/><rect x="1108" y="425" width="2" height="53" fill="#d4574c"/><rect x="1111" y="434" width="2" height="44" fill="#d4574c"/><rect x="1114" y="458" width="2" height="20" fill="#d4574c"/><rect x="1117" y="445" width="2" height="33" fill="#d4574c"/><rect x="1120" y="417" width="2" height="61" fill="#d4574c"/><rect x="1123" y="441" width="2" height="37" fill="#d4574c"/><rect x="1126" y="445" width="2" height="33" fill="#d4574c"/><rect x="1129" y="415" width="2" height="63" fill="#d4574c"/><rect x="1132" y="444" width="2" height="34" fill="#d4574c"/><rect x="1135" y="465" width="2" height="13" fill="#d4574c"/><rect x="1138" y="435" width="2" height="43" fill="#d4574c"/><rect x="1141" y="427" width="2" height="51" fill="#d4574c"/><rect x="1144" y="451" width="2" height="27" fill="#d4574c"/><rect x="1147" y="435" width="2" height="43" fill="#d4574c"/><rect x="1150" y="410" width="2" height="68" fill="#d4574c"/><rect x="1153" y="455" width="2" height="23" fill="#d4574c"/><rect x="1156" y="455" width="2" height="23" fill="#d4574c"/><rect x="1159" y="425" width="2" height="53" fill="#d4574c"/><rect x="1162" y="437" width="2" height="41" fill="#d4574c"/><rect x="1165" y="455" width="2" height="23" fill="#d4574c"/><rect x="1168" y="424" width="2" height="54" fill="#d4574c"/><rect x="1171" y="420" width="2" height="58" fill="#d4574c"/><rect x="1174" y="465" width="2" height="13" fill="#d4574c"/><rect x="1177" y="445" width="2" height="33" fill="#d4574c"/><rect x="1180" y="423" width="2" height="55" fill="#d4574c"/><rect x="1183" y="447" width="2" height="31" fill="#d4574c"/><rect x="1186" y="444" width="2" height="34" fill="#d4574c"/><rect x="1189" y="414" width="2" height="64" fill="#d4574c"/><rect x="1192" y="430" width="2" height="48" fill="#d4574c"/><rect x="1195" y="465" width="2" height="13" fill="#d4574c"/><rect x="1198" y="435" width="2" height="43" fill="#d4574c"/><rect x="1201" y="433" width="2" height="45" fill="#d4574c"/><rect x="1204" y="458" width="2" height="20" fill="#58b06a"/><rect x="1207" y="434" width="2" height="44" fill="#58b06a"/><rect x="1210" y="416" width="2" height="62" fill="#58b06a"/><rect x="1213" y="440" width="2" height="38" fill="#58b06a"/><rect x="1216" y="455" width="2" height="23" fill="#58b06a"/><rect x="1219" y="424" width="2" height="54" fill="#58b06a"/><rect x="1222" y="444" width="2" height="34" fill="#58b06a"/><rect x="1225" y="454" width="2" height="24" fill="#58b06a"/><rect x="1228" y="424" width="2" height="54" fill="#58b06a"/><rect x="1231" y="426" width="2" height="52" fill="#58b06a"/><rect x="1234" y="450" width="2" height="28" fill="#58b06a"/><rect x="1237" y="444" width="2" height="34" fill="#58b06a"/><rect x="1240" y="430" width="2" height="48" fill="#58b06a"/><rect x="1243" y="454" width="2" height="24" fill="#58b06a"/><rect x="1246" y="444" width="2" height="34" fill="#58b06a"/><rect x="1249" y="414" width="2" height="64" fill="#58b06a"/><rect x="1252" y="436" width="2" height="42" fill="#58b06a"/><rect x="1255" y="444" width="2" height="34" fill="#58b06a"/><rect x="1258" y="434" width="2" height="44" fill="#58b06a"/><rect x="1261" y="440" width="2" height="38" fill="#58b06a"/><rect x="1264" y="464" width="2" height="14" fill="#58b06a"/><rect x="1267" y="434" width="2" height="44" fill="#58b06a"/><rect x="1270" y="422" width="2" height="56" fill="#58b06a"/><rect x="1273" y="446" width="2" height="32" fill="#58b06a"/><rect x="1276" y="433" width="2" height="45" fill="#58b06a"/><rect x="1279" y="426" width="2" height="52" fill="#58b06a"/><rect x="1282" y="450" width="2" height="28" fill="#58b06a"/><rect x="1285" y="454" width="2" height="24" fill="#58b06a"/><rect x="1288" y="424" width="2" height="54" fill="#58b06a"/><rect x="1291" y="432" width="2" height="46" fill="#58b06a"/><rect x="1294" y="453" width="2" height="25" fill="#58b06a"/><rect x="1297" y="423" width="2" height="55" fill="#58b06a"/><rect x="1300" y="436" width="2" height="42" fill="#58b06a"/><rect x="1303" y="460" width="2" height="18" fill="#58b06a"/><rect x="1306" y="444" width="2" height="34" fill="#58b06a"/><rect x="1309" y="418" width="2" height="60" fill="#58b06a"/><rect x="1312" y="443" width="2" height="35" fill="#58b06a"/><rect x="1315" y="443" width="2" height="35" fill="#58b06a"/><rect x="1318" y="413" width="2" height="65" fill="#5488d8"/><rect x="1321" y="446" width="2" height="32" fill="#5488d8"/><rect x="1324" y="464" width="2" height="14" fill="#5488d8"/><rect x="1327" y="433" width="2" height="45" fill="#5488d8"/><rect x="1330" y="429" width="2" height="49" fill="#5488d8"/><rect x="1333" y="453" width="2" height="25" fill="#5488d8"/><rect x="1336" y="433" width="2" height="45" fill="#5488d8"/><rect x="1339" y="411" width="2" height="67" fill="#5488d8"/><rect x="1342" y="456" width="2" height="22" fill="#5488d8"/><rect x="1345" y="453" width="2" height="25" fill="#5488d8"/><rect x="1348" y="423" width="2" height="55" fill="#5488d8"/><rect x="1351" y="439" width="2" height="39" fill="#5488d8"/><rect x="1354" y="453" width="2" height="25" fill="#5488d8"/><rect x="1357" y="423" width="2" height="55" fill="#5488d8"/><rect x="1360" y="421" width="2" height="57" fill="#5488d8"/><rect x="1363" y="467" width="2" height="11" fill="#5488d8"/><rect x="1366" y="443" width="2" height="35" fill="#5488d8"/><rect x="1369" y="425" width="2" height="53" fill="#5488d8"/><rect x="1372" y="449" width="2" height="29" fill="#5488d8"/><rect x="1375" y="443" width="2" height="35" fill="#5488d8"/><rect x="1378" y="412" width="2" height="66" fill="#5488d8"/><rect x="1381" y="432" width="2" height="46" fill="#5488d8"/><rect x="1384" y="463" width="2" height="15" fill="#5488d8"/><rect x="1387" y="433" width="2" height="45" fill="#5488d8"/><rect x="1390" y="435" width="2" height="43" fill="#5488d8"/><rect x="1393" y="459" width="2" height="19" fill="#5488d8"/><rect x="1396" y="432" width="2" height="46" fill="#5488d8"/><rect x="1399" y="418" width="2" height="60" fill="#5488d8"/><rect x="1402" y="442" width="2" height="36" fill="#5488d8"/><rect x="1405" y="453" width="2" height="25" fill="#5488d8"/><rect x="1408" y="423" width="2" height="55" fill="#5488d8"/><rect x="1411" y="445" width="2" height="33" fill="#5488d8"/><rect x="1414" y="452" width="2" height="26" fill="#5488d8"/><rect x="1417" y="422" width="2" height="56" fill="#5488d8"/><rect x="1420" y="428" width="2" height="50" fill="#5488d8"/><rect x="1423" y="452" width="2" height="26" fill="#5488d8"/><rect y="531" width="1440" height="369" fill="#1e1e21"/><rect y="531" width="1440" height="30" fill="#26262a"/><rect x="96" y="551" width="1" height="10" fill="#6a6a70"/><rect x="152" y="551" width="1" height="10" fill="#6a6a70"/><rect x="208" y="551" width="1" height="10" fill="#6a6a70"/><rect x="264" y="551" width="1" height="10" fill="#6a6a70"/><rect x="320" y="551" width="1" height="10" fill="#6a6a70"/><rect x="376" y="551" width="1" height="10" fill="#6a6a70"/><rect x="432" y="551" width="1" height="10" fill="#6a6a70"/><rect x="488" y="551" width="1" height="10" fill="#6a6a70"/><rect x="544" y="551" width="1" height="10" fill="#6a6a70"/><rect x="600" y="551" width="1" height="10" fill="#6a6a70"/><rect x="656" y="551" width="1" height="10" fill="#6a6a70"/><rect x="712" y="551" width="1" height="10" fill="#6a6a70"/><rect x="768" y="551" width="1" height="10" fill="#6a6a70"/><rect x="824" y="551" width="1" height="10" fill="#6a6a70"/><rect x="880" y="551" width="1" height="10" fill="#6a6a70"/><rect x="936" y="551" width="1" height="10" fill="#6a6a70"/><rect x="992" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1048" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1104" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1160" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1216" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1272" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1328" y="551" width="1" height="10" fill="#6a6a70"/><rect x="1384" y="551" width="1" height="10" fill="#6a6a70"/><rect x="96" y="590" width="96" height="26" rx="3" fill="#4f7fc4"/><rect x="96" y="590" width="96" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="195" y="590" width="190" height="26" rx="3" fill="#4f7fc4"/><rect x="195" y="590" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="451" y="590" width="190" height="26" rx="3" fill="#4f7fc4"/><rect x="451" y="590" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="644" y="590" width="140" height="26" rx="3" fill="#4f7fc4"/><rect x="644" y="590" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="787" y="590" width="60" height="26" rx="3" fill="#4f7fc4"/><rect x="787" y="590" width="60" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="850" y="590" width="240" height="26" rx="3" fill="#4f7fc4"/><rect x="850" y="590" width="240" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1093" y="590" width="96" height="26" rx="3" fill="#4f7fc4"/><rect x="1093" y="590" width="96" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1192" y="590" width="140" height="26" rx="3" fill="#4f7fc4"/><rect x="1192" y="590" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1335" y="590" width="60" height="26" rx="3" fill="#4f7fc4"/><rect x="1335" y="590" width="60" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1398" y="590" width="42" height="26" rx="3" fill="#4f7fc4"/><rect x="1398" y="590" width="42" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="590" width="62" height="26" rx="3" fill="#2c2c2f"/><rect x="195" y="620" width="140" height="26" rx="3" fill="#4f7fc4"/><rect x="195" y="620" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="724" y="620" width="190" height="26" rx="3" fill="#4f7fc4"/><rect x="724" y="620" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1159" y="620" width="240" height="26" rx="3" fill="#4f7fc4"/><rect x="1159" y="620" width="240" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1402" y="620" width="38" height="26" rx="3" fill="#4f7fc4"/><rect x="1402" y="620" width="38" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="620" width="62" height="26" rx="3" fill="#2c2c2f"/><rect x="96" y="650" width="240" height="26" rx="3" fill="#c98a3c"/><rect x="96" y="650" width="240" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="339" y="650" width="140" height="26" rx="3" fill="#c98a3c"/><rect x="339" y="650" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="725" y="650" width="190" height="26" rx="3" fill="#c98a3c"/><rect x="725" y="650" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1273" y="650" width="167" height="26" rx="3" fill="#c98a3c"/><rect x="1273" y="650" width="167" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="650" width="62" height="26" rx="3" fill="#2c2c2f"/><rect x="96" y="690" width="140" height="26" rx="3" fill="#3f9a78"/><rect x="96" y="690" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="239" y="690" width="190" height="26" rx="3" fill="#3f9a78"/><rect x="239" y="690" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="432" y="690" width="96" height="26" rx="3" fill="#3f9a78"/><rect x="432" y="690" width="96" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="630" y="690" width="96" height="26" rx="3" fill="#3f9a78"/><rect x="630" y="690" width="96" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="729" y="690" width="190" height="26" rx="3" fill="#3f9a78"/><rect x="729" y="690" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="922" y="690" width="140" height="26" rx="3" fill="#3f9a78"/><rect x="922" y="690" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1065" y="690" width="240" height="26" rx="3" fill="#3f9a78"/><rect x="1065" y="690" width="240" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1308" y="690" width="132" height="26" rx="3" fill="#3f9a78"/><rect x="1308" y="690" width="132" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="690" width="62" height="26" rx="3" fill="#2c2c2f"/><rect x="239" y="720" width="60" height="26" rx="3" fill="#3f9a78"/><rect x="239" y="720" width="60" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="302" y="720" width="140" height="26" rx="3" fill="#3f9a78"/><rect x="302" y="720" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="445" y="720" width="240" height="26" rx="3" fill="#3f9a78"/><rect x="445" y="720" width="240" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="913" y="720" width="60" height="26" rx="3" fill="#3f9a78"/><rect x="913" y="720" width="60" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="976" y="720" width="140" height="26" rx="3" fill="#3f9a78"/><rect x="976" y="720" width="140" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1405" y="720" width="35" height="26" rx="3" fill="#3f9a78"/><rect x="1405" y="720" width="35" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="720" width="62" height="26" rx="3" fill="#2c2c2f"/><rect x="96" y="750" width="190" height="26" rx="3" fill="#8b62b8"/><rect x="96" y="750" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="289" y="750" width="240" height="26" rx="3" fill="#8b62b8"/><rect x="289" y="750" width="240" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="595" y="750" width="96" height="26" rx="3" fill="#8b62b8"/><rect x="595" y="750" width="96" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="837" y="750" width="190" height="26" rx="3" fill="#8b62b8"/><rect x="837" y="750" width="190" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1385" y="750" width="55" height="26" rx="3" fill="#8b62b8"/><rect x="1385" y="750" width="55" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="750" width="62" height="26" rx="3" fill="#2c2c2f"/><rect x="96" y="780" width="420" height="26" rx="3" fill="#b0566a"/><rect x="96" y="780" width="420" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="1365" y="780" width="75" height="26" rx="3" fill="#b0566a"/><rect x="1365" y="780" width="75" height="5" rx="2" fill="#ffffff" opacity=".18"/><rect x="20" y="780" width="62" height="26" rx="3" fill="#2c2c2f"/><path d="M640 531h12v10l-6 8-6-8z" fill="#e25b4d"/><rect x="645.500" y="545" width="1.500" height="355" fill="#e25b4d"/>'.replace(/@@(\w+)@@/g, function (m, n) { return SCENES[n]; });
  SCENES.desktop = '<rect width="1440" height="900" fill="#8fc3dc"/><circle cx="1180" cy="210" r="86" fill="#ffe2a6"/><path d="M0 420l220-120 180 90 240-170 260 190 220-130 320 170v450H0z" fill="#7fa3b8"/><path d="M0 560l260-110 300 120 280-140 330 150 270-90v410H0z" fill="#5f8f7d"/><path d="M0 700l340-90 420 110 300-80 380 90v170H0z" fill="#3f7360"/><path d="M620 900c40-120 180-140 190-230 6-50-50-70-40-120l26 0c2 46 70 60 70 124 0 96-110 120-96 226z" fill="#e9dcc0"/><rect width="1440" height="26" fill="#ffffff" opacity=".45"/>';

  function Backdrop(p) {
    return h('svg', { className: 'ca-backdrop', viewBox: '0 0 1440 900', preserveAspectRatio: 'xMaxYMid slice', 'aria-hidden': true, dangerouslySetInnerHTML: { __html: SCENES[p.name] || SCENES.editor } });
  }

  function Scene(p) {
    return h('svg', { className: 'ca-scene', viewBox: p.name === 'short' ? '0 0 180 320' : '0 0 320 180', preserveAspectRatio: p.name === 'short' ? 'xMidYMin slice' : 'xMidYMid slice', 'aria-hidden': true, dangerouslySetInnerHTML: { __html: SCENES[p.name] || SCENES.road } });
  }

  function PlanPreview(p) {
    var applied = p.status === 'applied';
    return h('section', { className: cx('ca-card', 'ca-plan', p.enter && 'is-entering'), 'aria-label': 'Plan' },
      h('ol', { className: 'ca-plan__ops' }, p.ops.map(function (o, i) {
        return h('li', { key: i, className: 'ca-op' }, h(Icon, { name: KIND_ICON[o.kind] || 'edit', size: 16 }),
          h('span', { className: 'ca-op__text' }, h('span', null, o.label), o.detail ? h('span', { className: 'caption ca-muted' }, o.detail) : null));
      })),
      p.warning ? h(Banner, { tone: 'warn', compact: true, title: p.warning }) : null,
      h('footer', { className: 'ca-plan__foot' },
        applied ? h(React.Fragment, null, h(Badge, { tone: 'signal', icon: 'check' }, 'Applied as ' + p.version), h('span', { className: 'ca-spacer' }), h(Button, { variant: 'ghost', size: 'sm', icon: 'undo', onClick: p.onUndo }, 'Undo'))
          : h(React.Fragment, null, h('span', { className: 'ca-spacer' }), h(Button, { variant: 'ghost', size: 'sm', onClick: p.onDiscard }, 'Discard'), h(Button, { variant: 'primary', size: 'sm', onClick: p.onApply }, 'Apply'))));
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

  var CA = window.CA || (window.CA = {});
  Object.assign(CA, {
    AspectGlyph: AspectGlyph, Attachment: Attachment, Backdrop: Backdrop, Badge: Badge, Banner: Banner, Button: Button, ChatMessage: ChatMessage, Chip: Chip, ClipCard: ClipCard, Composer: Composer, ContextStrip: ContextStrip, EdgeTab: EdgeTab, EditList: EditList, EditResult: EditResult, Field: Field, Icon: Icon, IconButton: IconButton, MetricRow: MetricRow, PanelBar: PanelBar, PlanPreview: PlanPreview, PlusMenu: PlusMenu, Progress: Progress, Scene: Scene, SegmentedControl: SegmentedControl, SettingRow: SettingRow, Slider: Slider, StatusBadge: StatusBadge, TextArea: TextArea, TextField: TextField, Thinking: Thinking, Thumb: Thumb, Timecode: Timecode, Toggle: Toggle, VersionList: VersionList, WorkSteps: WorkSteps,
    ICON_NAMES: Object.keys(ICONS)
  });
})();
