"""Real booking UI, mobile sheet, private photos, and loading/recovery states."""
from io import BytesIO
from pathlib import Path


def run_scenarios(browser, base, sessions, rider, driver, live_rider):
    from PIL import Image
    from playwright.sync_api import expect

    output = Path(__file__).resolve().parents[1] / 'artifacts' / 'visual'
    output.mkdir(parents=True, exist_ok=True)
    errors = []

    def context_for(user, mobile=False):
        context = browser.new_context(viewport={'width':390 if mobile else 1440, 'height':844 if mobile else 1050},
                                      is_mobile=mobile, has_touch=mobile, reduced_motion='reduce')
        context.add_cookies([{'name':'sessionid', 'value':sessions[user.pk], 'url':base}])
        def route(request):
            if request.request.url.startswith(base):
                request.continue_()
            elif 'tile.openstreetmap.org' in request.request.url:
                request.fulfill(content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#e1e7df"/><path d="M0 64H256M0 190H256M64 0V256M190 0V256" stroke="#fff" stroke-width="12"/><text x="80" y="110" fill="#435347" font-size="12">City map fixture</text></svg>')
            else:
                request.abort()
        context.route('**/*', route)
        context.on('page', lambda page: page.on('pageerror', lambda error: errors.append(str(error))))
        return context

    context = context_for(rider)
    page = context.new_page()
    page.goto(base + '/')
    expect(page.locator('.hero .top-riders')).to_have_count(0)
    expect(page.locator('.community-section .top-riders')).to_be_visible()
    page.screenshot(path=str(output / 'home-desktop.png'), full_page=True)
    page.goto(base + '/app/')
    expect(page.locator('#connection-status')).to_have_text('Live updates connected')
    expect(page.locator('[data-recent-ride]').first).to_be_visible()
    page.screenshot(path=str(output / 'booking-desktop.png'), full_page=True)
    expect(page.locator('.quick-places-container')).not_to_have_attribute('open', '')
    page.locator('.quick-places-container summary').click()
    page.locator('[data-dest="Gulshan 2 Circle"]').click()
    expect(page.locator('#destination-label')).to_have_value('Gulshan 2 Circle')

    held = []
    page.route('**/api/rides/?page=1&', lambda route: held.append(route))
    page.locator('[data-tab=history]').click()
    expect(page.locator('#history-list')).to_have_attribute('aria-busy', 'true')
    expect(page.locator('#history-list .loading-state')).to_be_visible()
    assert held
    held[0].fulfill(content_type='application/json', body='{"results":[],"count":0,"next":null,"previous":null}')
    expect(page.locator('#history-list .loading-state')).to_have_count(0)
    expect(page.locator('#history-list')).not_to_have_attribute('aria-busy', 'true')
    expect(page.locator('#history-list')).to_contain_text('Your journey starts here.')
    page.locator('[data-empty-action=ride]').click()
    expect(page.locator('#tab-ride')).to_be_visible()
    page.unroute('**/api/rides/?page=1&')

    # Upload a real image and verify the assigned rider gets the normalized portrait.
    driving = context_for(driver)
    driver_page = driving.new_page()
    driver_page.goto(base + '/app/#account')
    expect(driver_page.locator('#tab-account')).to_be_visible()
    image = BytesIO()
    Image.new('RGB', (360, 240), '#63958b').save(image, format='PNG')
    driver_page.locator('#profile-photo-file').set_input_files({'name':'portrait.png', 'mimeType':'image/png', 'buffer':image.getvalue()})
    driver_page.locator('#profile-photo-form [type=submit]').click()
    expect(driver_page.locator('#profile-photo-status')).to_contain_text('Photo saved')
    expect(driver_page.locator('#profile-photo-preview img')).to_be_visible()
    driver_page.reload()
    expect(driver_page.locator('#profile-photo-preview img')).to_have_count(1)
    travelling = context_for(live_rider)
    live = travelling.new_page()
    live.goto(base + '/app/')
    expect(live.locator('.trip-person .person-avatar img')).to_be_visible()
    expect(live.locator('#partner-eta')).to_contain_text('to pickup')
    expect(live.locator('.vehicle-plate')).to_contain_text('CAR-KARIM')
    live.locator('#open-trip-messages').click()
    expect(live.locator('#trip-chat-input')).to_be_focused()
    live.locator('.trip-person').screenshot(path=str(output / 'driver-card.png'))
    driver_page.locator('#remove-profile-photo').click()
    expect(driver_page.locator('#profile-photo-preview img')).to_have_count(0)
    live.reload()
    expect(live.locator('.trip-person .person-avatar img')).to_have_count(0)
    expect(live.locator('.trip-person .person-avatar')).to_have_text('K')

    mobile_context = context_for(rider, mobile=True)
    phone = mobile_context.new_page()
    phone.goto(base + '/')
    phone.screenshot(path=str(output / 'home-mobile.png'), full_page=True)
    phone.goto(base + '/app/')
    expect(phone.locator('#connection-status')).to_have_text('Live updates connected')
    phone.screenshot(path=str(output / 'mobile-start.png'))
    phone.locator('[data-booking-layout]').scroll_into_view_if_needed()
    expect(phone.locator('#booking-sheet-toggle')).to_be_visible()
    phone.locator('#booking-sheet-toggle').tap()
    expect(phone.locator('#ride-sheet-content')).to_be_hidden()
    phone.locator('#booking-sheet-toggle').focus()
    phone.keyboard.press('Enter')
    expect(phone.locator('#ride-sheet-content')).to_be_visible()
    # Real touch input also generates pointer/click events; ensure a swipe does
    # not toggle twice and the following tap remains usable.
    touch = mobile_context.new_cdp_session(phone)
    def swipe_handle(distance):
        phone.locator('#booking-sheet-toggle').scroll_into_view_if_needed()
        box = phone.locator('#booking-sheet-toggle').bounding_box()
        x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        touch.send('Input.dispatchTouchEvent', {'type':'touchStart', 'touchPoints':[{'x':x, 'y':y}]})
        for step in range(1, 5):
            touch.send('Input.dispatchTouchEvent', {'type':'touchMove', 'touchPoints':[{'x':x, 'y':y + distance * step / 4}]})
        touch.send('Input.dispatchTouchEvent', {'type':'touchEnd', 'touchPoints':[]})
    swipe_handle(60)
    expect(phone.locator('#ride-sheet-content')).to_be_hidden()
    phone.locator('#booking-sheet-toggle').tap()
    expect(phone.locator('#ride-sheet-content')).to_be_visible()
    phone.locator('#booking-sheet-toggle').tap()
    swipe_handle(-60)
    expect(phone.locator('#ride-sheet-content')).to_be_visible()
    touch.detach()
    # GPS failures must remain visible even in the compact mobile map controls.
    mobile_context.grant_permissions(['geolocation'])
    mobile_context.set_geolocation({'latitude':23.81, 'longitude':90.41, 'accuracy':15})
    phone.locator('#device-location').click()
    expect(phone.locator('#device-location')).to_have_attribute('aria-pressed', 'true')
    mobile_context.set_geolocation(None)
    expect(phone.locator('#device-location-status')).to_have_attribute('data-error', 'true')
    expect(phone.locator('#device-location-status')).to_contain_text('unavailable')
    assert phone.locator('#device-location-status').evaluate('e => getComputedStyle(e).clipPath === "none" && e.getBoundingClientRect().height > 10')
    phone.locator('#device-location').click()
    expect(phone.locator('#device-location-status')).to_have_attribute('data-error', 'false')
    phone.locator('#pickup-label').fill('Banani')
    phone.locator('#booking-sheet-toggle').tap()
    phone.locator('#booking-sheet-toggle').tap()
    expect(phone.locator('#pickup-label')).to_have_value('Banani')
    phone.locator('[data-pick=destination]').click()
    expect(phone.locator('#ride-sheet-content')).to_be_hidden()
    phone.locator('#ride-map').click(position={'x':160, 'y':200})
    expect(phone.locator('#ride-sheet-content')).to_be_visible()
    phone.locator('[data-recent-ride]').first.click()
    expect(phone.locator('#destination-label')).to_have_value('Gulshan 2 Circle')
    expect(phone.locator('[data-recent-ride]').first).to_be_enabled()
    phone.screenshot(path=str(output / 'mobile-booking.png'))
    try:
        with phone.expect_response('**/api/rides/quotes/') as quote:
            phone.locator('#quote-form [type=submit]').click()
        assert quote.value.status == 201
    except Exception:
        print(phone.locator('#quote-form').evaluate('(form) => [...form.elements].map(e => ({name:e.name, value:e.type === "password" ? "" : e.value, disabled:e.disabled, validation:e.validationMessage}))'), flush=True)
        phone.screenshot(path=str(output / 'mobile-booking-error.png'))
        raise
    expect(phone.locator('#request-ride')).to_be_enabled()
    expect(phone.locator('.map-caption')).to_be_in_viewport()
    phone.locator('#ride-sheet-content').hover()
    phone.mouse.wheel(0, 1600)
    expect(phone.locator('#request-ride')).to_be_in_viewport()
    expect(phone.locator('.map-caption')).to_be_in_viewport()
    for width in (390, 320):
        phone.set_viewport_size({'width':width, 'height':844})
        assert phone.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        expect(phone.locator('#request-ride')).to_be_in_viewport()
        phone.screenshot(path=str(output / f'mobile-fare-{width}.png'))
    phone.locator('#request-ride').click()
    expect(phone.locator('#trip-content')).to_contain_text('Finding your driver')
    phone.locator('#cancel-form [type=submit]').click()
    phone.locator('#confirm-cancellation-form [type=submit]').click()
    expect(phone.locator('#close-trip')).to_be_visible()
    phone.locator('#close-trip').click()
    expect(phone.locator('#booking-panel')).to_be_visible()
    phone.locator('#booking-sheet-toggle').tap()
    phone.set_viewport_size({'width':1000, 'height':900})
    expect(phone.locator('#ride-sheet-content')).to_be_visible()
    assert not errors, errors
    for item in (context, driving, travelling, mobile_context):
        item.close()
    print('Visual checks passed: homepage hierarchy, photo upload/removal, assigned-driver ETA, loading and empty states, keyboard/touch/swipe sheet, visible GPS errors, preserved map and route, mobile booking/cancellation, and 390/320px overflow.')


if __name__ == '__main__':
    from browser_experience_check import main
    main('visual')
