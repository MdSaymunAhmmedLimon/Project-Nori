"""Verify interaction motion, interruption, accessibility, and real booking controls."""

from pathlib import Path
import os


def run_scenarios(browser, base, sessions, rider):
    from playwright.sync_api import expect

    artifacts = Path(__file__).resolve().parents[1] / "artifacts" / "motion"
    artifacts.mkdir(parents=True, exist_ok=True)
    errors = []
    video_options = {"record_video_dir": str(artifacts), "record_video_size": {"width": 1440, "height": 1000}} if os.environ.get("NORI_MOTION_VIDEO") == "1" else {}
    context = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="no-preference", **video_options)
    context.add_cookies([{"name": "sessionid", "value": sessions[rider.pk], "url": base}])
    missing_assets = []
    context.on('response', lambda response: missing_assets.append(response.url) if response.url.startswith(base) and response.status >= 400 and response.request.resource_type in ('image', 'font', 'stylesheet') else None)
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    context.add_init_script("""(() => {
      window.motionEvidence = [];
      const animate = Element.prototype.animate;
      Element.prototype.animate = function (frames, timing) {
        const result = animate.call(this, frames, timing);
        const ghostSafe = this.matches('[data-motion-ghost]') ? this.inert && this.getAttribute('aria-hidden') === 'true'
          && !this.querySelector('[id], [name], [aria-live], input[type=password]') : null;
        const transform = getComputedStyle(this).transform;
        const spatial = transform !== 'none' && !new DOMMatrixReadOnly(transform).is2D;
        window.motionEvidence.push({target: this.id || this.className, frames, timing, animation: result, ghostSafe, spatial});
        return result;
      };
    })();""")
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(15000)

    def settle():
        page.wait_for_function("document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).every(a => a.playState !== 'running')")

    def clear_evidence():
        page.evaluate("motionEvidence.length = 0")

    page.goto(base + "/app/")
    expect(page.locator("#connection-status")).to_have_text("Live updates connected")
    expect(page.locator("html")).to_have_attribute("data-motion", "cinematic")
    expect(page.get_by_label('Appearance', exact=True)).to_have_value('cinematic')
    settle()

    # A real mouse press holds its 3D pose, then floats above its resting plane.
    ride_tab = page.locator('[data-tab=ride]')
    ride_tab.hover()
    settle()
    page.mouse.down()
    expect(ride_tab).to_have_attribute('data-floating-press', '')
    page.wait_for_function("document.querySelector('[data-tab=ride]').getAnimations().some(a => a.id === 'nori-press' && a.playState === 'finished')")
    assert ride_tab.evaluate("node => !new DOMMatrixReadOnly(getComputedStyle(node).transform).is2D")
    page.mouse.up()
    expect(page.locator('[data-floating-press]')).to_have_count(0)
    release = ride_tab.evaluate("""node => {
      const effect = node.getAnimations().find(a => a.id === 'nori-release');
      if (!effect) throw new Error('Missing floating release');
      effect.pause(); effect.currentTime = 100;
      window.pressProbe = effect;
      const matrix = new DOMMatrixReadOnly(getComputedStyle(node).transform);
      return {depth:!matrix.is2D, lifted:matrix.m42 < 0};
    }""")
    assert release['depth'] and release['lifted'], release
    page.screenshot(path=str(artifacts / 'floating-press.png'))
    page.evaluate('pressProbe.play()')
    settle()

    # Tabbing focuses without activating; Space holds until its native keyup.
    ride_tab.focus()
    page.keyboard.press('Tab')
    history_tab = page.locator('[data-tab=history]')
    expect(history_tab).to_be_focused()
    expect(page.locator('#tab-ride')).to_be_visible()
    page.keyboard.down('Space')
    expect(history_tab).to_have_attribute('data-floating-press', '')
    expect(page.locator('#tab-ride')).to_be_visible()
    page.keyboard.up('Space')
    expect(page.locator('#tab-history')).to_be_visible()
    expect(page.locator('[data-floating-press]')).to_have_count(0)
    ride_tab.click()
    settle()

    # Focus animates the ring, not the text/caret; typing keeps the entered value.
    # Sample in the same browser task so a slow test runner cannot miss a 240ms transition.
    focus = page.locator("#pickup-label").evaluate("""input => {
      getComputedStyle(input.closest('.location-input')).boxShadow;
      input.focus();
      return {
      duration:getComputedStyle(input).transitionDuration,
      properties:getComputedStyle(input.closest('.location-input')).transitionProperty,
      transform:getComputedStyle(input).transform,
      transitions:input.closest('.location-input').getAnimations().map(a => a.transitionProperty)
    }; }""")
    assert "0.24s" in focus["duration"], focus
    assert "box-shadow" in focus["properties"] and focus["transform"] == "none", focus
    assert "box-shadow" in focus["transitions"], focus
    page.locator("#pickup-label").fill("Banani")
    expect(page.locator("#pickup-places [role=option]").first).to_be_visible()
    page.locator("#pickup-label").press("ArrowDown")
    page.locator("#pickup-label").press("Enter")
    expect(page.locator("#pickup-latitude")).not_to_have_value("")
    expect(page.locator("#destination-label")).to_be_focused()

    # The highlight moves, while panel state switches immediately on each click.
    clear_evidence()
    page.locator("[data-tab=history]").click()
    expect(page.locator("#tab-history")).to_be_visible()
    expect(page.locator("#history-list")).to_contain_text("Gulshan")
    indicator = page.locator(".workspace-nav").evaluate("""nav => ({
      transition:getComputedStyle(nav.querySelector('.workspace-indicator')).transitionProperty,
      target:nav.style.getPropertyValue('--nav-y'),
      actual:nav.querySelector('.active').offsetTop + 'px'
    })""")
    assert "translate" in indicator["transition"] and indicator["target"] == indicator["actual"], indicator
    assert page.evaluate("motionEvidence.some(e => e.animation.id === 'nori-indicator' && e.spatial)")
    expect(page.locator("#tab-history")).to_have_attribute("data-motion-scene", "history")
    assert page.evaluate("motionEvidence.some(e => e.target === 'workspace-stage' && e.animation.id === 'nori-replace')")
    assert page.evaluate("motionEvidence.some(e => e.animation.id === 'nori-exit')")
    assert page.evaluate("motionEvidence.some(e => e.target === 'workspace-stage' && e.animation.id === 'nori-resize')")
    settle()

    # Check the rendered 3D pose in both directions, not just animation names.
    rotations = []
    for tab in ('ride', 'history'):
        probe = page.evaluate("""async tab => {
          document.querySelector(`[data-tab=${tab}]`).click();
          await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          const stage = document.querySelector('#workspace-stage');
          const effect = stage.getAnimations().find(a => a.id === 'nori-replace');
          if (!effect) throw new Error('Missing workspace transition');
          effect.pause(); effect.currentTime = effect.effect.getTiming().duration * .25;
          window.depthProbe = effect;
          const matrix = new DOMMatrixReadOnly(getComputedStyle(stage).transform);
          return {flat:matrix.is2D, rotation:matrix.m13,
            visible:!document.querySelector(`#tab-${tab}`).hidden,
            overflow:document.documentElement.scrollWidth > innerWidth + 1};
        }""", tab)
        assert not probe['flat'] and probe['visible'] and not probe['overflow'], probe
        rotations.append(probe['rotation'])
        if tab == 'history':
            page.screenshot(path=str(artifacts / '3d-panel-transition.png'))
        page.evaluate('depthProbe.play()')
        settle()
        assert page.locator('#workspace-stage').evaluate('node => getComputedStyle(node).transform') == 'none'
    assert rotations[0] * rotations[1] < 0, rotations

    page.evaluate("() => { for (const tab of ['wallet','ride','history','ride']) document.querySelector(`[data-tab=${tab}]`).click(); }")
    expect(page.locator("#tab-ride")).to_be_visible()
    expect(page.locator("[data-tab=ride]")).to_have_attribute("aria-current", "page")
    settle()
    expect(page.locator(".motion-ripple")).to_have_count(0)
    expect(page.locator("[data-motion-ghost]")).to_have_count(0)

    # Keyboard clicks open native dialogs and restore focus on close.
    clear_evidence()
    page.locator("#open-safety").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#safety-dialog")).to_have_attribute("open", "")
    expect(page.locator("#safety-dialog")).to_have_attribute("data-motion-scene", "dialog")
    assert page.evaluate("document.querySelector('#safety-dialog').contains(document.activeElement)")
    assert page.evaluate("motionEvidence.some(e => e.animation.id === 'nori-press' && e.spatial)")
    settle()
    page.keyboard.press("Escape")
    expect(page.locator("#safety-dialog")).not_to_have_attribute("open", "")
    expect(page.locator("#open-safety")).to_be_focused()
    expect(page.locator("#safety-dialog")).to_be_hidden()

    # Disclosures and scheduling keep their native state throughout transitions.
    preferences = page.locator("#booking-preferences")
    preferences.locator("summary").click()
    expect(preferences).to_have_attribute("open", "")
    if page.evaluate("CSS.supports('interpolate-size', 'allow-keywords') && CSS.supports('selector(::details-content)')"):
        assert "block-size" in preferences.evaluate("node => getComputedStyle(node, '::details-content').transitionProperty")
    preferences.locator("input[type=checkbox]").first.check()
    expect(preferences.locator("input[type=checkbox]").first).to_be_checked()
    assert page.evaluate("motionEvidence.some(e => e.animation.id === 'nori-select' && e.spatial)")
    page.locator("#booking-type-select").select_option("SCHEDULE")
    expect(page.locator("#schedule-datetime")).to_be_enabled()
    expect(page.locator("#schedule-picker-row")).to_be_visible()
    page.locator("#booking-type-select").select_option("NOW")
    expect(page.locator("#schedule-datetime")).to_be_disabled()
    expect(page.locator("#schedule-picker-row")).to_be_hidden()
    preferences.locator("summary").click()
    expect(preferences).not_to_have_attribute("open", "")
    settle()

    # Data replacement with unchanged text does not animate on every poll.
    page.locator("[data-tab=history]").click()
    expect(page.locator("#history-list")).to_contain_text("Gulshan")
    settle()
    clear_evidence()
    page.evaluate("() => { const list = document.querySelector('#history-list'); NoriUI.html(list, list.innerHTML); }")
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    assert not page.evaluate("motionEvidence.some(e => e.animation.id === 'nori-content')")
    assert not page.evaluate("motionEvidence.some(e => ['nori-exit', 'nori-replace', 'nori-resize'].includes(e.animation.id))")

    # Real API-backed filters replace the old rows and resize their container.
    clear_evidence()
    page.evaluate("""() => {
      const button = document.querySelector('#history-filters [type=submit]');
      window.loadingBefore = button.getBoundingClientRect().toJSON();
      const observer = new MutationObserver(() => {
        if (button.getAttribute('aria-busy') === 'true') {
          window.loadingDuring = button.getBoundingClientRect().toJSON();
          observer.disconnect();
        }
      });
      observer.observe(button, {attributes:true, attributeFilter:['aria-busy']});
    }""")
    page.locator("#history-filter").select_option("CANCELLED")
    expect(page.locator("#history-list")).to_contain_text("No trips match these filters")
    assert page.evaluate("loadingDuring && ['x','y','width','height'].every(key => Math.abs(loadingBefore[key] - loadingDuring[key]) < 1)"), "Loading moved or resized the filter button"
    page.wait_for_function("motionEvidence.some(e => e.target === 'history-list' && e.animation.id === 'nori-resize')")
    assert page.evaluate("motionEvidence.some(e => e.target === 'history-list' && e.animation.id === 'nori-replace' && e.spatial)")
    assert page.evaluate("motionEvidence.some(e => e.animation.id === 'nori-exit')")
    assert page.evaluate("motionEvidence.filter(e => e.ghostSafe !== null).every(e => e.ghostSafe)")
    expect(page.locator("#history-filter")).to_have_value("CANCELLED")
    settle()
    expect(page.locator("[data-motion-ghost]")).to_have_count(0)
    page.locator("#history-filter").select_option("")
    expect(page.locator("#history-list")).to_contain_text("Gulshan")
    settle()

    # Persist and remove a real saved place; the form stays usable while the list shrinks.
    page.locator("[data-tab=account]").click()
    form = page.locator("#save-place-form")
    for name, value in {"label": "Motion check", "address": "Banani", "latitude": "23.793700", "longitude": "90.404300"}.items():
        form.locator(f"[name={name}]").fill(value)
    form.locator("[type=submit]").click()
    place = page.locator("#saved-places-list .saved-place-row").filter(has_text="Motion check")
    expect(place).to_be_visible()
    settle()
    clear_evidence()
    place.get_by_role("button", name="Delete", exact=True).click()
    expect(place).to_have_count(0)
    page.wait_for_function("motionEvidence.some(e => e.target === 'saved-places-list' && e.animation.id === 'nori-resize')")
    assert page.evaluate("motionEvidence.some(e => e.target === 'saved-places-list' && e.animation.id === 'nori-replace' && e.spatial)")
    expect(form.locator("[name=label]")).to_be_editable()
    settle()
    expect(page.locator("[data-motion-ghost]")).to_have_count(0)

    # A preset changes the real input immediately, with a brief field highlight.
    page.locator("[data-tab=wallet]").click()
    page.locator("[data-topup='1000']").scroll_into_view_if_needed()
    settle()
    clear_evidence()
    page.locator("[data-topup='1000']").click()
    expect(page.locator("#wallet-topup-amount")).to_have_value("1000")
    page.wait_for_function("motionEvidence.some(e => e.target === 'wallet-topup-amount' && e.animation.id === 'nori-field')")
    assert page.evaluate("motionEvidence.some(e => e.target === 'wallet-topup-amount' && e.animation.id === 'nori-field' && e.spatial)")
    settle()

    # Automatic text changes roll in depth while fixed toasts keep their anchor.
    clear_evidence()
    page.evaluate("""() => {
      NoriUI.text(document.querySelector('#wallet-currency'), 'Demo credits · motion preview');
      const toast = document.querySelector('#toast');
      NoriUI.text(toast, 'Your update is ready'); NoriUI.hide(toast, false);
    }""")
    page.wait_for_function("motionEvidence.some(e => e.target === 'toast' && e.animation.id === 'nori-replace' && e.spatial)")
    assert page.evaluate("motionEvidence.some(e => e.target === 'wallet-currency' && e.animation.id === 'nori-replace' && e.spatial)")
    settle()
    assert page.locator('#toast').evaluate("node => {const r = node.getBoundingClientRect(); return Math.abs(r.x + r.width / 2 - innerWidth / 2) < 1;}")
    page.evaluate("NoriUI.hide(document.querySelector('#toast'), true)")
    settle()

    # 2D changes the actual artwork and motion, persists, and syncs between tabs.
    pickup = page.locator('#pickup-label').input_value()
    page.evaluate("document.querySelector('[data-tab=history]').click()")
    page.get_by_label('Appearance', exact=True).select_option('flat')
    expect(page.locator('html')).to_have_attribute('data-appearance', '2d')
    expect(page.locator('html')).to_have_attribute('data-motion', 'flat')
    expect(page.locator('[data-motion-ghost]')).to_have_count(0)
    settle()
    clear_evidence()
    flat = page.evaluate("""async () => {
      document.querySelector('[data-tab=ride]').click();
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const stage = document.querySelector('#workspace-stage');
      const effect = stage.getAnimations().find(a => a.id === 'nori-replace');
      if (!effect) throw new Error('Missing 2D panel transition');
      effect.pause(); effect.currentTime = effect.effect.getTiming().duration * .3;
      const matrix = new DOMMatrixReadOnly(getComputedStyle(stage).transform);
      effect.play(); return matrix.is2D;
    }""")
    assert flat
    settle()
    assert page.evaluate("motionEvidence.filter(e => e.animation.id.startsWith('nori-')).every(e => !e.spatial)")
    assert page.locator('.nav-item .icon-glyph').first.evaluate('node => getComputedStyle(node).filter') == 'none'
    assert page.locator('.nav-item > span:first-child').first.evaluate('node => getComputedStyle(node).boxShadow') == 'none'
    expect(page.locator('.vehicle-flat-art').first).to_be_visible()
    expect(page.locator('.vehicle-depth-art').first).to_be_hidden()
    expect(page.locator('#pickup-label')).to_have_value(pickup)
    for width in (1440, 390, 320):
        page.set_viewport_size({'width': width, 'height': 1000})
        page.evaluate("window.scrollTo({top:0, behavior:'instant'})")
        settle()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width
        page.screenshot(path=str(artifacts / f'workspace-2d-{width}.png'), full_page=True, animations='disabled')
    page.set_viewport_size({'width': 1440, 'height': 1000})
    page.reload()
    expect(page.get_by_label('Appearance', exact=True)).to_have_value('flat')
    expect(page.locator('html')).to_have_attribute('data-appearance', '2d')
    expect(page.locator('#connection-status')).to_have_text('Live updates connected')
    expect(page.locator('#pickup-label')).to_have_value(pickup)
    other = context.new_page()
    other.on('pageerror', lambda error: errors.append(str(error)))
    other.goto(base + '/')
    expect(other.get_by_label('Appearance', exact=True)).to_have_value('flat')
    expect(other.locator('.vehicle-flat-art').first).to_be_visible()
    other.locator('.service-grid').scroll_into_view_if_needed()
    other.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    other.wait_for_function("document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).every(a => a.playState !== 'running')")
    other.locator('.service-grid').screenshot(path=str(artifacts / 'vehicles-2d.png'), animations='disabled')
    other.get_by_label('Appearance', exact=True).select_option('cinematic')
    expect(page.get_by_label('Appearance', exact=True)).to_have_value('cinematic')
    expect(page.locator('html')).to_have_attribute('data-appearance', '3d')
    expect(other.locator('.vehicle-depth-art').first).to_be_visible()
    expect(other.locator('.vehicle-flat-art').first).to_be_hidden()
    other.locator('.service-grid').screenshot(path=str(artifacts / 'vehicles-3d.png'), animations='disabled')
    other.close()

    # Motion mode switches cancel effects; operating-system settings win immediately.
    page.locator("#motion-mode").select_option('calm')
    expect(page.locator("html")).to_have_attribute("data-motion", "calm")
    page.locator("[data-tab=history]").click()
    clear_evidence()
    page.locator("[data-tab=wallet]").click()
    expect(page.locator("#tab-wallet")).to_be_visible()
    assert page.evaluate("motionEvidence.filter(e => e.animation.id.startsWith('nori-')).every(e => e.timing.duration <= 150 && e.frames.every(f => !f.transform && !f.scale))")
    page.locator("#motion-mode").select_option('off')
    expect(page.locator("html")).to_have_attribute("data-motion", "off")
    expect(page.locator("[data-motion-ghost]")).to_have_count(0)
    page.locator("[data-tab=ride]").click()
    page.locator("#open-safety").click()
    assert page.evaluate("document.getAnimations().length") == 0
    page.keyboard.press("Escape")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-motion", "off")
    expect(page.locator("#connection-status")).to_have_text("Live updates connected")
    assert page.evaluate("document.getAnimations().length") == 0
    page.locator("#motion-mode").select_option('cinematic')
    expect(page.locator("html")).to_have_attribute("data-motion", "cinematic")
    page.emulate_media(reduced_motion="reduce")
    expect(page.locator("html")).to_have_attribute("data-motion", "off")
    preferences.locator("summary").click()
    page.locator("#open-safety").click()
    assert page.evaluate("document.getAnimations().length") == 0
    page.keyboard.press("Escape")
    page.get_by_label('Appearance', exact=True).select_option('flat')
    expect(page.locator('html')).to_have_attribute('data-motion', 'off')
    expect(page.locator('html')).to_have_attribute('data-appearance', '2d')
    expect(page.locator('.vehicle-flat-art').first).to_be_visible()
    assert page.evaluate('document.getAnimations().length') == 0
    page.get_by_label('Appearance', exact=True).select_option('cinematic')
    expect(page.locator('html')).to_have_attribute('data-appearance', '3d')
    page.emulate_media(reduced_motion="no-preference")
    expect(page.locator("html")).to_have_attribute("data-motion", "cinematic")

    for width in (1440, 390, 320):
        page.set_viewport_size({"width": width, "height": 1000})
        page.locator("[data-tab=history]").click()
        page.locator("[data-tab=ride]").click()
        settle()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), width
        page.screenshot(path=str(artifacts / f"workspace-{width}.png"), full_page=True, animations="disabled")

    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(base + "/support/")
    # Ordinary links outside navigation receive the same feedback and still navigate.
    support_link = page.get_by_role('link', name='View my requests')
    support_link.hover()
    settle()
    page.mouse.down()
    expect(support_link).to_have_attribute('data-floating-press', '')
    page.mouse.up()
    expect(page).to_have_url(base + '/support/requests/')
    page.goto(base + '/support/')
    page.get_by_role("link", name="My requests", exact=True).click()
    expect(page).to_have_url(base + "/support/requests/")
    settle()

    # Touch hardware has no hover. Exercise an actual held touch, cancellation,
    # selection, and a reduced-motion change while a finger is still down.
    mobile = browser.new_context(viewport={'width':390, 'height':844}, is_mobile=True,
                                 has_touch=True, reduced_motion='no-preference')
    mobile.add_cookies([{'name':'sessionid', 'value':sessions[rider.pk], 'url':base}])
    mobile.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
    touch_page = mobile.new_page()
    touch_page.on('pageerror', lambda error: errors.append(str(error)))
    touch_page.goto(base + '/app/')
    expect(touch_page.locator('#connection-status')).to_have_text('Live updates connected')
    touch_page.wait_for_function("document.getAnimations().every(a => a.playState !== 'running')")
    cdp = mobile.new_cdp_session(touch_page)
    touch_tab = touch_page.locator('[data-tab=history]')

    def touch_start(locator):
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        point = {'x':box['x'] + box['width'] / 2, 'y':box['y'] + box['height'] / 2}
        cdp.send('Input.dispatchTouchEvent', {'type':'touchStart', 'touchPoints':[point]})
        return point

    touch_start(touch_tab)
    expect(touch_tab).to_have_attribute('data-floating-press', '')
    cdp.send('Input.dispatchTouchEvent', {'type':'touchCancel', 'touchPoints':[]})
    expect(touch_page.locator('[data-floating-press]')).to_have_count(0)
    expect(touch_page.locator('#tab-ride')).to_be_visible()
    assert not touch_tab.evaluate("node => node.getAnimations().some(a => a.id === 'nori-press')")
    touch_start(touch_tab)
    cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd', 'touchPoints':[]})
    expect(touch_page.locator('#tab-history')).to_be_visible()
    touch_page.locator('[data-tab=ride]').tap()
    tile = touch_page.locator('.vehicle-option').filter(has=touch_page.locator('input[value=MOTO]'))
    touch_start(tile.locator('span').first)
    expect(tile.locator('span').first).to_have_attribute('data-floating-press', '')
    cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd', 'touchPoints':[]})
    expect(tile.locator('input')).to_be_checked()
    expect(touch_page.locator('[data-floating-press]')).to_have_count(0)
    touch_start(touch_tab)
    touch_page.emulate_media(reduced_motion='reduce')
    expect(touch_page.locator('[data-floating-press]')).to_have_count(0)
    assert touch_page.evaluate('document.getAnimations().length') == 0
    cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd', 'touchPoints':[]})
    assert touch_page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    mobile.close()
    assert not errors, errors
    assert not missing_assets, missing_assets
    video = page.video
    context.close()
    if video:
        video.save_as(str(artifacts / "interactions.webm"))
    print("Motion checks passed: held mouse/keyboard/touch presses, floating release, touch cancellation, touch selection, reduced motion during a press, plain links, 3D/2D transitions, persistence, API-backed lists, mobile layouts, and page navigation.")


if __name__ == "__main__":
    from browser_experience_check import main
    main("motion")
