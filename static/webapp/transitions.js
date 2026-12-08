/* Synchronous UI updates with animated before/after visuals and layout changes. */
(() => {
  'use strict';
  const pending = new Map();
  const effects = new Map();
  const owned = new WeakMap();
  const renderedHTML = new WeakMap();
  const ghosts = new Set();
  let snapshotStyle;
  let frame = 0;
  const mode = () => window.NoriMotion?.mode() || 'off';
  const duration = () => mode() === 'calm' ? 150 : mode() === 'flat' ? 280 : 480;
  const excluded = 'script, style, input[type=hidden], input[type=password], #schedule-picker-row, .leaflet-pane, .leaflet-pane *, [data-motion-ghost], [data-motion-ghost] *';
  const rect = node => node.getBoundingClientRect();
  // Perspective changes visual bounds, but must not change our layout measurements.
  const layoutRect = node => ({...rect(node).toJSON(), width:node.offsetWidth, height:node.offsetHeight});
  const onScreen = box => box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;

  function owns(node) {
    for (let parent = node; parent instanceof Element; parent = parent.parentElement) {
      if ((owned.get(parent) || 0) > performance.now()) return true;
    }
    return false;
  }
  function cancel(node) {
    const state = effects.get(node);
    if (!state) return;
    effects.delete(node);
    state.animations.forEach(animation => animation.cancel());
    state.ghost?.remove(); ghosts.delete(state.ghost);
  }
  function play(node, keyframes, state, kind, time = duration(), interrupted = null) {
    if (!node?.animate || !node.isConnected) return;
    const frames = keyframes.map(frame => ({...frame}));
    if (frames.some(frame => frame.transform)) {
      // Keep positioning transforms (notably the toast's horizontal centering).
      window.NoriMotion?.cancel(node);
      const base = getComputedStyle(node).transform;
      if (base !== 'none') for (const frame of frames) if (frame.transform) frame.transform = `${base} ${frame.transform}`;
      if (interrupted) frames[0].transform = interrupted.transform;
    }
    const animation = node.animate(frames, {duration:time, easing:'cubic-bezier(.22,1,.36,1)', fill:'backwards'});
    animation.id = `nori-${kind}`;
    state.animations.push(animation);
    animation.finished.catch(() => {});
    return animation;
  }
  function frozenStyles() {
    if (snapshotStyle) return snapshotStyle;
    let css = '';
    for (const sheet of document.styleSheets) {
      if (sheet.disabled) continue;
      try {
        const rules = [...sheet.cssRules].filter(rule => rule.type !== CSSRule.IMPORT_RULE).map(rule => rule.cssText).join('\n')
          // Root custom properties must apply inside the snapshot's shadow tree.
          .replace(/:root\b/g, ':host')
          // Constructed sheets otherwise resolve relative assets against /app/.
          .replace(/url\(\s*(?:"([^"]*)"|'([^']*)'|([^)]*))\s*\)/gi, (original, double, single, bare) => {
            const url = (double ?? single ?? bare).trim();
            if (!url || url.startsWith('#')) return original;
            try { return `url(${JSON.stringify(new URL(url, sheet.href || document.baseURI).href)})`; }
            catch (_) { return original; }
          });
        css += sheet.media.mediaText ? `@media ${sheet.media.mediaText} {${rules}}` : rules;
      } catch (_) { /* Cross-origin font sheets are optional; fonts inherit. */ }
    }
    css += '\n*, *::before, *::after { animation: none !important; transition: none !important; pointer-events: none !important; caret-color: transparent !important; }';
    snapshotStyle = new CSSStyleSheet();
    snapshotStyle.replaceSync(css);
    return snapshotStyle;
  }
  function snapshot(node, box) {
    // A short-lived visual only: never a second interactive form or live region.
    if (!onScreen(box) || node.closest('dialog') || node.querySelectorAll('*').length > 1800 || !('adoptedStyleSheets' in ShadowRoot.prototype)) return null;
    const clone = node.cloneNode(true);
    clone.querySelectorAll('script, style, iframe, object, video, audio, input[type=hidden], input[type=password], .motion-ripple, [data-effect-decor]').forEach(child => child.remove());
    for (const child of [clone, ...clone.querySelectorAll('*')]) {
      for (const attribute of [...child.attributes]) {
        if (attribute.name === 'name' || attribute.name === 'form' || attribute.name.startsWith('aria-') || attribute.name.startsWith('on')) child.removeAttribute(attribute.name);
      }
      child.removeAttribute('autofocus');
      if (child.matches('a, button, input, textarea, select, [tabindex]')) child.setAttribute('tabindex', '-1');
    }
    const computed = getComputedStyle(node);
    for (const property of ['display', 'padding', 'border', 'borderRadius', 'background', 'color', 'opacity', 'font', 'lineHeight', 'letterSpacing', 'textAlign', 'boxShadow', 'gap', 'flexDirection', 'alignItems', 'justifyContent', 'gridTemplateColumns']) clone.style[property] = computed[property];
    Object.assign(clone.style, {position:'absolute', margin:'0', boxSizing:'border-box', width:`${box.width}px`, height:`${box.height}px`, minWidth:'0', maxWidth:'none', transform:'none', translate:'none', scale:'none'});
    const layer = document.createElement('div');
    layer.dataset.motionGhost = '';
    layer.setAttribute('aria-hidden', 'true');
    layer.inert = true;
    const left = Math.max(0, box.left), top = Math.max(0, box.top);
    Object.assign(layer.style, {left:`${left}px`, top:`${top}px`, width:`${Math.min(box.right, innerWidth) - left}px`, height:`${Math.min(box.bottom, innerHeight) - top}px`});
    clone.style.left = `${box.left - left}px`; clone.style.top = `${box.top - top}px`;
    // Closed shadow DOM keeps visual copies out of document selectors and
    // application observers. IDs are local to this tree, preserving ID styles.
    const shadow = layer.attachShadow({mode:'closed'});
    shadow.adoptedStyleSheets = [frozenStyles()];
    const context = document.createElement('div');
    context.className = document.body.className;
    context.dataset.appearance = document.documentElement.dataset.appearance;
    context.appendChild(clone);
    shadow.appendChild(context);
    return layer;
  }
  function begin(node, kind) {
    if (matchMedia('(max-width: 768px), (prefers-reduced-motion: reduce)').matches) return null;
    if (!(node instanceof HTMLElement) || !node.isConnected || node.matches(excluded) || node.closest('[data-motion-quiet], #workspace-stage') || mode() === 'off' || document.hidden) return null;
    // Short inline counters/labels need an atomic box for CSS transforms. Long
    // prose retains its normal wrapping and uses the outgoing visual's 3D exit.
    if (kind === 'text' && !node.children.length && node.textContent.length < 80 && getComputedStyle(node).display === 'inline') node.dataset.motionInline = '';
    for (const entry of pending.values()) if (entry.node === node || entry.node.contains(node)) {
      if (entry.node === node && ['forward', 'backward'].includes(kind)) entry.kind = kind;
      return entry;
    }
    // A response can arrive while its containing panel is still resizing. Capture
    // that panel's current size and retarget it to the newly rendered content.
    for (const state of effects.values()) {
      const parent = state.layout;
      if (parent !== node && parent.contains(node) && state.animations.some(animation => animation.id === 'nori-resize' && animation.playState === 'running')) return begin(parent, state.kind);
    }
    const before = rect(node);
    const floating = ['absolute', 'fixed'].includes(getComputedStyle(node).position);
    const layout = kind === 'visibility' && !floating && !node.parentElement?.matches('body, main') ? node.parentElement : node;
    if (!layout || (!onScreen(before) && !onScreen(rect(layout)))) return null;
    // Capture the currently displayed dimensions before cancelling an interrupted effect.
    const layoutBefore = layoutRect(layout);
    const previous = effects.get(node);
    const computed = previous ? getComputedStyle(node) : null;
    const interrupted = computed ? {transform:computed.transform, opacity:computed.opacity, transformOrigin:computed.transformOrigin} : null;
    const ghost = kind === 'value' ? null : snapshot(node, before);
    const siblings = kind === 'visibility' && layout !== node ? [...layout.children].filter(child => child !== node && child instanceof HTMLElement && onScreen(rect(child))).map(child => [child, rect(child)]) : [];
    for (const [key, state] of effects) if (node.contains(key) || state.layout === layout) cancel(key);
    for (const [key, entry] of pending) if (node.contains(entry.node)) pending.delete(key);
    const entry = {node, layout, before, layoutBefore, ghost, siblings, kind, interrupted};
    pending.set(node, entry);
    owned.set(node, performance.now() + 1000);
    return entry;
  }
  function flush() {
    frame = 0;
    const entries = [...pending.values()]; pending.clear();
    // Read every final size before installing any animation to avoid measuring an
    // intermediate height from another region in the same update.
    const measurements = entries.filter(entry => entry.node.isConnected).map(entry => ({...entry,
      after:rect(entry.node), layoutAfter:layoutRect(entry.layout),
      moves:entry.siblings.filter(([node]) => node.isConnected).map(([node, before]) => [node, before, rect(node)]),
    }));
    const resized = new Set();
    for (const entry of measurements) {
      const {node, layout, before, after, layoutBefore, layoutAfter, ghost, moves, kind, interrupted} = entry;
      if (mode() === 'off' || document.hidden) continue;
      const state = {animations:[], ghost, layout, kind}; effects.set(node, state);
      // 3D is the shared default for every rendered change, not a panel whitelist.
      const depth = mode() === 'cinematic' && Boolean(window.NoriMotion?.pose);
      const large = node.matches('#workspace-stage, .tab-panel, .fare-box, .panel, #site-nav');
      const compact = kind === 'text' || node.matches('button, .pill, .count-badge, [data-unread-badge]');
      const time = mode() === 'calm' ? 150 : compact || mode() === 'flat' ? 280 : 480;
      const direction = kind === 'backward' ? -1 : 1;
      const pose = window.NoriMotion?.pose;
      // A viewport-relative pivot keeps very tall workspace panels from swinging
      // around a point far below the screen. No persistent perspective ancestor.
      const origin = large ? `50% ${Math.max(0, Math.min(after.height, innerHeight * .45 - after.top))}px` : '50% 50%';
      if (ghost) {
        document.body.appendChild(ghost); ghosts.add(ghost);
        const exit = depth ? [{opacity:1, transform:pose()}, {opacity:0, transform:large
          ? pose(-16 * direction, 0, -100, 0, 7 * direction)
          : pose(0, -4, compact ? -20 : -60, compact ? 22 : -9, 0)}] : [{opacity:1}, {opacity:0}];
        play(ghost, exit, state, 'exit', mode() === 'calm' ? 120 : compact ? 180 : 280);
      }
      if (onScreen(after) && !node.hidden && kind === 'value') {
        const field = [{backgroundColor:'rgba(141, 227, 205, .14)'}, {backgroundColor:getComputedStyle(node).backgroundColor}];
        if (depth && node !== document.activeElement) {
          field[0].transform = pose(0, 0, -16, 6);
          field[1].transform = pose();
        }
        play(node, field, state, 'field', mode() === 'calm' ? 150 : 280, interrupted);
      } else if (onScreen(after) && !node.hidden) {
        // Do not fade a whole ancestor for a small label update or animate a caret.
        const target = node.matches('input, textarea, select') ? node.closest('.location-input') || node : node;
        const opacity = Number(getComputedStyle(target).opacity);
        const entrance = [{opacity:opacity * (ghost ? .15 : .45)}, {opacity}];
        if (depth && !target.matches('input, textarea, select, button[aria-busy="true"], button:disabled') && getComputedStyle(target).display !== 'inline') {
          entrance[0].transform = large ? pose(18 * direction, 0, -100, 0, -8 * direction)
            : pose(0, compact ? 3 : 10, compact ? -22 : -70, compact ? -20 : 10, compact ? 0 : -3);
          entrance[1].transform = pose();
          entrance[0].transformOrigin = interrupted?.transformOrigin || origin;
          entrance[1].transformOrigin = origin;
          if (interrupted) entrance[0].opacity = Number(interrupted.opacity);
        } else if (mode() === 'flat' && !compact && !target.matches('input, textarea, select')) {
          entrance[0].transform = 'translateY(8px)';
          entrance[1].transform = 'translateY(0)';
        }
        play(target, entrance, state, 'replace', time, interrupted);
      }
      if (['cinematic', 'flat'].includes(mode()) && !resized.has(layout) && Math.abs(layoutBefore.height - layoutAfter.height) > 1 && layoutAfter.height > 0) {
        const style = getComputedStyle(layout);
        if (style.position !== 'fixed' && style.display !== 'inline') {
          const extra = style.boxSizing === 'border-box' ? 0 : ['paddingTop', 'paddingBottom', 'borderTopWidth', 'borderBottomWidth'].reduce((sum, key) => sum + (parseFloat(style[key]) || 0), 0);
          play(layout, [{height:`${Math.max(0, layoutBefore.height - extra)}px`, overflow:'clip'}, {height:`${Math.max(0, layoutAfter.height - extra)}px`, overflow:'clip'}], state, 'resize');
          resized.add(layout);
        }
      }
      if (['cinematic', 'flat'].includes(mode()) && node.matches('button, .pill, .count-badge') && Math.abs(before.width - after.width) > 1) {
        play(node, [{width:`${before.width}px`, boxSizing:'border-box', overflow:'clip'}, {width:`${after.width}px`, boxSizing:'border-box', overflow:'clip'}], state, 'width');
      }
      if (['cinematic', 'flat'].includes(mode())) for (const [sibling, old, next] of moves) {
        if (!onScreen(next) || entries.some(other => other.node === sibling || other.node.contains(sibling))) continue;
        const x = old.left - next.left, y = old.top - next.top;
        if (Math.abs(x) + Math.abs(y) > 1) play(sibling, depth
          ? [{translate:`${x}px ${y}px`, transform:pose(0, 0, -18, 3)}, {translate:'0 0', transform:pose()}]
          : [{translate:`${x}px ${y}px`}, {translate:'0 0'}], state, 'reflow');
      }
      if (!state.animations.length) { ghost?.remove(); ghosts.delete(ghost); effects.delete(node); continue; }
      Promise.allSettled(state.animations.map(animation => animation.finished)).then(() => {
        ghost?.remove(); ghosts.delete(ghost);
        if (effects.get(node) === state) effects.delete(node);
      });
    }
  }
  function change(node, apply, kind = 'replace') {
    begin(node, kind);
    try { return apply(); } // DOM, accessibility state, and event binding update now.
    finally {
      window.NoriSound?.change(node, kind);
      if (pending.size && !frame) frame = requestAnimationFrame(flush);
    }
  }
  function html(node, value) {
    const same = renderedHTML.get(node) === value || node.innerHTML === value;
    renderedHTML.set(node, value);
    // Rebuild even equal HTML: existing renderers attach listeners immediately.
    // Comparing the last input also handles entities normalized by the browser.
    if (same) { node.innerHTML = value; return value; }
    return change(node, () => (node.innerHTML = value));
  }
  function text(node, value) {
    if (node.textContent === String(value ?? '')) return value;
    return change(node, () => (node.textContent = value), 'text');
  }
  function hide(node, value) {
    if (node.hidden === Boolean(value)) return value;
    return change(node, () => (node.hidden = value), 'visibility');
  }
  function value(node, next) {
    if (node.value === String(next ?? '')) return next;
    return change(node, () => (node.value = next), 'value');
  }
  function stop() {
    cancelAnimationFrame(frame); frame = 0; pending.clear();
    for (const node of effects.keys()) cancel(node);
    for (const ghost of ghosts) ghost.remove();
    ghosts.clear();
  }
  window.NoriUI = {html, text, hide, value, change, owns};
  new MutationObserver(stop).observe(document.documentElement, {attributes:true, attributeFilter:['data-motion']});
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  window.addEventListener('pagehide', stop);
  window.addEventListener('resize', stop);
  // Entered characters and the caret stop any in-flight field/surface motion.
  document.addEventListener('input', event => {
    for (const node of effects.keys()) if (node === event.target || node.contains(event.target)) cancel(node);
    window.NoriMotion?.cancel(event.target);
  }, true);
  // Visual snapshots must never float over a newly scrolled view or an opened modal.
  window.addEventListener('scroll', () => { for (const ghost of ghosts) ghost.remove(); ghosts.clear(); }, {passive:true, capture:true});
  document.addEventListener('toggle', event => { if (event.target instanceof HTMLDialogElement && event.target.open) stop(); }, true);
})();
