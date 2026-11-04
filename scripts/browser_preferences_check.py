"""Verify saved preferences, booking snapshots and driver privacy in Edge/Chromium.

Run: .venv/Scripts/python.exe scripts/browser_preferences_check.py
Uses the disposable database and local router from browser_experience_check.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path


def run_scenarios(browser, base, sessions, rider, driver, live):
    from django.db import connections
    from django.utils import timezone
    from playwright.sync_api import expect
    from drivers.models import DriverProfile
    from rides.models import Ride, ScheduledRide

    artifacts = Path(__file__).resolve().parents[1] / "artifacts" / "preferences"
    artifacts.mkdir(parents=True, exist_ok=True)
    errors = []

    def database(callback):
        def run():
            try:
                return callback()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(run).result()

    database(lambda: Ride.objects.filter(pk=live.pk).update(status="CANCELLED"))
    database(lambda: DriverProfile.objects.filter(user=driver).update(is_online=True, location_updated_at=timezone.now()))

    def page_for(user, *, fail_preferences=False):
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "sessionid", "value": sessions[user.pk], "url": base}])
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
        if fail_preferences:
            def fail_once(route):
                context.unroute("**/api/rides/preferences/", fail_once)
                route.fulfill(status=503, content_type="application/json", body='{"detail":"Temporary failure"}')
            context.route("**/api/rides/preferences/", fail_once)
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base + "/app/")
        return page

    def screenshot(page, name):
        for width in (1440, 390, 320):
            page.set_viewport_size({"width": width, "height": 1000})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (name, width)
            page.screenshot(path=str(artifacts / f"{name}-{width}.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})

    page = page_for(rider, fail_preferences=True)
    expect(page.locator("#retry-ride-preferences")).to_be_visible()
    expect(page.locator("#booking-pickup-note")).to_be_disabled()
    page.locator("#retry-ride-preferences").click()
    expect(page.locator("#booking-pickup-note")).to_be_enabled()
    page.locator("#booking-preferences summary").click()
    page.locator("[data-tab=account]").click()
    form = page.locator("#ride-defaults-form")
    form.locator("[name=quiet_ride]").check()
    form.locator("[name=help_with_luggage]").check()
    form.locator("[type=submit]").click()
    expect(page.locator("#ride-defaults-status")).to_contain_text("saved for future bookings")
    page.reload()
    expect(page.locator("#tab-account")).to_be_visible()
    page.locator("[data-tab=ride]").click()
    expect(page.locator("#booking-quiet-ride")).to_be_checked()
    expect(page.locator("#booking-help-with-luggage")).to_be_checked()
    page.locator("[data-recent-ride]").first.click()
    expect(page.locator("[data-recent-ride]").first).to_be_enabled()
    expect(page.locator("#pickup-label")).to_have_value("Banani")
    expect(page.locator("#destination-label")).to_have_value("Gulshan 2 Circle")
    page.locator("#booking-preferences summary").click()
    note = 'Main entrance <img src=x onerror="window.noteExecuted=true">'
    page.locator("#booking-pickup-note").fill(note)
    page.locator("#quote-form [type=submit]").click()
    expect(page.locator("#booking-preferences-preview")).to_contain_text(note)
    expect(page.locator("#booking-preferences-preview img")).to_have_count(0)
    assert note not in page.evaluate("JSON.stringify(sessionStorage)")
    # Preference edits update the preview without discarding a valid road quote.
    page.locator("#booking-help-with-luggage").uncheck()
    expect(page.locator("#request-ride")).to_be_enabled()
    expect(page.locator("#booking-preferences-preview")).not_to_contain_text("Help with luggage")
    screenshot(page, "booking-preferences")
    page.locator("#request-ride").click()
    expect(page.locator("#trip-content .trip-preferences")).to_contain_text(note)
    assert not page.evaluate("Boolean(window.noteExecuted)")
    booked = database(lambda: Ride.objects.get(rider=rider, status="SEARCHING"))
    assert booked.ride_preferences == {"pickup_note": note, "quiet_ride": True, "help_with_luggage": False}
    driver_page = page_for(driver)
    expect(driver_page.locator("#offers-list")).not_to_contain_text(note)
    driver_page.locator('[data-action="accept"]').click()
    expect(driver_page.locator("#trip-content .trip-preferences")).to_contain_text(note)
    expect(driver_page.locator("#trip-content img")).to_have_count(0)
    screenshot(driver_page, "driver-pickup")
    for action in ("arriving", "arrived", "start", "complete"):
        driver_page.locator(f'[data-ride-action="{action}"]').click()
    expect(driver_page.locator("#trip-content .trip-preferences")).to_have_count(0)
    # Rider history retains their snapshot; the driver's terminal response hides it.
    page.goto(base + f"/app/?ride={booked.pk}")
    expect(page.locator("#trip-content .trip-preferences")).to_contain_text(note)
    page.locator("#close-trip").click()
    page.locator("#booking-preferences summary").click()
    expect(page.locator("#booking-pickup-note")).to_have_value("")
    expect(page.locator("#booking-help-with-luggage")).to_be_checked()
    page.locator("#pickup-label").fill("Banani")
    page.locator("#destination-label").fill("Gulshan 2 Circle")
    page.locator("#booking-pickup-note").fill("Airport entrance, gate 3")
    page.locator("#booking-type-select").select_option("SCHEDULE")
    # Match the browser's local timezone, as the product requires.
    tomorrow = page.evaluate("() => { const d = new Date(Date.now() + 86400000); const pad = n => String(n).padStart(2, '0'); return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`; }")
    page.locator("#schedule-datetime").fill(tomorrow)
    page.locator("#quote-form [type=submit]").click()
    page.locator("#request-ride").click()
    expect(page.locator(".scheduled-card .trip-preferences")).to_contain_text("Airport entrance, gate 3")
    screenshot(page, "reservation-preferences")
    reservation = database(lambda: ScheduledRide.objects.get(rider=rider, ride__isnull=True))
    page.locator("[data-tab=account]").click()
    page.locator("#clear-ride-defaults").click()
    expect(page.locator("#ride-defaults-status")).to_contain_text("Saved preferences cleared")
    page.reload()
    expect(page.locator("#booking-quiet-ride")).not_to_be_checked()
    database(lambda: ScheduledRide.objects.filter(pk=reservation.pk).update(scheduled_for=timezone.now() - timedelta(seconds=1)))
    database(lambda: DriverProfile.objects.filter(user=driver).update(location_updated_at=timezone.now()))
    page.reload()
    expect(page.locator("#trip-content .trip-preferences")).to_contain_text("Airport entrance, gate 3")
    expect(page.locator("#trip-content .trip-preferences")).to_contain_text("A quieter ride")
    driver_page.reload()
    driver_page.locator('[data-action="accept"]').click()
    expect(driver_page.locator("#trip-content .trip-preferences")).to_contain_text("Airport entrance, gate 3")
    assert database(lambda: Ride.objects.get(pk=ScheduledRide.objects.get(pk=reservation.pk).ride_id).ride_preferences) == reservation.ride_preferences
    assert not errors, errors
    print("PASS: preference load failure/retry, saved defaults/reload/clear, quote preview, escaped notes, immediate booking, driver acceptance/privacy, reservation snapshot/dispatch, desktop and 390/320px mobile; no browser errors.")


if __name__ == "__main__":
    from browser_experience_check import main
    main(scenario="preferences")
