/* Shared navigation, connection feedback, and bounded same-origin requests. */
(() => {
  'use strict';
  const ui = window.NoriUI;
  const toggle = document.getElementById('nav-toggle');
  const nav = document.getElementById('site-nav');
  const theme = document.getElementById('theme-mode');
  theme.value = document.documentElement.dataset.theme;
  theme.addEventListener('change', () => {
    document.documentElement.dataset.theme = theme.value;
    document.querySelector('meta[name="theme-color"]').content = theme.value === 'light' ? '#f4f7f6' : '#0b131a';
    try { localStorage.setItem('nori-theme', theme.value); } catch (_) {}
  });
  // Keep the existing preference handlers and stored values. A binary control
  // on narrow screens avoids opening a system picker for two choices.
  const compactHeader = matchMedia('(max-width: 760px)');
  for (const select of [theme, document.getElementById('motion-mode')]) {
    if (!select) continue;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'preference-toggle';
    const sync = () => {
      const selected = select.selectedOptions[0];
      button.textContent = selected.text;
      button.setAttribute('aria-label', select.getAttribute('aria-label') + ': ' + selected.text + '. Switch to ' + select.options[1 - select.selectedIndex].text);
      button.disabled = select.disabled;
      select.hidden = compactHeader.matches;
      button.hidden = !compactHeader.matches;
    };
    select.after(button);
    button.addEventListener('click', () => {
      select.selectedIndex = 1 - select.selectedIndex;
      select.dispatchEvent(new Event('change', {bubbles: true}));
    });
    select.addEventListener('change', sync);
    compactHeader.addEventListener('change', sync);
    new MutationObserver(sync).observe(select, {attributes: true, attributeFilter: ['disabled']});
    sync();
  }
  const operationsNav = document.querySelector('.ops-nav');
  function positionOperationsNav() {
    const active = operationsNav?.querySelector('[aria-current="page"]');
    if (active && operationsNav.scrollWidth > operationsNav.clientWidth) {
      operationsNav.scrollTo({left:active.offsetLeft - (operationsNav.clientWidth - active.offsetWidth) / 2, behavior:'instant'});
    }
  }
  positionOperationsNav();
  matchMedia('(max-width: 760px)').addEventListener('change', positionOperationsNav);
  // Native POST forms keep the submitter's name/value in the request. Disabling
  // that button before navigation would silently drop staff action choices.
  const submitting = new Map();
  document.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement) || form.method.toLowerCase() !== 'post' || form.target === '_blank') return;
    if (submitting.has(form)) { event.preventDefault(); return; }
    const button = event.submitter;
    submitting.set(form, button ? {button, busy:button.getAttribute('aria-busy'), disabled:button.getAttribute('aria-disabled')} : {});
    form.dataset.submitting = 'true';
    button?.setAttribute('aria-busy', 'true');
    button?.setAttribute('aria-disabled', 'true');
  });
  window.addEventListener('pageshow', () => {
    for (const [form, {button, busy, disabled}] of submitting) {
      delete form.dataset.submitting;
      if (button) {
        for (const [name, value] of [['aria-busy', busy], ['aria-disabled', disabled]]) {
          if (value === null) button.removeAttribute(name); else button.setAttribute(name, value);
        }
      }
    }
    submitting.clear();
  });
  function closeNavigation() {
    nav?.classList.remove('open');
    toggle?.setAttribute('aria-expanded', 'false');
  }
  toggle?.addEventListener('click', () => {
    const open = nav.classList.toggle('open');
    toggle.setAttribute('aria-expanded', String(open));
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && nav?.classList.contains('open')) {
      closeNavigation(); toggle.focus();
    }
  });
  document.addEventListener('click', event => {
    if (!nav?.contains(event.target) && !toggle?.contains(event.target)) closeNavigation();
  });

  document.addEventListener('focusin', event => {
    if (!nav?.contains(event.target) && event.target !== toggle) closeNavigation();
  });
  matchMedia('(min-width: 1101px)').addEventListener('change', closeNavigation);
  if (nav) {
    const active = [...nav.querySelectorAll('a')].find(link => {
      const path = new URL(link.href).pathname;
      return path === location.pathname || (path !== '/' && location.pathname.startsWith(path));
    });
    active?.setAttribute('aria-current', 'page');
  }

  let connectionTimer;
  function connectionChanged() {
    const offline = !navigator.onLine;
    const banner = document.getElementById('connectivity-banner');
    const message = document.getElementById('connectivity-message');
    document.documentElement.dataset.connectivity = offline ? 'offline' : 'online';
    clearTimeout(connectionTimer);
    if (!banner || !message) return;
    ui.hide(banner, false);
    ui.text(message, offline
      ? "You're offline. Live trip details may be out of date. Reconnect before booking or paying."
      : "You're back online. Check your trip status before trying again.");
    if (!offline) connectionTimer = setTimeout(() => { ui.hide(banner, true); }, 6000);
  }
  window.addEventListener('offline', connectionChanged);
  window.addEventListener('online', connectionChanged);
  if (!navigator.onLine) connectionChanged();

  // Never retry writes automatically: a lost response can still mean that a
  // booking or payment succeeded. Keep the customer's existing form intact.
  window.NoriHTTP = {
    async request(url, {signal, timeout = 20000, ...options} = {}) {
      const controller = new AbortController();
      const mutation = !['GET', 'HEAD'].includes((options.method || 'GET').toUpperCase());
      const next = mutation ? 'Check your trip or payment status before trying again.' : 'Please try again.';
      let timedOut = false;
      const abort = () => controller.abort();
      if (signal?.aborted) abort();
      else signal?.addEventListener('abort', abort, {once:true});
      const timer = setTimeout(() => { timedOut = true; controller.abort(); }, timeout);
      try {
        const response = await fetch(url, {...options, signal:controller.signal});
        const body = await response.text();
        let result = null;
        try { result = body ? JSON.parse(body) : null; } catch (_) {
          if (response.ok) throw new Error(`The service returned an unexpected response. ${next}`);
        }
        return {response, result};
      } catch (error) {
        if (signal?.aborted) throw error;
        if (timedOut) throw new Error(`The connection took too long. ${next}`);
        if (error instanceof TypeError) throw new Error(`${navigator.onLine ? 'Unable to reach Nori.' : "You're offline. Reconnect to continue."} ${next}`);
        throw error;
      } finally {
        clearTimeout(timer);
        signal?.removeEventListener('abort', abort);
      }
    },
    errorMessage(response) {
      if (response.status === 429) {
        const seconds = Number(response.headers.get('Retry-After'));
        return seconds > 0 && seconds <= 3600
          ? `Too many requests. Please try again in ${Math.ceil(seconds)} seconds.`
          : 'Too many requests. Please wait a moment and try again.';
      }
      if (response.status >= 500) {
        const reference = response.headers.get('X-Request-ID') || '';
        return 'Nori is temporarily unavailable. If you were booking or paying, check your trip status before trying again.'
          + (/^[a-f0-9]{32}$/.test(reference) ? ` Support reference: ${reference}.` : '');
      }
      return '';
    },
  };
})();
