"""Campaign-to-receipt checks, cinematic states, reduced motion, and phone layouts."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path


def run_scenarios(browser, base, sessions, rider, driver, administrator):
    from django.db import connections
    from django.utils import timezone
    from drivers.models import DriverProfile
    from payments.models import Payment
    from playwright.sync_api import expect
    from rides.models import PromoCode, PromoUsage, Ride, ScheduledRide

    artifacts = Path(__file__).resolve().parents[1] / "artifacts" / "coupons"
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

    def page_for(user, reduced=False):
        context = browser.new_context(viewport={"width":1440, "height":1000}, reduced_motion="reduce" if reduced else "no-preference")
        context.add_cookies([{"name":"sessionid", "value":sessions[user.pk], "url":base}])
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
        page = context.new_page()
        page.set_default_timeout(20000)
        page.on("pageerror", lambda error: errors.append(f"{page.url}: {error.stack or error}"))
        return page

    def screenshots(page, name):
        for width in (1440, 390, 320):
            page.set_viewport_size({"width":width, "height":1000})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (name, width)
            page.evaluate("window.scrollTo({top:0, behavior:'instant'})")
            page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            page.wait_for_function("document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).every(a => a.playState !== 'running')")
            page.screenshot(path=str(artifacts / f"{name}-{width}.png"), full_page=True, animations="disabled")
        page.set_viewport_size({"width":1440, "height":1000})

    staff = page_for(administrator)
    staff.goto(base + "/operations/coupons/")
    staff.locator(".campaign-create summary").click()
    staff.locator("#id_code").fill("future25")
    staff.locator("#id_description").fill("Your next chapter, with a little extra saving.")
    staff.locator("#id_discount_percent").fill("25")
    staff.locator("#id_max_discount").fill("50")
    staff.locator("#id_min_fare").fill("100")
    staff.locator("#id_max_uses").fill("20")
    staff.locator("#id_is_public").check()
    staff.get_by_role("button", name="Create campaign").click()
    expect(staff.locator(".coupon-card")).to_contain_text("FUTURE25")
    screenshots(staff, "campaigns")
    database(lambda: PromoCode.objects.create(code="SECRET10", discount_flat=10))

    page = page_for(rider)
    page.goto(base + "/offers/")
    expect(page.locator(".coupon-grid")).not_to_contain_text("SECRET10")
    page.locator("#id_code").fill("secret10")
    page.get_by_role("button", name="Save coupon").click()
    expect(page.locator(".coupon-grid")).to_contain_text("SECRET10")
    screenshots(page, "wallet")
    page.locator(".coupon-card").filter(has_text="FUTURE25").get_by_role("link", name="Use coupon").click()
    expect(page.locator("#connection-status")).to_have_text("Live updates connected")
    page.locator("[data-recent-ride]").first.click()
    expect(page.locator("#pickup-label")).to_have_value("Banani")
    with page.expect_response(lambda r: "/api/rides/quotes/" in r.url and r.request.method == "POST") as response:
        page.locator("#quote-form [type=submit]").click()
    quote = response.value.json()
    discount = min(Decimal(quote["fare"]) * Decimal(".25"), Decimal("50")).quantize(Decimal(".01"))
    total = Decimal(quote["fare"]) - discount
    expect(page.locator("#promo-status")).to_contain_text("FUTURE25 applied")
    expect(page.locator("#quote-result")).to_have_attribute("data-motion-scene", "fare")
    expect(page.locator("#fare-amount-display")).to_have_attribute("data-motion-scene", "coupon")
    expect(page.locator("#fare-amount-display")).to_contain_text(str(total))
    page.locator("#remove-coupon").click()
    expect(page.locator("#fare-amount-display s")).to_have_count(0)
    page.locator("#promo-code-input").fill("FUTURE25")
    page.locator("#promo-code-input").press("Enter")
    expect(page.locator("#promo-status")).to_contain_text("FUTURE25 applied")
    screenshots(page, "fare")
    page.locator("#open-safety").click()
    expect(page.locator("#safety-dialog")).to_have_attribute("data-motion-scene", "dialog")
    page.keyboard.press("Escape")
    expect(page.locator("#safety-dialog")).not_to_be_visible()
    database(lambda: Ride.objects.filter(driver=driver, status="ACCEPTED").update(status="CANCELLED"))
    database(lambda: DriverProfile.objects.filter(user=driver).update(is_online=True, location_updated_at=timezone.now()))
    page.locator("#request-ride").click()
    expect(page.locator("#trip-content")).to_contain_text("Finding your driver")
    expect(page.locator("#trip-content")).to_have_attribute("data-motion-scene", "launch")
    expect(page.locator(".coupon-saving")).to_contain_text(str(discount))
    booked = database(lambda: Ride.objects.get(rider=rider, status="SEARCHING"))
    driver_page = page_for(driver)
    driver_page.goto(base + "/app/")
    expect(driver_page.locator("#offers-list")).to_contain_text(str(total))
    driver_page.locator('[data-action="accept"]').click()
    expect(driver_page.locator("#trip-content")).to_have_attribute("data-motion-scene", "milestone")
    for action in ("arriving", "arrived", "start", "complete"):
        driver_page.locator(f'[data-ride-action="{action}"]').click()
    expect(driver_page.locator("#trip-content")).to_have_attribute("data-motion-scene", "complete")
    driver_page.locator('[data-payment="cash"]').click()
    expect(driver_page.locator(".receipt")).to_contain_text("Paid")
    payment = database(lambda: Payment.objects.get(ride=booked))
    assert payment.amount == total
    assert payment.status == "PAID"
    page.goto(base + f"/app/rides/{booked.pk}/receipt/")
    expect(page.locator(".receipt-document")).to_contain_text("FUTURE25")
    expect(page.locator(".receipt-total")).to_contain_text(str(total))
    screenshots(page, "receipt")
    page.emulate_media(media="print")
    assert page.locator(".receipt-document").evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(255, 255, 255)"
    assert page.locator(".receipt-document").evaluate("e => getComputedStyle(e).backgroundImage") == "none"
    assert page.locator(".receipt-document").evaluate("e => getComputedStyle(e).boxShadow") == "none"
    page.screenshot(path=str(artifacts / "receipt-print.png"), full_page=True, animations="disabled")
    page.emulate_media(media="screen")

    # Scheduled/demo checkout uses the same agreed discounted total.
    page.goto(base + "/app/?coupon=SECRET10")
    page.locator("[data-recent-ride]").first.click()
    expect(page.locator("[data-recent-ride]").first).to_be_enabled()
    expect(page.locator("#pickup-label")).to_have_value("Banani")
    page.locator("#booking-type-select").select_option("SCHEDULE")
    page.locator("#quote-form [type=submit]").click()
    expect(page.locator("#promo-status")).to_contain_text("SECRET10 applied")
    page.locator("#payment-method").select_option("SSL_DEMO")
    page.locator("#request-ride").click()
    expect(page.locator("#demo-checkout-amount")).to_contain_text(str(Decimal(quote["fare"]) - 10))
    expect(page.locator("#demo-checkout")).to_have_attribute("data-motion-scene", "dialog")
    page.locator('[data-outcome="FAILED"]').click()
    expect(page.locator("#demo-checkout-status")).to_contain_text("failed")
    assert database(lambda: PromoUsage.objects.filter(promo__code="SECRET10").count()) == 0
    page.locator('[data-outcome="SUCCESS"]').click()
    expect(page.locator("#tab-history")).to_be_visible()
    expect(page.locator(".scheduled-card")).to_contain_text(str(Decimal(quote["fare"]) - 10))
    expect(page.locator("#tab-history")).to_have_attribute("data-motion-scene", "history")
    assert database(lambda: ScheduledRide.objects.filter(rider=rider, promo_usage__code_snapshot="SECRET10").count()) == 1

    # Persistent settings and OS reduced motion override all cinematic effects.
    page.bring_to_front()
    page.locator("#motion-mode").select_option('calm')
    expect(page.locator("html")).to_have_attribute("data-motion", "calm")
    page.locator("#motion-mode").select_option('off')
    expect(page.locator("html")).to_have_attribute("data-motion", "off")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-motion", "off")
    page.locator("[data-tab=wallet]").click()
    expect(page.locator("#tab-wallet")).to_be_visible()
    assert page.evaluate("document.getAnimations().length") == 0
    page.locator("#motion-mode").select_option('cinematic')
    expect(page.locator("html")).to_have_attribute("data-motion", "cinematic")
    page.emulate_media(reduced_motion="reduce")
    try:
        expect(page.locator("html")).to_have_attribute("data-motion", "off")
    except AssertionError:
        print(page.evaluate("""() => ({hidden:document.hidden,
          reduced:matchMedia('(prefers-reduced-motion: reduce)').matches,
          mode:window.NoriMotion?.mode(), renderedMode:document.documentElement.dataset.motion,
          animations:document.getAnimations().map(a => ({id:a.id, state:a.playState}))})"""), flush=True)
        raise
    page.reload()
    assert page.evaluate("document.getAnimations().length") == 0
    screenshots(page, "reduced-motion")

    staff.goto(base + "/operations/coupons/")
    card = staff.locator(".coupon-card").filter(has_text="FUTURE25")
    card.get_by_role("button", name="Pause campaign").click()
    expect(staff.locator(".coupon-card").filter(has_text="FUTURE25")).to_contain_text("Paused")
    page.goto(base + "/offers/")
    expect(page.locator(".coupon-card").filter(has_text="FUTURE25")).not_to_contain_text("Use coupon")
    # Public landing page and support share the same finish.
    page.goto(base + "/")
    screenshots(page, "home")
    assert not errors, errors
    for current in (page, staff, driver_page):
        current.context.close()
    print("Browser checks passed: campaigns, claims, net fares, payment rollback, reservation, receipt, cinematic states, motion settings, and 1440/390/320px layouts.")


if __name__ == "__main__":
    from browser_experience_check import main
    main("coupons")
