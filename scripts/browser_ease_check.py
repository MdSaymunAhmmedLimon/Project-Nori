"""Verify route recovery, focused maps, quick replies, and quiet live updates."""
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def run_scenarios(browser, base, sessions, rider, driver, live_rider):
    from playwright.sync_api import expect

    output = Path(__file__).resolve().parents[1] / 'artifacts' / 'ease'
    output.mkdir(parents=True, exist_ok=True)
    errors, requests, contexts = [], [], []

    def page_for(user, mobile=False):
        context = browser.new_context(viewport={'width':390 if mobile else 1440, 'height':844 if mobile else 1050},
                                      has_touch=mobile, is_mobile=mobile)
        contexts.append(context)
        context.add_cookies([{'name':'sessionid', 'value':sessions[user.pk], 'url':base}])
        def intercept(route):
            if route.request.url.startswith(base):
                route.continue_()
            elif 'tile.openstreetmap.org' in route.request.url:
                route.fulfill(content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#d7e3db"/><path d="M0 60H256M0 190H256M60 0V256M190 0V256" stroke="white" stroke-width="12"/></svg>')
            else:
                route.abort()
        context.route('**/*', intercept)
        page = context.new_page()
        page.set_default_timeout(20000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: requests.append((page, request.method, request.url)))
        page.goto(base + '/app/')
        expect(page.locator('#connection-status')).to_have_text('Live updates connected')
        return page

    def route_values(page):
        return page.locator('#quote-form').evaluate('form => Object.fromEntries([...new FormData(form)].filter(([key]) => key.endsWith("_label") || key.endsWith("_latitude") || key.endsWith("_longitude") || key === "vehicle_class"))')

    def copy_recent(page):
        page.locator('[data-recent-ride]').first.click()
        expect(page.locator('#destination-label')).to_have_value('Gulshan 2 Circle')
        expect(page.locator('[data-recent-ride]').first).to_be_enabled()

    page = page_for(rider)
    page.locator('#pickup-label').fill('Banani')
    expect(page.locator('#pickup-places button').first).to_be_visible()
    page.locator('#pickup-label').press('Escape')
    page.locator('#booking-panel h2').click()
    page.locator('#pickup-label').click()
    expect(page.locator('#pickup-places button').first).to_be_visible()
    lookups = [url for owner, method, url in requests if owner == page and '/places/search/' in url and parse_qs(urlsplit(url).query).get('q') == ['Banani']]
    assert len(lookups) == 1, lookups
    page.locator('#pickup-label').press('Escape')

    copy_recent(page)
    page.locator('[name=ride_choice][value=COMFORT]').check()
    page.locator('#add-booking-stop').click()
    page.locator('#stop-search').fill('Dhanmondi')
    page.locator('#stop-search-results .command-option').first.click()
    expect(page.locator('#booking-stops-list li')).to_have_count(1)
    before = route_values(page)
    stop = page.locator('#booking-stops-list strong').inner_text()
    page.locator('#quote-form [type=submit]').click()
    expect(page.locator('#request-ride')).to_be_enabled()
    page.locator('#clear-route').click()
    expect(page.locator('#pickup-label')).to_have_value('')
    expect(page.locator('#quote-result')).to_be_hidden()
    expect(page.locator('#booking-stops-list li')).to_have_count(0)
    page.locator('#undo-route-clear').click()
    assert route_values(page) == before
    expect(page.locator('#booking-stops-list strong')).to_have_text(stop)
    expect(page.locator('#quote-result')).to_be_hidden()
    expect(page.locator('#route-recovery')).to_contain_text('fresh fare')
    page.reload()
    expect(page.locator('#route-recovery')).to_contain_text('Welcome back')
    assert route_values(page) == before
    expect(page.locator('#booking-stops-list strong')).to_have_text(stop)
    expect(page.locator('#quote-result')).to_be_hidden()
    page.locator('#booking-panel').screenshot(path=str(output / 'route-recovery.png'), animations='disabled')

    # Map uses the original Leaflet instance and returns focus on Escape.
    page.evaluate('window.originalMapNode = document.querySelector("#ride-map")')
    page.locator('#expand-map').click()
    expect(page.locator('#map-focus-dialog')).to_be_visible()
    assert page.evaluate('window.originalMapNode === document.querySelector("#map-focus-dialog #ride-map")')
    expect(page.locator('#close-map-focus')).to_be_focused()
    page.screenshot(path=str(output / 'expanded-map.png'), animations='disabled')
    page.keyboard.press('Escape')
    expect(page.locator('#map-focus-dialog')).to_be_hidden()
    expect(page.locator('#expand-map')).to_be_focused()
    expect(page.locator('.ride-map-column #ride-map')).to_have_count(1)
    assert route_values(page) == before

    # Editing after reset retires Undo, so it cannot overwrite a new route.
    page.locator('#clear-route').click()
    page.locator('#pickup-label').fill('New pickup')
    expect(page.locator('#route-recovery')).to_be_hidden()
    copy_recent(page)
    page.evaluate('''() => {
      const key = Object.keys(sessionStorage).find(key => key.startsWith('booking-route:'));
      const draft = JSON.parse(sessionStorage.getItem(key));
      draft.savedAt = Date.now() - 86400001;
      sessionStorage.setItem(key, JSON.stringify(draft));
    }''')
    # A second tab in the same context gets a copied, expired draft. Avoid the
    # original page's pagehide handler deliberately refreshing its live draft.
    expired = page.context.new_page()
    expired.on('pageerror', lambda error: errors.append(str(error)))
    saved = page.evaluate('JSON.stringify(sessionStorage)')
    expired.add_init_script('Object.entries(' + saved + ').forEach(([key, value]) => sessionStorage.setItem(key, value));')
    expired.goto(base + '/app/')
    expect(expired.locator('#connection-status')).to_have_text('Live updates connected')
    expect(expired.locator('#pickup-label')).to_have_value('')
    expect(expired.locator('#route-recovery')).to_be_hidden()

    live = page_for(live_rider)
    live.locator('[data-tab=account]').click()
    expect(live.locator('#active-trip-shortcut')).to_contain_text('Your driver is assigned')
    expect(live.locator('#active-trip-destination')).to_have_text('To Gulshan 2 Circle')
    live.locator('#expand-map').click()
    expect(live.locator('#map-focus-dialog')).to_be_visible()
    live.locator('#close-map-focus').click()
    expect(live.locator('#tab-account')).to_be_visible()
    live.locator('#open-active-trip').click()
    expect(live.locator('#trip-panel')).to_be_focused()
    expect(live.locator('#active-trip-shortcut')).to_be_hidden()
    live.locator('#open-trip-messages').click()
    live.locator('#trip-chat-input').fill('By the gate.')
    live.locator('.reply-chip').first.click()
    message = "By the gate. I'm at the pickup point."
    expect(live.locator('#trip-chat-input')).to_have_value(message)
    writes = lambda: [url for owner, method, url in requests if owner == live and method == 'POST' and url.endswith('/messages/')]
    assert not writes()
    live.locator('#trip-chat-form [type=submit]').click()
    expect(live.locator('#trip-chat-log')).to_contain_text(message)
    expect(live.locator('#trip-chat-input')).to_have_value('')
    assert not live.locator('#trip-chat-input').evaluate('e => e.matches(":user-invalid")')
    assert len(writes()) == 1
    driving = page_for(driver)
    expect(driving.locator('#trip-chat-log')).to_contain_text(message)
    expect(driving.locator('.reply-chip').first).to_have_text("I'm on my way.")
    live.locator('#trip-chat-panel').screenshot(path=str(output / 'quick-replies.png'), animations='disabled')

    # Unchanged live locations should not start another interpolation loop.
    live.wait_for_timeout(700)
    live.evaluate('''() => {
      window.markerMoves = 0;
      const original = L.Marker.prototype.setLatLng;
      L.Marker.prototype.setLatLng = function(...args) { window.markerMoves++; return original.apply(this, args); };
    }''')
    with live.expect_response('**/api/notifications/summary/'):
        live.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    live.wait_for_timeout(700)
    assert live.evaluate('window.markerMoves') == 0
    live.locator('#cancel-form [type=submit]').click()
    live.locator('#confirm-cancellation-form [type=submit]').click()
    expect(live.locator('#close-trip')).to_be_visible()
    expect(live.locator('#chat-quick-replies')).to_be_hidden()

    phone = page_for(rider, mobile=True)
    copy_recent(phone)
    phone.locator('#booking-sheet-toggle').tap()
    expect(phone.locator('#ride-sheet-content')).to_be_hidden()
    phone.locator('#booking-sheet-toggle').tap()
    expect(phone.locator('#ride-sheet-content')).to_be_visible()
    phone.emulate_media(reduced_motion='reduce')
    expect(phone.locator('html')).to_have_attribute('data-motion', 'off')
    phone.locator('#expand-map').tap()
    expect(phone.locator('#map-focus-dialog')).to_be_visible()
    for width in (390, 320):
        phone.set_viewport_size({'width':width, 'height':844})
        assert phone.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        expect(phone.locator('#close-map-focus')).to_be_in_viewport()
        phone.screenshot(path=str(output / f'map-mobile-{width}.png'))
    phone.locator('#close-map-focus').tap()
    expect(phone.locator('#map-focus-dialog')).to_be_hidden()
    expect(phone.locator('#destination-label')).to_have_value('Gulshan 2 Circle')
    phone.locator('#quote-form [type=submit]').click()
    expect(phone.locator('#request-ride')).to_be_enabled()
    phone.locator('#request-ride').click()
    expect(phone.locator('#trip-content')).to_contain_text('Finding your driver')
    phone.locator('#cancel-form [type=submit]').click()
    phone.locator('#confirm-cancellation-form [type=submit]').click()
    expect(phone.locator('#close-trip')).to_be_visible()
    phone.locator('[data-tab=account]').click()
    expect(phone.locator('#active-trip-shortcut')).to_be_hidden()
    assert not errors, errors
    for context in contexts:
        context.close()
    print('Ease checks passed: cached location suggestions, clear/undo with stops and fresh fares, draft restore/expiry, expanded map and focus restoration, active-trip shortcut, editable quick replies delivered once, zero marker updates for unchanged GPS, mobile booking/cancellation, reduced motion, and 390/320px layouts.')


if __name__ == '__main__':
    from browser_experience_check import main
    main('ease')
