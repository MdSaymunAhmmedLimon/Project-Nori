/* Small, locally synthesized interaction sounds. No audio downloads or delays
   to application actions; audio starts only after a trusted user gesture. */
(() => {
  'use strict';
  const AudioEngine = window.AudioContext || window.webkitAudioContext;
  const toggle = document.getElementById('sound-toggle');
  const key = 'nori-sound';
  const pending = new Map();
  const playing = new Map();
  const pressed = new WeakMap();
  let enabled = true, context, master, noise, queued = false;
  let gestureAt = -Infinity, tabFocus = false, pointerControl = null, generation = 0;
  let lastScene = {kind:'', at:-Infinity};
  let lastPressAt = -Infinity;
  try { enabled = localStorage.getItem(key) !== 'off'; } catch (_) {}

  // Frequency, destination frequency, duration, start delay, level, waveform.
  const cues = {
    tap: [[480, 270, .065, 0, .24, 'triangle']],
    press: [[620, 380, .09, 0, .32], [1240, 760, .055, 0, .08]],
    focus: [[920, 680, .045, 0, .12]],
    link: [[540, 810, .09, 0, .22]],
    select: [[740, 980, .085, 0, .25]],
    on: [[660, 660, .09, 0, .24], [880, 880, .12, .045, .21]],
    off: [[660, 440, .11, 0, .24]],
    navigate: [[330, 660, .17, 0, .1]],
    open: [[440, 660, .14, 0, .22], [880, 990, .15, .035, .1]],
    close: [[660, 330, .14, 0, .2]],
    send: [[520, 1040, .11, 0, .24]],
    fare: [[523.25, 523.25, .15, 0, .25], [783.99, 783.99, .2, .06, .23]],
    success: [[523.25, 523.25, .15, 0, .23], [659.25, 659.25, .17, .07, .22], [783.99, 783.99, .22, .14, .2]],
    notice: [[784, 784, .1, 0, .18], [1046.5, 1046.5, .15, .06, .16]],
    error: [[310, 260, .12, 0, .25, 'triangle'], [230, 195, .16, .1, .2, 'triangle']],
    caution: [[330, 220, .09, 0, .2, 'triangle']],
    content: [[600, 760, .08, 0, .13]],
  };

  function sync() {
    document.documentElement.dataset.sound = enabled && AudioEngine ? 'on' : 'off';
    if (!toggle) return;
    toggle.disabled = !AudioEngine;
    toggle.setAttribute('aria-pressed', String(enabled && Boolean(AudioEngine)));
    toggle.title = !AudioEngine ? 'Sound effects are unavailable in this browser'
      : enabled ? 'Mute sound effects' : 'Enable sound effects';
  }
  function end(group, immediate = false) {
    if (!context) return;
    const now = context.currentTime;
    group.gain.gain.cancelScheduledValues(now);
    group.gain.gain.setValueAtTime(immediate ? 0 : group.gain.gain.value, now);
    group.gain.gain.linearRampToValueAtTime(0, now + .015);
    for (const source of group.sources) { try { source.stop(now + .02); } catch (_) {} }
  }
  function stop() {
    generation++;
    pending.clear();
    for (const group of playing.values()) end(group, true);
    playing.clear();
    // Invalidate queued resume callbacks as well as already scheduled voices.
    if (master && context) master.gain.setValueAtTime(0, context.currentTime);
  }
  function restore() {
    // Only restore an existing, gesture-created context; never autoplay on load.
    if (!enabled || document.hidden || !master || !context || context.state === 'closed') return;
    try {
      master.gain.setValueAtTime(.22, context.currentTime);
      if (context.state !== 'running') context.resume().then(flush).catch(() => pending.clear());
    } catch (_) { pending.clear(); }
  }
  function unlock(event) {
    if (!event.isTrusted || !enabled || !AudioEngine || document.hidden) return;
    gestureAt = performance.now();
    try {
      if (!context || context.state === 'closed') {
        context = new AudioEngine({latencyHint:'interactive'});
        master = context.createGain(); master.gain.value = .22;
        const limiter = context.createDynamicsCompressor();
        const warmth = context.createBiquadFilter();
        warmth.type = 'lowpass'; warmth.frequency.value = 3200; warmth.Q.value = .5;
        limiter.threshold.value = -18; limiter.knee.value = 12; limiter.ratio.value = 8;
        master.connect(warmth); warmth.connect(limiter); limiter.connect(context.destination);
        context.addEventListener('statechange', () => {
          if (context.state === 'running') flush();
        });
      }
      restore();
    } catch (_) { pending.clear(); /* Audio availability never affects the app. */ }
  }
  function sourceFor(group, source, start, duration) {
    group.sources.add(source);
    source.onended = () => {
      source.disconnect(); group.sources.delete(source);
      if (!group.sources.size) {
        group.gain.disconnect();
        if (playing.get(group.lane) === group) playing.delete(group.lane);
      }
    };
    source.start(start); source.stop(start + duration + .025);
  }
  function render(kind, lane) {
    const previous = playing.get(lane);
    if (previous) end(previous);
    const group = {lane, gain:context.createGain(), sources:new Set()};
    group.gain.connect(master); playing.set(lane, group);
    const now = context.currentTime + .004;
    // Tiny variation resembles repeated physical taps. Notes within a cue stay
    // in tune together, and fast repeat presses become gentler, never louder.
    const detune = lane === 'press' ? (Math.random() - .5) * 10 : 0;
    const touch = lane === 'press' ? .92 + Math.random() * .08 : 1;
    const pressure = lane === 'press' && now - lastPressAt < .16 ? .78 : 1;
    if (lane === 'press') lastPressAt = now;
    for (const [from, to, duration, delay = 0, level = .25, type = 'sine'] of cues[kind]) {
      const oscillator = context.createOscillator(), envelope = context.createGain();
      const start = now + delay;
      oscillator.type = type;
      oscillator.detune.value = detune;
      oscillator.frequency.setValueAtTime(from, start);
      oscillator.frequency.exponentialRampToValueAtTime(to, start + duration);
      envelope.gain.setValueAtTime(0, start);
      envelope.gain.linearRampToValueAtTime(level * touch * pressure, start + .008);
      envelope.gain.exponentialRampToValueAtTime(.0001, start + duration);
      envelope.gain.linearRampToValueAtTime(0, start + duration + .02);
      oscillator.connect(envelope); envelope.connect(group.gain);
      sourceFor(group, oscillator, start, duration);
      oscillator.addEventListener('ended', () => envelope.disconnect());
    }
    if (kind === 'navigate') {
      if (!noise) {
        noise = context.createBuffer(1, Math.ceil(context.sampleRate * .2), context.sampleRate);
        const samples = noise.getChannelData(0);
        for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1;
      }
      const source = context.createBufferSource(), filter = context.createBiquadFilter(), envelope = context.createGain();
      source.buffer = noise; filter.type = 'bandpass'; filter.Q.value = .7;
      filter.frequency.setValueAtTime(450, now); filter.frequency.exponentialRampToValueAtTime(1700, now + .18);
      envelope.gain.setValueAtTime(0, now); envelope.gain.linearRampToValueAtTime(.16, now + .035);
      envelope.gain.exponentialRampToValueAtTime(.0001, now + .18);
      source.connect(filter); filter.connect(envelope); envelope.connect(group.gain);
      sourceFor(group, source, now, .19);
      source.addEventListener('ended', () => { filter.disconnect(); envelope.disconnect(); });
    }
  }
  function flush() {
    queued = false;
    if (!enabled || document.hidden || !context || context.state !== 'running') return;
    for (const [lane, cue] of pending) {
      pending.delete(lane);
      // Never replay a backlog after browser autoplay restrictions or a mute.
      if (cue.generation !== generation || performance.now() - cue.at > 180) continue;
      try { render(cue.kind, lane); } catch (_) { /* Best-effort enhancement. */ }
    }
  }
  function play(kind, lane = 'scene', priority = 1) {
    if (!cues[kind] || !enabled || document.hidden || !context) return;
    const now = performance.now();
    if (lane === 'scene') {
      if (lastScene.kind === kind && now - lastScene.at < 160) return;
      lastScene = {kind, at:now};
    }
    const old = pending.get(lane);
    if (!old || priority >= old.priority) pending.set(lane, {kind, priority, at:now, generation});
    if (!queued) { queued = true; queueMicrotask(flush); }
  }
  function visible(node) {
    if (!(node instanceof Element) || !node.isConnected || node.closest('[hidden], [inert], [data-motion-ghost]')) return false;
    const box = node.getBoundingClientRect();
    return box.width > 0 && box.height > 0 && box.top < innerHeight && box.bottom > 0;
  }
  function scene(node, kind) {
    if (!visible(node) || node.matches('.tab-panel, #workspace-stage')) return;
    const mapped = {fare:'fare', coupon:'success', complete:'success', milestone:'notice', launch:'send', error:'error', notice:'notice'}[kind];
    if (mapped && node.id !== 'site-nav') play(mapped, 'scene', 3);
  }
  function change(node, kind) {
    if (!visible(node) || ['text', 'value'].includes(kind)) return;
    if (node.id === 'workspace-stage' && ['forward', 'backward'].includes(kind)) { play('navigate', 'scene', 2); return; }
    // A single soft cue accompanies a user-triggered list/panel replacement.
    // Polling, timers, typing, map movement, and offscreen updates stay quiet.
    if (performance.now() - gestureAt < 1400 && node.matches('.panel, .places-dropdown, #history-list, #wallet-transactions, #saved-places-list, #booking-saved-places-list, #notifications-list, #quick-actions-results, #stop-search-results')) play('content');
  }
  window.NoriSound = {play, scene, change};

  const controlSelector = 'button, a[href], summary, input:not([type=hidden]), select, textarea, [role=button], [role=tab], [role=option]';
  function controlFor(node) {
    if (!(node instanceof Element) || node.closest('[inert], [data-sound-ignore], [data-motion-ghost], [contenteditable]:not([contenteditable=false])')) return null;
    const control = node.closest(controlSelector) || node.closest('label')?.control;
    return control && !control.matches(':disabled, [aria-disabled=true], [aria-busy=true]') && !control.closest('[aria-disabled=true]') ? control : null;
  }
  function press(control) {
    if (!control) return;
    pressed.set(control, performance.now());
    const kind = control.matches('input:not([type=button]):not([type=submit]):not([type=reset]):not([type=radio]):not([type=checkbox]), textarea') ? 'focus'
      : control.matches('.danger, [data-outcome=FAILED]') ? 'caution'
      : control.matches('a[href]') ? 'link'
      : control.matches('.button:not(.secondary), [type=submit]') ? 'press' : 'tap';
    play(kind, 'press');
  }
  document.addEventListener('pointerdown', event => {
    if (event.button !== 0 || !event.isPrimary) return;
    unlock(event); pointerControl = controlFor(event.target); press(pointerControl);
  }, {capture:true, passive:true});
  document.addEventListener('pointerup', event => {
    if (!event.isPrimary) return;
    unlock(event);
    if (pointerControl) pressed.set(pointerControl, performance.now());
    pointerControl = null;
  }, {capture:true, passive:true});
  document.addEventListener('pointercancel', () => { pointerControl = null; }, {capture:true, passive:true});
  document.addEventListener('keydown', event => {
    tabFocus = event.key === 'Tab';
    if (!['Tab', 'Enter', ' ', 'Escape', 'ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    unlock(event);
    const control = controlFor(event.target);
    if (!control || !['Enter', ' '].includes(event.key) || control.matches('textarea, select, input:not([type=button]):not([type=submit]):not([type=reset]):not([type=radio]):not([type=checkbox])')) return;
    if (event.key === ' ' && control.matches('a[href]:not([role=button])')) return;
    if (event.repeat) pressed.set(control, performance.now()); else press(control);
  }, true);
  document.addEventListener('keyup', event => {
    if (event.key === ' ') { const control = controlFor(event.target); if (control) pressed.set(control, performance.now()); }
  }, true);
  document.addEventListener('focusin', event => {
    if (tabFocus && controlFor(event.target)) play('focus', 'press');
    tabFocus = false;
  });
  document.addEventListener('click', event => {
    unlock(event);
    const control = controlFor(event.target);
    if (!control || (!event.isTrusted && performance.now() - gestureAt > 1400)) return;
    if (performance.now() - (pressed.get(control) ?? -Infinity) > 650) press(control);
    if (control.matches('a[href]') && !event.ctrlKey && !event.metaKey && !event.shiftKey && control.target !== '_blank' && !control.hasAttribute('download')) play('navigate', 'scene', 2);
  }, true);
  document.addEventListener('change', event => {
    const control = controlFor(event.target);
    if (!control) return;
    if (control.matches('input[type=checkbox], input[type=radio]')) play(control.checked ? 'on' : 'off', 'scene', 2);
    else if (control.matches('select, input[type=range], input[type=color], input[type=date], input[type=datetime-local]')) play('select', 'scene', 2);
  }, true);
  document.addEventListener('input', event => {
    if (event.target instanceof Element && event.target.matches('textarea, input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit])')) gestureAt = -Infinity;
  }, true);
  document.addEventListener('invalid', () => play('error', 'scene', 3), true);
  document.addEventListener('toggle', event => {
    if (event.target instanceof HTMLDialogElement || event.target instanceof HTMLDetailsElement) play(event.target.open ? 'open' : 'close', 'scene', 2);
  }, true);
  document.addEventListener('close', event => {
    if (event.target instanceof HTMLDialogElement) play('close', 'scene', 2);
  }, true);
  const menu = document.getElementById('site-nav');
  if (menu) new MutationObserver(() => play(menu.classList.contains('open') ? 'open' : 'close', 'scene', 2)).observe(menu, {attributes:true, attributeFilter:['class']});

  toggle?.addEventListener('click', event => {
    enabled = !enabled;
    try { localStorage.setItem(key, enabled ? 'on' : 'off'); } catch (_) {}
    stop(); sync();
    if (enabled) { unlock(event); play('on', 'scene', 2); }
  });
  window.addEventListener('storage', event => {
    if (event.key !== key && event.key !== null) return;
    enabled = event.newValue !== 'off'; stop(); sync(); restore();
  });
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    try { enabled = localStorage.getItem(key) !== 'off'; } catch (_) {}
    stop(); sync(); restore();
  });
  window.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); else restore(); });
  sync();
})();
