"""Regressions for location edits, stale fares, mobile focus, and notification recovery."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json


def run_scenarios(browser, base, sessions, rider, driver):
    from playwright.sync_api import expect

    output = Path(__file__).resolve().parents[1] / 'artifacts' / 'qc-regressions'
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    context = browser.new_context(viewport={'width':1440, 'height':1000}, reduced_motion='reduce')
    context.add_cookies([{'name':'sessionid', 'value':sessions[rider.pk], 'url':base}])

    def intercept(route):
        if route.request.url.startswith(base):
            route.continue_()
        elif 'tile.openstreetmap.org' in route.request.url:
            route.fulfill(content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#d5dfd9"/><path d="M0 60H256M0 190H256M60 0V256M190 0V256" stroke="#f8faf7" stroke-width="10"/></svg>')
        else:
            route.abort()
    context.route('**/*', intercept)

    def page_for(path='/app/'):
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base + path)
        if path == '/app/':
            expect(page.locator('[data-recent-ride]').first).to_be_visible()
        return page

    lookup_url = '**/api/rides/places/search/?q='

    def map_pick(page, kind, x=120, y=110):
        page.locator(f'[data-pick={kind}]').click()
        with page.expect_request(lookup_url):
            page.locator('#ride-map').click(position={'x':x, 'y':y})

    def fields(page):
        return page.evaluate("Object.fromEntries(new FormData(document.querySelector('#quote-form')))")

    def late_response(route, point, label='Old lookup result'):
        route.fulfill(content_type='application/json', body=json.dumps([{
            'label':label, 'address':label, 'latitude':point['pickup_latitude'], 'longitude':point['pickup_longitude'],
        }]))

    # Map labels replace a previously chosen address even when lookup fails.
    page = page_for()
    page.locator('[data-recent-ride]').first.click()
    expect(page.locator('#pickup-label')).to_have_value('Banani')
    delayed = []
    page.route(lookup_url, lambda route: delayed.append(route))
    map_pick(page, 'pickup')
    point = fields(page)
    expect(page.locator('#pickup-label')).to_have_value('Selected Pickup')
    assert point['pickup_latitude'] != '23.810300'
    delayed.pop().fulfill(status=503, content_type='application/json', body='{}')
    with page.expect_response('**/api/rides/quotes/') as response:
        page.locator('#quote-form [type=submit]').click()
    quote = response.value.json()
    assert quote['pickup_label'] == 'Selected Pickup'
    assert quote['pickup_latitude'] == point['pickup_latitude']

    # A typed address must win over a pending map lookup.
    map_pick(page, 'pickup', 180, 130)
    point = fields(page)
    page.locator('#pickup-label').fill('Dhanmondi Lake')
    for route in delayed:
        late_response(route, point)
    delayed.clear()
    expect(page.locator('#pickup-label')).to_have_value('Dhanmondi Lake')
    expect(page.locator('#pickup-latitude')).to_have_value('')

    # Two selections of the same point type can complete out of order.
    map_pick(page, 'pickup', 140, 120)
    earlier = fields(page)
    map_pick(page, 'pickup', 240, 150)
    latest = fields(page)
    assert earlier['pickup_latitude'] != latest['pickup_latitude']
    late_response(delayed[-1], latest, 'Latest landmark')
    expect(page.locator('#pickup-label')).to_have_value('Near Latest landmark')
    for route in delayed[:-1]:
        late_response(route, earlier)
    delayed.clear()
    expect(page.locator('#pickup-label')).to_have_value('Near Latest landmark')
    assert fields(page)['pickup_latitude'] == latest['pickup_latitude']

    # Swapping a route also cancels pending labels for the original endpoints.
    map_pick(page, 'pickup', 160, 140)
    point = fields(page)
    page.locator('#swap-route').click()
    swapped = fields(page)
    for route in delayed:
        late_response(route, point)
    delayed.clear()
    assert fields(page) == swapped
    page.unroute(lookup_url)
    page.close()

    # Tab through real mobile content, including the page-end contact link.
    mobile = page_for()
    mobile.set_viewport_size({'width':390, 'height':844})
    seen = set()
    for _ in range(65):
        mobile.keyboard.press('Tab')
        focus = mobile.evaluate('''() => {
          const e = document.activeElement, b = e.getBoundingClientRect();
          const hit = document.elementFromPoint(b.left+b.width/2, b.top+b.height/2);
          return {text:(e.getAttribute('aria-label') || e.textContent || e.name || '').trim(),
            covered:!!hit && !e.contains(hit) && !hit.contains(e) && !e.closest('label')?.contains(hit),
            quick:e.matches('[data-dest]'), contact:e.matches('.developer-whatsapp'),
            disclosure:e.matches('.quick-places-container > summary') && !e.parentElement.open};
        }''')
        if focus['disclosure']:
            mobile.keyboard.press('Enter')
        if focus['quick'] or focus['contact']:
            seen.add(focus['text'])
            assert not focus['covered'], focus
    assert 'Airport' in seen and 'Uttara' in seen, seen
    assert any('WhatsApp' in text for text in seen), seen
    mobile.screenshot(path=str(output / 'mobile-keyboard-focus.png'))
    mobile.close()

    # Hold the first notification fetch past its timeout; polling must recover
    # without releasing that request, reloading, or another user gesture.
    inbox = context.new_page()
    inbox.on('pageerror', lambda error: errors.append(str(error)))
    inbox.clock.install()
    pending = []
    attempts = []
    def summary(route):
        attempts.append(route.request.url)
        if len(attempts) == 1:
            pending.append(route)
        else:
            route.fulfill(content_type='application/json', body='{"unread_count":7}')
    inbox.route('**/api/notifications/summary/', summary)
    inbox.goto(base + '/')
    inbox.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    inbox.wait_for_timeout(500)
    assert len(attempts) == 1
    inbox.clock.fast_forward(21000)
    inbox.wait_for_timeout(100)
    inbox.clock.fast_forward(10000)
    expect(inbox.locator('#notification-bell')).to_have_attribute('aria-label', 'Notifications, 7 unread')
    assert len(attempts) >= 2
    # A late response from the timed-out fetch cannot replace the recovered count.
    pending[0].fulfill(content_type='application/json', body='{"unread_count":1}')
    expect(inbox.locator('#notification-bell')).to_have_attribute('aria-label', 'Notifications, 7 unread')
    inbox.unroute('**/api/notifications/summary/')
    inbox.close()

    # Finish initial loading after the driver has already opened and edited a
    # payout form. Startup must not navigate again and erase that draft.
    driver_context = browser.new_context(viewport={'width':1440, 'height':1000}, reduced_motion='reduce')
    driver_context.add_cookies([{'name':'sessionid', 'value':sessions[driver.pk], 'url':base}])
    driver_context.route('**/*', intercept)
    driver_page = driver_context.new_page()
    driver_page.on('pageerror', lambda error: errors.append(str(error)))
    startup = []
    payout_loads = []
    driver_page.route('**/api/notifications/summary/', lambda route: startup.append(route))
    driver_page.on('request', lambda request: payout_loads.append(request.url) if request.url.endswith('/api/drivers/payouts/') else None)
    driver_page.goto(base + '/app/')
    expect(driver_page.locator('#readiness-count')).to_contain_text('4 / 4')
    driver_page.locator('[data-tab=payouts]').click()
    expect(driver_page.locator('.payout-balance')).to_contain_text('170.00')
    driver_page.locator('#payout-request-form [name=amount]').fill('50')
    driver_page.locator('#payout-request-form [name=account_details]').fill('Test account 12345')
    assert startup
    for route in startup:
        route.fulfill(content_type='application/json', body='{"unread_count":0}')
    driver_page.unroute('**/api/notifications/summary/')
    driver_page.wait_for_load_state('networkidle')
    expect(driver_page.locator('#payout-request-form [name=amount]')).to_have_value('50')
    expect(driver_page.locator('#payout-request-form [name=account_details]')).to_have_value('Test account 12345')
    assert len(payout_loads) == 1
    driver_context.unroute_all(behavior='ignoreErrors')
    driver_context.close()

    # Complete a real booking only after getting a fare for the changed pickup.
    booking = page_for()
    booking.locator('[data-recent-ride]').first.click()
    expect(booking.locator('#pickup-label')).to_have_value('Banani')
    with booking.expect_response('**/api/rides/quotes/') as response:
        booking.locator('#quote-form [type=submit]').click()
    old_quote = response.value.json()
    expect(booking.locator('#request-ride')).to_be_enabled()
    delayed = []
    writes = []
    booking.on('request', lambda request: writes.append(request.post_data_json) if request.url == base + '/api/rides/' and request.method == 'POST' else None)
    booking.route(lookup_url, lambda route: delayed.append(route))
    map_pick(booking, 'pickup', 180, 130)
    changed = fields(booking)
    assert changed['pickup_latitude'] != old_quote['pickup_latitude']
    expect(booking.locator('#quote-result')).to_be_hidden()
    # Even a retained reference to the old confirmation control must be rejected.
    booking.locator('#request-ride').evaluate('(button) => button.click()')
    expect(booking.locator('#toast')).to_contain_text('Get a fresh fare')
    assert not writes
    with booking.expect_response('**/api/rides/quotes/') as response:
        booking.locator('#quote-form [type=submit]').click()
    fresh_quote = response.value.json()
    for route in delayed:
        late_response(route, changed)
    expect(booking.locator('#pickup-label')).to_have_value(fresh_quote['pickup_label'])
    booking.unroute(lookup_url)
    booking.locator('#payment-method').select_option('WALLET')
    expect(booking.locator('#payment-hint')).to_contain_text('Demo balance')
    expect(booking.locator('#request-ride')).to_have_text('Confirm Nori Wallet payment')
    booking.locator('#payment-method').select_option('SSL_DEMO')
    booking.locator('#request-ride').click()
    expect(booking.locator('#demo-checkout')).to_be_visible()
    booking.locator('#close-demo-checkout').click()
    booking.locator('#quote-invoice').click()
    expect(booking.get_by_role('heading', name='Unpaid fare invoice')).to_be_visible()
    expect(booking.locator('#demo-checkout')).to_be_hidden()
    booking.locator('.invoice-checkout button[type=submit]').click()
    expect(booking.locator('#demo-checkout')).to_be_visible()
    booking.locator('#demo-checkout input[value=NAGAD]').check()
    assert not writes
    with booking.expect_response('**/api/rides/') as response:
        booking.locator('#demo-checkout [data-outcome=SUCCESS]').click()
    assert response.value.status == 201
    ride = response.value.json()
    assert len(writes) == 1 and writes[0]['quote_id'] == fresh_quote['id']
    assert writes[0]['demo_channel'] == 'NAGAD'
    expect(booking.get_by_role('link', name='View receipt')).to_be_visible()
    assert ride['quote']['pickup_latitude'] == changed['pickup_latitude']
    def stored_route():
        from django.db import close_old_connections
        from rides.models import Ride
        try:
            quote = Ride.objects.select_related('quote').get(pk=ride['id']).quote
            return str(quote.pickup_latitude), quote.pickup_label
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(stored_route).result() == (changed['pickup_latitude'], fresh_quote['pickup_label'])

    # A late refresh of a cancelled trip must not reopen it after dismissal.
    booking.locator('#cancel-form [type=submit]').click()
    with booking.expect_response(f'**/api/rides/{ride["id"]}/actions/') as response:
        booking.locator('#confirm-cancellation-form [type=submit]').click()
    cancelled = response.value.json()
    expect(booking.locator('#close-trip')).to_be_visible()
    late_trips = []
    detail_url = f'**/api/rides/{ride["id"]}/'
    booking.route(detail_url, lambda route: late_trips.append(route))
    with booking.expect_request(detail_url):
        booking.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    booking.locator('#close-trip').click()
    expect(booking.locator('#booking-panel')).to_be_visible()
    with booking.expect_request('**/api/notifications/summary/'):
        for route in late_trips:
            route.fulfill(content_type='application/json', body=json.dumps(cancelled))
    expect(booking.locator('#booking-panel')).to_be_visible()
    expect(booking.locator('#trip-panel')).to_be_hidden()
    booking.unroute(detail_url)
    assert not errors, errors
    for tab in context.pages:
        tab.unroute_all(behavior='ignoreErrors')
    context.unroute_all(behavior='ignoreErrors')
    context.close()
    print('QC regressions passed: immediate fare invalidation, location labels, typed edits, out-of-order lookups, swapped routes, mobile keyboard focus, notification timeout recovery, startup draft preservation, stored booking coordinates, and cancelled-trip dismissal during refresh.')


if __name__ == '__main__':
    from browser_experience_check import main
    main('qc_regressions')
