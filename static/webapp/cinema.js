/* Finite, interruptible motion. Application state and native controls stay immediate. */
(() => {
  'use strict';
  const root = document.documentElement;
  const preference = matchMedia('(prefers-reduced-motion: reduce)');
  const running = new Set();
  const active = new WeakMap();
  const ripples = new Set();
  const modes = ['cinematic', 'flat'];
  let switchingFrame = 0;
  let heldPress = null;
  const releasedPresses = new WeakMap();
  const nativeDisclosures = CSS.supports('interpolate-size', 'allow-keywords') && CSS.supports('selector(::details-content)');
  const nativeDialogs = CSS.supports('transition-behavior', 'allow-discrete');
  let chosen = 'cinematic';
  try { const saved = localStorage.getItem('nori-motion'); if (modes.includes(saved)) chosen = saved; } catch (_) { /* Storage is optional. */ }
  const motion = () => preference.matches ? 'off' : chosen;
  const pose = (x = 0, y = 0, z = 0, rx = 0, ry = 0) =>
    `perspective(1200px) translate3d(${x}px, ${y}px, ${z}px) rotateX(${rx}deg) rotateY(${ry}deg)`;
  const rest = {opacity:1, transform:pose()};
  const frames = {
    arrival: [{opacity:0, transform:pose(0, 14, -55, 5, -2)},
      {opacity:1, transform:pose(0, -1, 3, -.25), offset:.78}, rest],
    surface: [{opacity:0, transform:pose(0, 18, -65, 4, -4)},
      {opacity:1, transform:pose(0, -1, 4, -.25, .25), offset:.78}, rest],
    navigate: [{opacity:.2, transform:pose(24, 0, -110, 0, -7)}, rest],
    history: [{opacity:.2, transform:pose(24, 0, -110, 0, -7)}, rest],
    wallet: [{opacity:.2, transform:pose(0, 16, -100, 7, -4)}, rest],
    fare: [{opacity:0, transform:pose(0, 18, -90, 10)}, rest],
    coupon: [{opacity:.6, transform:pose(0, 0, -45, 0, -12)}, {opacity:1, transform:pose(0, 0, 5, 0, 2), offset:.7}, rest],
    launch: [{opacity:.2, transform:pose(0, 20, -100, 8)}, rest],
    milestone: [{opacity:.3, transform:pose(-18, 0, -65, 0, 8)}, rest],
    complete: [{opacity:.2, transform:pose(0, 12, -100, 6, -6)}, rest],
    dialog: [{opacity:0, transform:pose(0, 24, -140, 12)}, rest],
    notice: [{opacity:0, transform:pose(0, -8, -35, -6)}, rest],
    error: [{opacity:.65, transform:pose(0, 0, -12, 0, -6)}, {opacity:1, transform:pose(0, 0, -6, 0, 3), offset:.55}, rest],
    content: [{opacity:.4, transform:pose(0, 8, -35, 5)}, rest],
    select: [{transform:pose(0, 0, -26, 12, -6)}, {transform:pose(0, 0, 3, -2, 1), offset:.7}, {transform:pose()}],
  };
  function flatFrames(keyframes, kind) {
    if (kind === 'ripple') return keyframes.map(({scale, opacity}) => ({scale, opacity}));
    if (kind === 'press') return [{scale:'1'}, {scale:'.975'}];
    if (kind === 'release' || kind === 'select') return [{scale:'.975'}, {scale:'1'}];
    if (kind === 'indicator' || kind === 'error') return [{opacity:.6}, {opacity:1}];
    return [{opacity:.35, transform:`translateY(${kind === 'notice' ? -6 : 8}px)`}, {opacity:1, transform:'translateY(0)'}];
  }
  function visible(element) {
    if (!element?.isConnected || !element.getClientRects().length) return false;
    const bounds = element.getBoundingClientRect();
    return bounds.bottom > 0 && bounds.top < innerHeight && bounds.right > 0 && bounds.left < innerWidth;
  }
  function animate(element, keyframes, delay = 0, duration = 480, kind = 'scene', hold = false) {
    if (matchMedia('(max-width: 768px)').matches && ['arrival', 'surface', 'navigate'].includes(kind)) return null;
    if (!element?.animate || motion() === 'off' || document.hidden || !visible(element)) return null;
    const previous = active.get(element);
    const nextFrames = motion() === 'calm' ? [{opacity:.65}, {opacity:1}]
      : motion() === 'flat' ? flatFrames(keyframes, kind) : keyframes.map(frame => ({...frame}));
    const current = previous ? getComputedStyle(element) : null;
    const interrupted = current ? {opacity:current.opacity, transform:current.transform, scale:current.scale} : null;
    cancel(element);
    // Keep existing placement transforms, such as the toast's horizontal centering.
    if (nextFrames.some(frame => frame.transform)) {
      const base = getComputedStyle(element).transform;
      if (base !== 'none') for (const frame of nextFrames) if (frame.transform) frame.transform = `${base} ${frame.transform}`;
    }
    if (previous) {
      // Continue from the current visual position when someone clicks quickly.
      for (const property of ['opacity', 'transform', 'scale']) {
        if (property in nextFrames[0]) nextFrames[0][property] = interrupted[property];
      }
    }
    const animation = element.animate(nextFrames, {
      duration:motion() === 'calm' ? 150 : motion() === 'flat' ? Math.min(duration, 300) : duration,
      delay:motion() === 'calm' ? 0 : motion() === 'flat' ? Math.min(delay, 60) : delay,
      easing:'cubic-bezier(.22,1,.36,1)', fill:hold ? 'both' : 'backwards',
    });
    animation.id = `nori-${kind}`;
    active.set(element, animation);
    running.add(animation);
    const cleanup = () => {
      running.delete(animation);
      if (active.get(element) === animation) active.delete(element);
    };
    // A held control stays at its pressed pose until release, cancel, or blur.
    animation.finished.then(() => { if (!hold) cleanup(); }, cleanup);
    return animation;
  }
  function scene(element, kind = 'arrival') {
    window.NoriSound?.scene(element, kind);
    window.NoriEffects?.scene(element, kind);
    if (!element || motion() === 'off') return;
    element.dataset.motionScene = kind;
    if (window.NoriUI?.owns(element)) return;
    animate(element, frames[kind] || frames.navigate, 0, kind === 'coupon' ? 520 : 480, kind);
  }
  function cancel(element) {
    const animation = active.get(element);
    if (!animation) return;
    animation.cancel(); active.delete(element); running.delete(animation);
  }
  function stop() {
    clearPress();
    for (const animation of running) animation.cancel();
    running.clear();
    for (const ripple of ripples) ripple.remove();
    ripples.clear();
  }
  function sync() {
    // Cancel CSS as well as JS effects, so a change to 2D cannot inherit a
    // half-finished perspective transform. The chosen icon style is independent
    // of the device's reduced-motion override.
    root.dataset.appearanceSwitching = '';
    root.dataset.motion = motion();
    root.dataset.appearance = chosen === 'cinematic' ? '3d' : '2d';
    stop();
    cancelAnimationFrame(switchingFrame);
    switchingFrame = requestAnimationFrame(() => {
      // Flush the settled style before restoring transitions.
      getComputedStyle(root).color;
      delete root.dataset.appearanceSwitching;
      switchingFrame = 0;
    });
    const control = document.getElementById('motion-mode');
    if (control) {
      control.disabled = false;
      control.value = chosen;
      control.title = preference.matches ? 'Your device reduces motion. You can still choose 3D or 2D icons.'
        : '3D: dimensional icons and motion. 2D: flat icons and smooth motion.';
    }
  }
  window.NoriMotion = {scene, mode:motion, pose, cancel};
  sync();
  document.getElementById('motion-mode')?.addEventListener('change', event => {
    if (!modes.includes(event.target.value)) return;
    chosen = event.target.value;
    try { localStorage.setItem('nori-motion', chosen); } catch (_) { /* Keep session preference. */ }
    sync();
    scene(document.querySelector('.page-heading, .hero-copy, .coupon-hero'), 'arrival');
  });
  preference.addEventListener('change', sync);
  window.addEventListener('storage', event => {
    if (event.key !== 'nori-motion' && event.key !== null) return;
    chosen = modes.includes(event.newValue) ? event.newValue : 'cinematic';
    sync();
  });
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    try { const saved = localStorage.getItem('nori-motion'); chosen = modes.includes(saved) ? saved : 'cinematic'; } catch (_) {}
    sync();
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  window.addEventListener('pagehide', stop);

  // Progressive entrances never leave content hidden in the underlying DOM.
  document.querySelectorAll('.hero-copy, .home-map-shell, .page-heading, .coupon-hero, .support-hero, .auth-card, .team-welcome').forEach((el, i) => animate(el, frames.arrival, Math.min(i * 45, 135), 520, 'arrival'));
  document.querySelectorAll('.receipt-document, .support-title, .ticket-original, .campaign-create').forEach(el => scene(el, 'navigate'));
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(entries => {
      let order = 0;
      for (const entry of entries) if (entry.isIntersecting) {
        observer.unobserve(entry.target);
        const entrance = entry.target.matches('.service-card, .help-card, .coupon-card, .ticket-card') ? frames.surface : frames.arrival;
        if (!window.NoriUI?.owns(entry.target)) animate(entry.target, entrance, Math.min(order++ * 45, 135), 520, 'arrival');
      }
    }, {threshold:.08});
    const surfaces = '.panel, .metric, .stat-card, .service-card, .coupon-card, .help-card, .ticket-card, .thread-entry, .ops-notice, .driver-banner, .journey-steps li';
    document.querySelectorAll(surfaces).forEach(el => { if (!el.parentElement.closest(surfaces)) observer.observe(el); });
  }

  const nav = document.querySelector('.workspace-nav');
  if (nav) {
    const indicator = document.createElement('span');
    indicator.className = 'workspace-indicator'; indicator.setAttribute('aria-hidden', 'true');
    nav.prepend(indicator);
    let previousButton;
    const positionIndicator = () => {
      const button = nav.querySelector('.nav-item.active');
      if (!button) return;
      const initial = !nav.dataset.motionIndicator;
      if (initial) nav.dataset.motionIndicator = 'initial';
      for (const [key, value] of Object.entries({x:button.offsetLeft, y:button.offsetTop, width:button.offsetWidth, height:button.offsetHeight})) nav.style.setProperty(`--nav-${key}`, `${value}px`);
      if (initial) {
        requestAnimationFrame(() => { nav.dataset.motionIndicator = 'ready'; });
      } else if (previousButton !== button) {
        animate(indicator, [{transform:pose(0, 0, -26, 10, -6)}, {transform:pose()}], 0, 420, 'indicator');
      }
      previousButton = button;
    };
    positionIndicator();
    new MutationObserver(positionIndicator).observe(nav, {subtree:true, attributes:true, attributeFilter:['aria-pressed']});
    if ('ResizeObserver' in window) new ResizeObserver(positionIndicator).observe(nav);
    else window.addEventListener('resize', positionIndicator);
  }

  // Delegate to the document so API-rendered controls get the same tactile
  // response. Native clicks, form submissions, scrolling, and focus stay intact.
  const controls = 'button, a[href], summary, select, input[type=button], input[type=submit], input[type=reset], input[type=checkbox], input[type=radio], [role=button], [role=tab], [role=option]';
  function pressTarget(node) {
    if (!(node instanceof Element) || node.closest('[inert], .leaflet-pane, [contenteditable]:not([contenteditable=false]), [data-motion-ghost]')) return null;
    const label = node.closest('label');
    let control = node.closest(controls);
    if (!control && label?.control?.matches('input[type=checkbox], input[type=radio]')) control = label.control;
    if (!control || control.matches(':disabled, [aria-disabled=true], [aria-busy=true]') || control.closest('[aria-disabled=true]')) return null;
    if (control.matches('input[type=checkbox], input[type=radio]')) {
      const tile = control.closest('label') || control.labels?.[0];
      return tile?.querySelector('span') || tile || control;
    }
    return control;
  }
  function clearPress() {
    if (!heldPress) return;
    const {target} = heldPress;
    heldPress = null;
    delete target.dataset.floatingPress;
    cancel(target);
  }
  function beginPress(target, event) {
    clearPress();
    if (!target || !['cinematic', 'flat'].includes(motion())) return;
    const box = target.getBoundingClientRect();
    const pointer = event instanceof PointerEvent;
    const x = pointer ? Math.max(-1, Math.min(1, (event.clientX - box.left) / Math.max(1, box.width) * 2 - 1)) : 0;
    const y = pointer ? Math.max(-1, Math.min(1, (event.clientY - box.top) / Math.max(1, box.height) * 2 - 1)) : 0;
    heldPress = {target, pointerId:pointer ? event.pointerId : null, key:pointer ? null : event.key,
      x:event.clientX, y:event.clientY};
    target.dataset.floatingPress = '';
    animate(target, [{transform:pose(), scale:'1'},
      {transform:pose(0, 1, -12, -3 - y * 2.5, x * 3), scale:'.985'}], 0, 120, 'press', true);
  }
  function releasePress(rebound = true) {
    if (!heldPress) return;
    const {target} = heldPress;
    heldPress = null;
    delete target.dataset.floatingPress;
    releasedPresses.set(target, performance.now());
    // animate() samples the current pose before cancelling the held effect.
    animate(target, rebound ? [
      {transform:pose(0, 1, -12, -3), scale:'.985'},
      {transform:pose(0, -2.5, 6, 1.5, -1), scale:'1.006', offset:.46},
      {transform:pose(), scale:'1'},
    ] : [{transform:pose(0, 1, -12, -3), scale:'.985'}, {transform:pose(), scale:'1'}],
    0, rebound ? 360 : 160, 'release');
    // A removed or newly disabled element must not retain its held animation.
    if (active.get(target)?.id === 'nori-press') cancel(target);
  }
  document.addEventListener('pointerdown', event => {
    if (event.button !== 0 || !event.isPrimary) return;
    beginPress(pressTarget(event.target), event);
  }, {capture:true, passive:true});
  document.addEventListener('pointerup', event => {
    if (heldPress?.pointerId === event.pointerId) releasePress(pressTarget(event.target) === heldPress.target);
  }, {capture:true, passive:true});
  document.addEventListener('pointercancel', event => {
    if (heldPress?.pointerId === event.pointerId) clearPress();
  }, {capture:true, passive:true});
  document.addEventListener('pointermove', event => {
    // Once a gesture becomes a drag/scroll, drop the held pose immediately.
    if (heldPress?.pointerId === event.pointerId && Math.hypot(event.clientX - heldPress.x, event.clientY - heldPress.y) > 12) clearPress();
  }, {capture:true, passive:true});
  document.addEventListener('keydown', event => {
    if (event.repeat || !['Enter', ' '].includes(event.key)) return;
    if (event.target instanceof Element && event.target.matches('input:not([type=button]):not([type=submit]):not([type=reset]):not([type=checkbox]):not([type=radio]), textarea, select')) return;
    const target = pressTarget(event.target);
    if (event.key === ' ' && target?.matches('a[href]:not([role=button])')) return;
    beginPress(target, event);
  }, true);
  document.addEventListener('keyup', event => { if (heldPress?.key === event.key) releasePress(); }, true);
  document.addEventListener('focusout', event => {
    if (heldPress?.key && pressTarget(event.target) === heldPress.target) clearPress();
  }, true);
  window.addEventListener('blur', clearPress);
  window.addEventListener('scroll', clearPress, {capture:true, passive:true});
  document.addEventListener('click', event => {
    const button = pressTarget(event.target);
    if (!button) return;
    if (heldPress?.target === button) releasePress();
    else if (performance.now() - (releasedPresses.get(button) ?? -Infinity) > 80) {
      // Assistive technology and programmatic/native keyboard clicks may have
      // no pointer sequence. They still receive one complete press and rebound.
      animate(button, [{transform:pose(0, 1, -12, -3, 2), scale:'.985'},
        {transform:pose(0, -2.5, 6, 1.5, -1), scale:'1.006', offset:.46},
        {transform:pose(), scale:'1'}], 0, 360, 'press');
      releasedPresses.set(button, performance.now());
    }
    if (motion() !== 'cinematic' || !button.matches('.button, .icon-button, .quick-actions-trigger, .journey-shortcuts button, .topup-presets button')) return;
    for (const old of button.querySelectorAll('.motion-ripple')) { active.get(old)?.cancel(); old.remove(); ripples.delete(old); }
    const box = button.getBoundingClientRect();
    const size = Math.max(box.width, box.height) * 2;
    const ripple = document.createElement('span');
    ripple.className = 'motion-ripple'; ripple.setAttribute('aria-hidden', 'true');
    ripple.style.setProperty('--ripple-size', `${size}px`);
    ripple.style.setProperty('--ripple-x', `${(event.detail ? event.clientX - box.left : box.width / 2) - size / 2}px`);
    ripple.style.setProperty('--ripple-y', `${(event.detail ? event.clientY - box.top : box.height / 2) - size / 2}px`);
    button.appendChild(ripple); ripples.add(ripple);
    const effect = animate(ripple, [{scale:'.05', opacity:.16, transform:pose(0, 0, -30, 35)}, {scale:'1', opacity:0, transform:pose()}], 0, 480, 'ripple');
    const cleanup = () => { ripple.remove(); ripples.delete(ripple); };
    if (effect) effect.finished.then(cleanup, cleanup); else cleanup();
  }, true);
  document.addEventListener('change', event => {
    const input = event.target;
    if (input.id === 'motion-mode') return;
    if (input instanceof HTMLSelectElement) {
      if (heldPress?.target === input) clearPress();
      scene(input, 'select'); return;
    }
    if (!(input instanceof HTMLInputElement) || !['radio', 'checkbox'].includes(input.type)) return;
    const label = input.closest('.vehicle-option, .preference-option, .gateway-options label, .rating-tags label, .star-rating label');
    const target = label?.querySelector('span') || label || input;
    // Keep the release on the tile and lift its artwork/content independently.
    const detail = target.querySelector('.vehicle-art, .ui-icon, strong');
    if (active.get(target)?.id === 'nori-release' || active.get(target)?.id === 'nori-press') {
      if (detail) scene(detail, 'select');
    } else scene(target, 'select');
  });
  document.addEventListener('toggle', event => {
    if (event.target instanceof HTMLDetailsElement && event.target.open && !nativeDisclosures) scene(event.target.querySelector('form, fieldset, div, p'), 'content');
  }, true);
  document.addEventListener('invalid', event => scene(event.target, 'error'), true);

  // Watch meaningful UI regions, excluding typing and map/GPS updates. Equal
  // polling responses never replay an entrance or disturb the user's focus.
  const regions = '#history-list, #wallet-transactions, #saved-places-list, #booking-saved-places-list, #notifications-list, #stats-content, #earnings-content, #payouts-content, #offers-list, #recent-trips, #booking-stops-list, #driver-documents-list, #stop-search-results, #quick-actions-results, #trip-chat-log, #wallet-balance, #availability-badge, #readiness-count, #booking-step, .places-dropdown';
  const signatures = new WeakMap();
  const messages = new WeakSet();
  const pending = new Set();
  let contentFrame = 0;
  const signature = node => node.textContent.trim();
  document.querySelectorAll(regions).forEach(node => signatures.set(node, signature(node)));
  function updateContent() {
    contentFrame = 0;
    for (const node of pending) {
      const value = signature(node);
      if (signatures.get(node) === value) continue;
      signatures.set(node, value);
      let children = [...node.children];
      if (node.id === 'trip-chat-log') children = children.filter(child => {
        if (messages.has(child)) return false;
        messages.add(child); return true;
      });
      if (!visible(node) || motion() === 'off' || window.NoriUI?.owns(node)) continue;
      node.dataset.motionScene = 'content';
      const targets = node.children.length ? children : [node];
      targets.filter(child => !child.hidden).slice(0, 6).forEach((child, index) => animate(child, frames.content, Math.min(index * 35, 140), 320, 'content'));
    }
    pending.clear();
  }
  const main = document.getElementById('main');
  if (main) new MutationObserver(records => {
    for (const record of records) {
      const node = record.target instanceof Element ? record.target : record.target.parentElement;
      if (!node) continue;
      if (record.type === 'attributes') {
        if (record.attributeName === 'open' && node instanceof HTMLDialogElement && node.open && motion() !== 'off') {
          node.dataset.motionScene = 'dialog';
          if (!nativeDialogs) scene(node, 'dialog');
        }
        if (record.attributeName === 'hidden' && !node.hidden && !node.matches('.tab-panel, #quote-result, #trip-panel, #journey-progress, #toast')) scene(node, 'content');
        continue;
      }
      const region = node.closest(regions);
      if (region) pending.add(region);
    }
    if (pending.size && !contentFrame) contentFrame = requestAnimationFrame(updateContent);
  }).observe(main, {subtree:true, childList:true, characterData:true, attributes:true, attributeFilter:['hidden', 'open']});

  const menu = document.getElementById('site-nav');
  if (menu) new MutationObserver(() => {
    if (menu.classList.contains('open')) scene(menu, 'notice');
  }).observe(menu, {attributes:true, attributeFilter:['class']});
  const connection = document.getElementById('connectivity-banner');
  if (connection) new MutationObserver(() => {
    if (!connection.hidden) scene(connection, 'notice');
  }).observe(connection, {attributes:true, attributeFilter:['hidden']});
  document.querySelectorAll('details:has(.errorlist)').forEach(details => { details.open = true; });
})();
