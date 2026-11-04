"""Exercise real Web Audio output, interaction cues, mute, and browser fallback."""
from pathlib import Path


def run_scenarios(browser, base, sessions, rider):
    from playwright.sync_api import expect

    output = Path(__file__).resolve().parents[1] / 'artifacts' / 'sound'
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    context = browser.new_context(viewport={'width':1440, 'height':1000}, reduced_motion='no-preference')
    context.add_cookies([{'name':'sessionid', 'value':sessions[rider.pk], 'url':base}])
    context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    # Instrument the real graph; do not replace playback with a mock.
    audio_probe = """(() => {
      window.audioContexts = []; window.soundLog = []; window.audioActive = new Set(); window.audioProbes = [];
      const Native = window.AudioContext;
      window.AudioContext = class extends Native {
        constructor(...args) { super(...args); audioContexts.push(this); }
        createOscillator() {
          const source = super.createOscillator(), frequencies = [];
          for (const method of ['setValueAtTime', 'exponentialRampToValueAtTime']) {
            const original = source.frequency[method].bind(source.frequency);
            source.frequency[method] = (value, at) => { frequencies.push(value); return original(value, at); };
          }
          const start = source.start.bind(source);
          source.start = (...args) => { soundLog.push({kind:'tone', frequencies:[...frequencies], type:source.type}); audioActive.add(source); return start(...args); };
          source.addEventListener('ended', () => audioActive.delete(source));
          return source;
        }
        createBufferSource() {
          const source = super.createBufferSource(), start = source.start.bind(source);
          source.start = (...args) => { soundLog.push({kind:'swish'}); audioActive.add(source); return start(...args); };
          source.addEventListener('ended', () => audioActive.delete(source));
          return source;
        }
      };
      const connect = AudioNode.prototype.connect;
      AudioNode.prototype.connect = function (target, ...args) {
        const result = connect.call(this, target, ...args);
        if (target instanceof AudioDestinationNode) {
          // Retain enough samples to measure short cues even on a busy CI frame.
          const probe = this.context.createAnalyser(); probe.fftSize = 32768;
          connect.call(this, probe); audioProbes.push(probe);
        }
        return result;
      };
      window.audioPeak = () => {
        let peak = 0;
        for (const probe of audioProbes) {
          const samples = new Float32Array(probe.fftSize); probe.getFloatTimeDomainData(samples);
          for (const sample of samples) peak = Math.max(peak, Math.abs(sample));
        }
        return peak;
      };
    })();"""
    context.add_init_script(audio_probe)
    page = context.new_page()
    page.set_default_timeout(15000)
    page.on('pageerror', lambda error: errors.append(str(error)))

    def quiet():
        page.wait_for_function('audioActive.size === 0')

    def clear():
        quiet()
        page.evaluate('soundLog.length = 0')

    def tone(frequency):
        page.wait_for_function('(frequency) => soundLog.some(s => s.frequencies?.[0] === frequency)', arg=frequency)

    page.goto(base + '/app/')
    expect(page.locator('#connection-status')).to_have_text('Live updates connected')
    expect(page.get_by_role('button', name='Sound effects', exact=True)).to_have_attribute('aria-pressed', 'true')
    assert page.evaluate('audioContexts.length') == 0, 'Page load must not create/play audio'

    # One mouse activation means one tactile tap, with real nonzero output.
    page.locator('[data-tab=ride]').click()
    tone(480)
    assert page.evaluate("soundLog.filter(s => s.frequencies?.[0] === 480).length") == 1
    assert page.evaluate('audioContexts.length') == 1
    page.evaluate("""() => {
      window.heardPeak = 0;
      const until = performance.now() + 1200;
      const sample = () => { heardPeak = Math.max(heardPeak, audioPeak()); if (performance.now() < until) requestAnimationFrame(sample); };
      sample(); NoriSound.play('success');
    }""")
    try:
        page.wait_for_function('heardPeak > .0001')
    except Exception:
        print(page.evaluate('({peak:heardPeak, contexts:audioContexts.map(c => ({state:c.state,time:c.currentTime})), probes:audioProbes.length, log:soundLog, hidden:document.hidden})'))
        raise
    quiet()
    assert page.evaluate('heardPeak < .5'), 'Output should stay gentle, without clipping'

    clear()
    page.locator('[data-tab=history]').click()
    page.wait_for_function("soundLog.some(s => s.kind === 'swish')")
    expect(page.locator('#tab-history')).to_be_visible()
    page.locator('[data-tab=ride]').click()
    quiet()

    # Keyboard and native dialogs retain focus and emit distinct open/close cues.
    clear()
    page.locator('#open-safety').focus()
    page.keyboard.press('Enter')
    expect(page.locator('#safety-dialog')).to_be_visible()
    tone(440)
    clear()
    page.keyboard.press('Escape')
    expect(page.locator('#safety-dialog')).not_to_have_attribute('open', '')
    tone(660)
    expect(page.locator('#open-safety')).to_be_focused()

    preferences = page.locator('#booking-preferences')
    preferences.locator('summary').click()
    checkbox = preferences.locator('input[type=checkbox]').first
    clear()
    checkbox.check()
    tone(880)
    clear()
    checkbox.uncheck()
    tone(660)
    assert page.evaluate("soundLog.some(s => s.frequencies?.join(',') === '660,440')")
    clear()
    page.locator('#booking-type-select').select_option('SCHEDULE')
    tone(740)
    page.locator('#booking-type-select').select_option('NOW')
    preferences.locator('summary').click()

    # Typing and unchanged/background content updates do not make repeated noise.
    page.locator('#pickup-label').click()
    expect(page.locator('#pickup-places [role=option]').first).to_be_visible()
    clear()
    page.locator('#pickup-label').press_sequentially('Banani', delay=40)
    expect(page.locator('#pickup-places [role=option]').first).to_be_visible()
    quiet()
    assert page.evaluate('soundLog.length') == 0, page.evaluate('soundLog')
    page.keyboard.press('Escape')
    clear()
    page.evaluate("NoriUI.html(document.querySelector('#history-list'), document.querySelector('#history-list').innerHTML)")
    assert page.evaluate('soundLog.length') == 0

    # Disabled controls are silent. Native validation gets a gentle error cue.
    page.evaluate("""() => {
      const button = document.createElement('button'); button.id = 'disabled-sound-probe';
      button.disabled = true; button.textContent = 'Unavailable'; document.querySelector('#main').append(button);
      button.click(); button.remove();
    }""")
    assert page.evaluate('soundLog.length') == 0
    page.locator('#quote-form [type=submit]').click()
    tone(310)

    # A real API response gets a fare cue, without claiming a booking succeeded.
    page.locator('[data-recent-ride]').click()
    expect(page.locator('#destination-latitude')).not_to_have_value('')
    clear()
    with page.expect_response(lambda response: '/api/rides/quotes/' in response.url and response.request.method == 'POST') as response:
        page.locator('#quote-form [type=submit]').click()
    assert response.value.status == 201
    expect(page.locator('#fare-validity')).to_contain_text('Fare held for')
    tone(523.25)

    # Muting cancels active/scheduled audio, stays silent on every control, and
    # persists through reload and synchronization with another tab.
    page.evaluate("NoriSound.play('success')")
    mute = page.get_by_role('button', name='Sound effects', exact=True)
    mute.click()
    expect(mute).to_have_attribute('aria-pressed', 'false')
    quiet()
    clear()
    page.locator('[data-tab=wallet]').click()
    expect(page.locator('#tab-wallet')).to_be_visible()
    assert page.evaluate('soundLog.length') == 0
    page.reload()
    expect(mute).to_have_attribute('aria-pressed', 'false')
    page.locator('[data-tab=history]').click()
    assert page.evaluate('audioContexts.length') == 0
    other = context.new_page()
    other.goto(base + '/')
    expect(other.locator('#sound-toggle')).to_have_attribute('aria-pressed', 'false')
    mute.click()
    tone(880)
    expect(other.locator('#sound-toggle')).to_have_attribute('aria-pressed', 'true')
    assert other.evaluate('audioContexts.length') == 0
    other.locator('#sound-toggle').click()
    expect(mute).to_have_attribute('aria-pressed', 'false')
    # Unmuting elsewhere restores an existing graph without a gesture in this tab.
    other.locator('#sound-toggle').click()
    expect(mute).to_have_attribute('aria-pressed', 'true')

    def audible_without_gesture():
        # The other tab was just used to change the preference. Bring this page
        # into view without a click: background animation frames may otherwise
        # skip the entire short cue, even though the audio graph is producing it.
        page.bring_to_front()
        page.wait_for_function("!document.hidden && audioContexts.every(context => context.state === 'running')")
        quiet()
        page.wait_for_timeout(1000)  # Drain the analyser's previous sample window.
        peak = page.evaluate("""() => new Promise(resolve => {
          let peak = 0; const until = audioContexts[0].currentTime + .8;
          const sample = () => {
            peak = Math.max(peak, audioPeak());
            if (audioContexts[0].currentTime < until) requestAnimationFrame(sample); else resolve(peak);
          };
          NoriSound.play('success'); sample();
        })""")
        assert peak > .001, f'Enabled sound must produce output without another gesture: {peak}'

    audible_without_gesture()
    # Exercise visibility lifecycle callbacks while retaining the real audio graph.
    page.evaluate("""() => {
      Object.defineProperty(document, 'hidden', {configurable:true, value:true});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    quiet()
    clear()
    page.evaluate("NoriSound.play('success')")
    assert page.evaluate('soundLog.length') == 0
    page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))")
    audible_without_gesture()
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true})); window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
    audible_without_gesture()
    other.locator('#sound-toggle').click()
    expect(mute).to_have_attribute('aria-pressed', 'false')
    clear()
    page.evaluate("document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true})); NoriSound.play('success')")
    assert page.evaluate('soundLog.length') == 0, 'Lifecycle restoration must respect mute'
    other.close()

    # Motion and audio preferences are independent, including device reduction.
    mute.click()
    page.emulate_media(reduced_motion='reduce')
    clear()
    page.locator('[data-tab=wallet]').click()
    tone(480)
    assert page.evaluate('document.getAnimations().length') == 0
    page.emulate_media(reduced_motion='no-preference')
    for width in (1440, 1024, 900, 768, 390, 320):
        page.set_viewport_size({'width':width, 'height':1000})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width
        page.locator('.site-header').screenshot(path=str(output / f'header-{width}.png'), animations='disabled')
    assert not errors, errors
    context.close()

    # A genuine first touch unlocks audio and label forwarding plays one tap.
    touch = browser.new_context(viewport={'width':390, 'height':844}, has_touch=True,
                                is_mobile=True, reduced_motion='no-preference')
    touch.add_init_script(audio_probe)
    touch.add_cookies([{'name':'sessionid', 'value':sessions[rider.pk], 'url':base}])
    touch.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    mobile = touch.new_page()
    mobile.on('pageerror', lambda error: errors.append(str(error)))
    mobile.goto(base + '/app/')
    expect(mobile.locator('#connection-status')).to_have_text('Live updates connected')
    assert mobile.evaluate('audioContexts.length') == 0
    mobile.locator('[data-tab=history]').tap()
    expect(mobile.locator('#tab-history')).to_be_visible()
    mobile.wait_for_function("soundLog.some(s => s.kind === 'swish')")
    assert mobile.evaluate("soundLog.filter(s => s.frequencies?.[0] === 480).length") == 1
    mobile.locator('[data-tab=ride]').tap()
    mobile.wait_for_function('audioActive.size === 0')
    mobile.evaluate('soundLog.length = 0')
    mobile.locator('.vehicle-option').filter(has=mobile.locator('input[value=MOTO]')).tap()
    expect(mobile.locator('input[type=radio][value=MOTO]')).to_be_checked()
    mobile.wait_for_function("soundLog.some(s => s.frequencies?.[0] === 880)")
    assert mobile.evaluate("soundLog.filter(s => s.frequencies?.[0] === 480).length") == 1
    mobile.locator('#sound-toggle').tap()
    mobile.wait_for_function('audioActive.size === 0')
    mobile.evaluate('soundLog.length = 0')
    mobile.locator('[data-tab=wallet]').tap()
    expect(mobile.locator('#tab-wallet')).to_be_visible()
    assert mobile.evaluate('soundLog.length') == 0
    touch.close()

    # Browsers without Web Audio retain all native UI and show an unavailable toggle.
    fallback = browser.new_context()
    fallback.add_init_script('window.AudioContext = undefined; window.webkitAudioContext = undefined;')
    fallback.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    fallback_page = fallback.new_page()
    fallback_page.on('pageerror', lambda error: errors.append(str(error)))
    fallback_page.goto(base + '/')
    expect(fallback_page.locator('#sound-toggle')).to_be_disabled()
    fallback.close()
    assert not errors, errors
    print('Sound checks passed: real audio output, first-touch playback, distinct cues, click/label deduplication, keyboard/dialog focus, fare API response, quiet typing, mute/cleanup/persistence/cross-tab sync, audible cross-tab/visibility/page restoration, reduced motion, responsive header, and unavailable-audio fallback.')


if __name__ == '__main__':
    from browser_experience_check import main
    main('sound')
