"""Verify decorative lighting never moves controls or delays real ride data."""
from pathlib import Path


def run_scenarios(browser, base, sessions, rider, driver):
    from playwright.sync_api import expect

    output = Path(__file__).resolve().parents[1] / 'artifacts' / 'effects'
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    failed_responses = []
    context = browser.new_context(viewport={'width':1440, 'height':1000}, reduced_motion='no-preference')
    context.add_cookies([{'name':'sessionid', 'value':sessions[rider.pk], 'url':base}])
    def intercept(route):
        if route.request.url.startswith(base):
            route.continue_()
        elif 'tile.openstreetmap.org' in route.request.url:
            route.fulfill(content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#d5dfd9"/><path d="M0 60H256M0 190H256M60 0V256M190 0V256" stroke="#f8faf7" stroke-width="10"/></svg>')
        else:
            route.abort()
    context.route('**/*', intercept)
    probe = '''(() => {
      window.effectRuns = [];
      const animate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        const animation = animate.apply(this, args);
        effectRuns.push({node:this, animation}); return animation;
      };
    })();'''
    context.add_init_script(probe)
    page = context.new_page()
    page.set_default_timeout(15000)
    page.on('pageerror', lambda error: errors.append(str(error)))
    context.on('response', lambda response: failed_responses.append(f'{response.status} {response.url}')
               if response.url.startswith(base) and (response.status >= 500 or '/static/' in response.url and response.status >= 400) else None)
    def settle():
        page.wait_for_function("document.getAnimations().every(a => a.playState !== 'running')")

    page.goto(base + '/')
    expect(page.locator('.hero-atmosphere')).to_have_attribute('aria-hidden', 'true')
    settle()
    page.screenshot(path=str(output / 'home-atmosphere.png'), full_page=True)
    card = page.locator('.service-card').first
    card.scroll_into_view_if_needed()
    card.hover()
    settle()
    box = card.bounding_box()
    page.mouse.move(box['x'] + box['width'] * .2, box['y'] + box['height'] * .4)
    expect(card).to_have_attribute('data-light-active', '')
    settle()
    first = card.locator('.vehicle-art').evaluate('node => getComputedStyle(node).translate')
    title = card.locator('h3').bounding_box()
    page.mouse.move(box['x'] + box['width'] * .8, box['y'] + box['height'] * .6)
    page.wait_for_function("parseFloat(document.querySelector('.service-card').style.getPropertyValue('--art-x')) > 0")
    settle()
    second = card.locator('.vehicle-art').evaluate('node => ({translate:getComputedStyle(node).translate, x:getComputedStyle(node).getPropertyValue("--art-x"), mode:document.documentElement.dataset.motion})')
    assert second['translate'] != first, (first, second)
    after = card.locator('h3').bounding_box()
    assert abs(after['x'] - title['x']) < 1 and abs(after['y'] - title['y']) < 1, 'Pointer lighting must not move text/control geometry'
    expect(card.locator('.surface-glow')).to_have_attribute('aria-hidden', 'true')
    assert card.locator('.surface-glow').evaluate('node => getComputedStyle(node).pointerEvents') == 'none'
    card.screenshot(path=str(output / 'interactive-vehicle-card.png'))
    # A single inert light layer per surface, even after many pointer updates.
    for fraction in (.3, .7, .2, .8):
        page.mouse.move(box['x'] + box['width'] * fraction, box['y'] + box['height'] * .5)
    expect(card.locator('.surface-glow')).to_have_count(1)
    page.mouse.move(2, 2)
    expect(card).not_to_have_attribute('data-light-active', '')

    page.goto(base + '/app/')
    expect(page.locator('#connection-status')).to_have_text('Live updates connected')
    settle()
    # Selection is immediate; the visual responds to native mouse and keyboard changes.
    page.locator('.vehicle-option').filter(has=page.locator('input[value=MOTO]')).click()
    expect(page.locator('input[name=ride_choice][value=MOTO]')).to_be_checked()
    page.wait_for_function("effectRuns.some(e => e.animation.id === 'nori-vehicle-light')")
    page.locator('input[name=ride_choice][value=MOTO]').press('ArrowRight')
    expect(page.locator('input[name=ride_choice][value=COMFORT]')).to_be_checked()
    expect(page.locator('.vehicle-halo')).to_have_count(1)
    expect(page.locator('.vehicle-halo')).to_have_attribute('aria-hidden', 'true')
    assert page.locator('.vehicle-halo').evaluate('node => getComputedStyle(node).pointerEvents') == 'none'
    page.evaluate("document.getAnimations().filter(a => a.id === 'nori-vehicle-light').forEach(a => { a.pause(); a.currentTime = 240; })")
    page.locator('.vehicle-options').screenshot(path=str(output / 'vehicle-selection.png'))
    page.get_by_label('Appearance', exact=True).select_option('calm')
    expect(page.locator('.vehicle-halo')).to_have_count(0)
    page.get_by_label('Appearance', exact=True).select_option('cinematic')
    page.locator('.vehicle-option').filter(has=page.locator('input[value=STANDARD]')).click()
    settle()
    expect(page.locator('.vehicle-halo')).to_have_count(0)
    expect(page.locator('[data-recent-ride]').first).to_be_visible()
    page.locator('[data-recent-ride]').first.click()
    expect(page.locator('#pickup-label')).to_have_value('Banani')
    page.wait_for_function("effectRuns.some(e => e.animation.id === 'nori-route-light')")
    assert page.evaluate("effectRuns.find(e => e.animation.id === 'nori-route-light').node.getAttribute('aria-hidden')") == 'true'
    settle()
    expect(page.locator('.route-glint')).to_have_count(0)
    assert page.locator('#ride-map .leaflet-overlay-pane path').count() >= 1, 'Real route remains after the highlight ends'
    with page.expect_response('**/api/rides/quotes/') as response:
        page.locator('#quote-form [type=submit]').click()
    assert response.value.status == 201
    expect(page.locator('#fare-validity')).to_contain_text('Fare held for')
    page.wait_for_function("effectRuns.some(e => e.animation.id === 'nori-fare-light')")
    page.locator('#payment-method').select_option('CASH')
    expect(page.locator('#request-ride')).to_be_enabled()
    settle()
    expect(page.locator('.fare-glow')).to_have_count(0)
    page.evaluate("NoriEffects.scene(document.querySelector('#quote-result'), 'fare')")
    page.evaluate("document.getAnimations().filter(a => a.id === 'nori-fare-light').forEach(a => { a.pause(); a.currentTime = 260; })")
    page.locator('#quote-result').screenshot(path=str(output / 'fare-highlight.png'))

    # Preference changes clean up active highlights; ordinary controls still work.
    page.get_by_label('Appearance', exact=True).select_option('off')
    expect(page.locator('.fare-glow, .route-glint')).to_have_count(0)
    page.evaluate("NoriEffects.scene(document.querySelector('#quote-result'), 'fare')")
    expect(page.locator('.fare-glow')).to_have_count(0)
    page.get_by_label('Appearance', exact=True).select_option('cinematic')
    page.emulate_media(reduced_motion='reduce')
    page.evaluate("NoriEffects.scene(document.querySelector('#quote-result'), 'fare')")
    expect(page.locator('.fare-glow')).to_have_count(0)
    assert page.evaluate('document.getAnimations().length') == 0
    page.emulate_media(reduced_motion='no-preference', forced_colors='active')
    page.evaluate("NoriEffects.scene(document.querySelector('#quote-result'), 'fare')")
    expect(page.locator('.fare-glow')).to_have_count(0)
    page.emulate_media(forced_colors='none')
    for width in (390, 320):
        page.set_viewport_size({'width':width, 'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    page.set_viewport_size({'width':1440, 'height':1400})
    page.locator('#request-ride').click()
    expect(page.locator('#trip-content')).to_contain_text('Finding your driver')
    page.wait_for_function("effectRuns.some(e => e.animation.id === 'nori-journey-light')")
    settle()
    expect(page.locator('.journey-flare')).to_have_count(0)
    before_poll = page.evaluate("effectRuns.filter(e => e.animation.id === 'nori-journey-light').length")
    with page.expect_response('**/api/rides/current/'):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    settle()
    assert page.evaluate("effectRuns.filter(e => e.animation.id === 'nori-journey-light').length") == before_poll
    page.locator('#cancel-form [type=submit]').click()
    page.locator('#confirm-cancellation-form [type=submit]').click()
    expect(page.locator('#trip-content')).to_have_attribute('data-motion-scene', 'notice')
    expect(page.locator('.journey-flare')).to_have_count(0)
    page.locator('#close-trip').click()
    expect(page.locator('#booking-panel')).to_be_visible()
    context.close()

    touch = browser.new_context(viewport={'width':390, 'height':844}, has_touch=True, is_mobile=True)
    touch.add_cookies([{'name':'sessionid', 'value':sessions[rider.pk], 'url':base}])
    touch.route('**/*', intercept)
    mobile = touch.new_page()
    mobile.on('pageerror', lambda error: errors.append(str(error)))
    mobile.goto(base + '/')
    mobile.locator('.service-card[href*="vehicle=MOTO"]').tap()
    expect(mobile.locator('input[name=ride_choice][value=MOTO]')).to_be_checked()
    mobile.locator('.vehicle-option').filter(has=mobile.locator('input[value=XL]')).tap()
    expect(mobile.locator('input[name=ride_choice][value=XL]')).to_be_checked()
    expect(mobile.locator('.vehicle-halo')).to_have_count(1)
    mobile.emulate_media(reduced_motion='reduce')
    expect(mobile.locator('.vehicle-halo')).to_have_count(0)
    mobile.locator('.vehicle-option').filter(has=mobile.locator('input[value=STANDARD]')).tap()
    expect(mobile.locator('input[name=ride_choice][value=STANDARD]')).to_be_checked()
    expect(mobile.locator('.vehicle-halo')).to_have_count(0)
    mobile.locator('[data-tab=wallet]').tap()
    expect(mobile.locator('#tab-wallet')).to_be_visible()
    mobile.screenshot(path=str(output / 'wallet-mobile.png'), full_page=True)
    assert mobile.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    touch.close()
    # Actual driver actions persist the trip milestones before showing feedback.
    driving = browser.new_context(viewport={'width':1440, 'height':1800}, reduced_motion='no-preference')
    driving.add_cookies([{'name':'sessionid', 'value':sessions[driver.pk], 'url':base}])
    driving.route('**/*', intercept)
    driving.add_init_script(probe)
    trip = driving.new_page()
    trip.on('pageerror', lambda error: errors.append(str(error)))
    trip.goto(base + '/app/')
    expect(trip.locator('#connection-status')).to_have_text('Live updates connected')
    for action in ('arriving', 'arrived', 'start', 'complete'):
        with trip.expect_response('**/api/rides/*/actions/') as response:
            trip.locator(f'[data-ride-action="{action}"]').click()
        assert response.value.status == 200
    expect(trip.locator('#trip-content')).to_have_attribute('data-motion-scene', 'complete')
    trip.wait_for_function("effectRuns.some(e => e.node.classList.contains('journey-finish'))")
    trip.wait_for_function("document.getAnimations().every(a => a.playState !== 'running')")
    expect(trip.locator('.journey-flare')).to_have_count(0)
    expect(trip.locator('[data-payment=cash]')).to_be_enabled()
    trip.reload()
    expect(trip.locator('#trip-panel')).to_be_hidden()
    driving.close()
    assert not errors, errors
    assert not failed_responses, failed_responses
    print('Effects checks passed: pointer light, stable text/control geometry, artwork parallax, native mouse/keyboard/touch vehicle halos, real booking/cancellation and driver completion, unchanged polling, finite route/fare highlights, cleanup, reduced motion, forced colors, and 390/320px layouts; no JS errors or failed local assets.')


if __name__ == '__main__':
    from browser_experience_check import main
    main('effects')
