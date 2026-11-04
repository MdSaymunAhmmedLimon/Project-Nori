/* A map-anchored sheet. Native scrolling, focus, and desktop flow stay intact. */
(() => {
  'use strict';
  const layout = document.querySelector('[data-booking-layout]');
  if (!layout) return;
  const mobile = matchMedia('(max-width: 700px)');
  const handle = document.getElementById('booking-sheet-toggle');
  const content = document.getElementById('ride-sheet-content');
  const controls = layout.querySelector('.ride-controls');
  let open = true, start = null, touchPointer = null, movement = null;
  function expand(value = true, animated = true) {
    open = value;
    const expanded = !mobile.matches || open;
    const changing = layout.dataset.sheet !== (expanded ? 'open' : 'peek');
    const before = changing && mobile.matches && animated && document.documentElement.dataset.motion !== 'off' ? controls.getBoundingClientRect() : null;
    movement?.cancel(); movement = null;
    if (!expanded && content.contains(document.activeElement)) handle.focus({preventScroll:true});
    layout.dataset.sheet = expanded ? 'open' : 'peek';
    content.hidden = !expanded;
    handle.setAttribute('aria-expanded', String(expanded));
    document.getElementById('booking-sheet-action').textContent = expanded ? 'Show map' : 'Show booking';
    if (before && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      movement = controls.animate([
        {top:`${before.top - layout.getBoundingClientRect().top}px`, height:`${before.height}px`},
        {top:`${controls.offsetTop}px`, height:`${controls.offsetHeight}px`}
      ], {duration:document.documentElement.dataset.motion === 'calm' ? 120 : 240, easing:'cubic-bezier(.22,1,.36,1)'});
      movement.finished.catch(() => {});
    }
  }
  handle.addEventListener('click', event => {
    if (event.pointerId === touchPointer || event.pointerType === 'touch' || event.pointerType === 'pen') {
      touchPointer = null; return;
    }
    expand(!open);
  });
  handle.addEventListener('pointerdown', event => {
    touchPointer = null;
    if (event.pointerType === 'mouse' || !event.isPrimary) return;
    start = event.clientY;
    handle.setPointerCapture(event.pointerId);
  });
  handle.addEventListener('pointerup', event => {
    if (start === null) return;
    const distance = event.clientY - start; start = null;
    // Handle both touch taps and swipes here. Browsers can omit a click after
    // a drag; an optional compatibility click must not toggle the sheet twice.
    touchPointer = event.pointerId;
    expand(Math.abs(distance) >= 24 ? distance < 0 : !open);
  });
  handle.addEventListener('pointercancel', () => { start = null; });
  mobile.addEventListener('change', () => expand(true, false));
  new MutationObserver(() => { movement?.cancel(); }).observe(document.documentElement, {attributes:true, attributeFilter:['data-motion']});
  window.addEventListener('pagehide', () => movement?.cancel());
  document.addEventListener('click', event => {
    if (!(event.target instanceof Element)) return;
    if (event.target.closest('[data-pick]')) expand(false);
    else if (event.target.closest('[data-shortcut], [data-tab=ride], [data-recent-ride], [data-history], #close-trip')) expand(true);
  });
  function reveal(element) {
    if (!mobile.matches || !content.contains(element)) return false;
    expand(true, false);
    content.scrollTop += element.getBoundingClientRect().top - content.getBoundingClientRect().top - 16;
    layout.scrollIntoView({block:'start', behavior:'instant'});
    return true;
  }
  window.NoriBookingSheet = {expand, reveal};
  expand();
})();
