/* Event-driven light, artwork parallax, and finite highlights. No idle loop. */
(() => {
  'use strict';
  const root = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const contrast = matchMedia('(forced-colors: active)');
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  const surfaces = '.service-card, .wallet-card, .home-booking-card, .fare-box';
  const glows = new WeakMap();
  const highlights = new Map();
  let active = null, pointer = null, frame = 0;
  const enabled = () => root.dataset.motion === 'cinematic' && !reduced.matches && !contrast.matches && !document.hidden;
  const visible = node => {
    if (!node?.isConnected || node.closest('[hidden], [inert], [data-motion-ghost]')) return false;
    const box = node.getBoundingClientRect();
    const hasSize = node instanceof SVGElement ? Math.max(box.width, box.height) > 0 : box.width > 0 && box.height > 0;
    return hasSize && box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;
  };
  function surface(node) {
    if (!(node instanceof Element) || node.closest('[inert], [data-motion-ghost], :disabled, [aria-disabled=true]')) return null;
    return node.closest(surfaces);
  }
  function resetPointer() {
    cancelAnimationFrame(frame); frame = 0; pointer = null;
    if (!active) return;
    delete active.dataset.lightActive;
    for (const property of ['--light-x', '--light-y', '--art-x', '--art-y']) active.style.removeProperty(property);
    active = null;
  }
  function light(node, x, y, parallax = false) {
    if (!enabled() || !visible(node)) { resetPointer(); return; }
    if (node !== active) { resetPointer(); active = node; }
    if (!glows.get(node)?.isConnected) {
      const glow = document.createElement('span');
      glow.className = 'surface-glow'; glow.dataset.effectDecor = '';
      glow.setAttribute('aria-hidden', 'true'); node.append(glow); glows.set(node, glow);
    }
    node.dataset.lightActive = '';
    node.style.setProperty('--light-x', `${x * 100}%`);
    node.style.setProperty('--light-y', `${y * 100}%`);
    node.style.setProperty('--art-x', `${parallax ? (x - .5) * 10 : 0}px`);
    node.style.setProperty('--art-y', `${parallax ? (y - .5) * 6 : 0}px`);
  }
  document.addEventListener('pointermove', event => {
    if (!enabled() || !fine.matches || event.pointerType !== 'mouse' || event.buttons) { resetPointer(); return; }
    const node = surface(event.target);
    if (!node) { resetPointer(); return; }
    pointer = {node, x:event.clientX, y:event.clientY};
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const next = pointer;
      if (!next) return;
      const box = next.node.getBoundingClientRect();
      light(next.node, Math.max(0, Math.min(1, (next.x - box.left) / box.width)),
        Math.max(0, Math.min(1, (next.y - box.top) / box.height)), true);
    });
  }, {passive:true});
  document.addEventListener('pointerout', event => { if (!event.relatedTarget || (active && !active.contains(event.relatedTarget))) resetPointer(); }, {passive:true});
  document.addEventListener('pointerdown', resetPointer, {capture:true, passive:true});
  document.addEventListener('focusin', event => {
    const node = surface(event.target);
    if (node) light(node, .5, .4); else resetPointer();
  });
  document.addEventListener('focusout', event => { if (active && !active.contains(event.relatedTarget)) resetPointer(); });
  window.addEventListener('scroll', resetPointer, {capture:true, passive:true});
  window.addEventListener('resize', resetPointer, {passive:true});

  function cancel(lane) {
    const effect = highlights.get(lane);
    if (!effect) return;
    highlights.delete(lane); effect.animation.cancel(); effect.node.remove();
  }
  function highlight(node, frames, duration, lane) {
    cancel(lane);
    if (!node.animate) { node.remove(); return; }
    const animation = node.animate(frames, {duration, easing:'cubic-bezier(.22,1,.36,1)'});
    animation.id = `nori-${lane}-light`;
    const effect = {node, animation}; highlights.set(lane, effect);
    const cleanup = () => {
      node.remove();
      if (highlights.get(lane) === effect) highlights.delete(lane);
    };
    animation.finished.then(cleanup, cleanup);
  }
  function decoration(parent, className) {
    const node = document.createElement('span');
    node.className = className; node.dataset.effectDecor = '';
    node.setAttribute('aria-hidden', 'true'); parent.append(node);
    return node;
  }
  // Native radio changes cover mouse, touch, and arrow-key selection equally.
  document.addEventListener('change', event => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.matches('.vehicle-option input[name=ride_choice]') || !input.checked) return;
    cancel('vehicle');
    const tile = input.nextElementSibling;
    if (!enabled() || !visible(tile)) return;
    highlight(decoration(tile, 'vehicle-halo'), [
      {opacity:0, transform:'scale(.82)'},
      {opacity:.85, offset:.28},
      {opacity:0, transform:'scale(1)'},
    ], 800, 'vehicle');
  });
  function scene(element, kind) {
    if (element?.id === 'trip-content') cancel('journey');
    if (!enabled() || !visible(element)) return;
    if (kind === 'fare') {
      const card = element.matches('.fare-box') ? element : element.querySelector('.fare-box');
      if (!card) return;
      highlight(decoration(card, 'fare-glow'), [{opacity:0}, {opacity:.8, offset:.25}, {opacity:0}], 950, 'fare');
    } else if (element.id === 'trip-content' && ['launch', 'milestone', 'complete'].includes(kind)) {
      const title = element.querySelector('.trip-title');
      if (!visible(title)) return;
      const flare = decoration(title, `journey-flare${kind === 'complete' ? ' journey-finish' : ''}`);
      highlight(flare, [
        {opacity:0, transform:'scaleX(.12)'},
        {opacity:.9, offset:.3},
        {opacity:0, transform:'scaleX(1)'},
      ], 1100, 'journey');
    }
  }
  function route(path) {
    cancel('route');
    if (!enabled() || !visible(path) || !path.getTotalLength) return;
    const length = path.getTotalLength();
    if (!Number.isFinite(length) || length < 2) return;
    const glint = path.cloneNode(false);
    glint.removeAttribute('id'); glint.setAttribute('class', 'route-glint');
    glint.dataset.effectDecor = ''; glint.setAttribute('aria-hidden', 'true');
    glint.setAttribute('stroke', '#d3fff0'); glint.setAttribute('stroke-width', '2');
    glint.setAttribute('stroke-dasharray', `${length * .2} ${length * 1.8}`);
    glint.setAttribute('pointer-events', 'none'); path.after(glint);
    highlight(glint, [{strokeDashoffset:length * .2, opacity:0},
      {opacity:.95, offset:.2}, {strokeDashoffset:-length, opacity:0}], 1100, 'route');
  }
  function stop() {
    resetPointer();
    for (const lane of highlights.keys()) cancel(lane);
  }
  // Do not leave light attached to a hidden tab or a dismissed trip card.
  document.addEventListener('click', event => {
    if (event.target instanceof Element && event.target.closest('[data-tab], #close-trip')) stop();
  });
  new MutationObserver(stop).observe(root, {attributes:true, attributeFilter:['data-motion', 'data-appearance']});
  reduced.addEventListener('change', stop); contrast.addEventListener('change', stop); fine.addEventListener('change', resetPointer);
  document.addEventListener('visibilitychange', stop);
  window.addEventListener('blur', resetPointer);
  window.addEventListener('pagehide', stop);
  window.addEventListener('beforeprint', stop);
  window.NoriEffects = {scene, route, clearRoute:() => cancel('route')};
})();
