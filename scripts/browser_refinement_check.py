"""Verify accurate tables, native submit guards, and safe chat retries."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor


def run_scenarios(browser, base, sessions, rider, admin, live_rider, live, completed):
    from django.contrib.auth import get_user_model
    from django.db import connections
    from playwright.sync_api import expect
    from rides.models import PromoCode, PromoUsage, RideMessage

    artifacts = Path(__file__).resolve().parents[1] / "artifacts" / "refinement"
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

    def seed_discount():
        promo = PromoCode.objects.create(code="CITY25", discount_flat=25)
        PromoUsage.objects.create(promo=promo, rider=rider, ride=completed, discount_applied=25, code_snapshot=promo.code)
        # Keep the settled payment consistent with this discounted fixture.
        completed.payment.amount = 175
        completed.payment.save(update_fields=["amount"])
    database(seed_discount)

    def page_for(user):
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "sessionid", "value": sessions[user.pk], "url": base}])
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
        context.add_init_script("""window.addEventListener('pagereveal', event => {
          window.pageTransitionSeen = Boolean(event.viewTransition);
        }); window.addEventListener('pageswap', event => {
          sessionStorage.setItem('transition-outgoing', String(Boolean(event.viewTransition)));
        });""")
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    page = page_for(admin)
    page.goto(base + "/operations/rides/")
    row = page.locator("tbody tr").filter(has_text=str(completed.pk)[:8])
    expect(row.locator(".data-number strong")).to_have_text("BDT 175.00")
    expect(row).to_contain_text("Saved BDT 25.00")
    expect(row).to_contain_text("Paid")
    expect(page.locator(".data-summary")).to_contain_text("1–2 of 2 results")
    for width in (1440, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 1000})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), width
        region = page.get_by_role("region", name="Ride activity, scroll for more columns")
        region.focus()
        expect(region).to_be_focused()
        region.evaluate("node => node.blur()")
        page.screenshot(path=str(artifacts / f"ride-records-{width}.png"), full_page=True, animations="disabled")
    page.set_viewport_size({"width": 1440, "height": 1000})
    # A real cross-document link, with a browser-native view transition if supported.
    page.get_by_role("link", name="Users", exact=True).click()
    expect(page).to_have_url(base + "/operations/users/")
    if page.evaluate("'onpagereveal' in window"):
        page.wait_for_function("window.pageTransitionSeen !== undefined")
        assert page.evaluate("window.pageTransitionSeen"), page.evaluate("""({
          agent:navigator.userAgent, motion:document.documentElement.dataset.motion,
          outgoing:sessionStorage.getItem('transition-outgoing'),
          reduced:matchMedia('(prefers-reduced-motion: reduce)').matches,
          rules:[...document.styleSheets].flatMap(s => [...s.cssRules]).filter(r => r.cssText.includes('@view-transition')).map(r => r.cssText)
        })""")

    account = database(lambda: get_user_model().objects.create_user(username="submit_check", email="submit-check@example.com"))
    page.goto(base + "/operations/users/?q=submit_check")
    posts = []
    page.on("request", lambda request: posts.append(request.post_data) if request.method == "POST" and "/access/" in request.url else None)
    # Two synchronous submits also model Enter followed by an immediate click.
    result = page.locator("tbody form").evaluate("""form => {
      const button = form.querySelector('button');
      form.requestSubmit(button); form.requestSubmit(button);
      return {busy:button.getAttribute('aria-busy'), disabled:button.disabled,
        action:new FormData(form, button).get('action')};
    }""")
    assert result == {"busy": "true", "disabled": False, "action": "deactivate"}, result
    page.wait_for_url(base + "/operations/users/")
    database(account.refresh_from_db)
    assert not account.is_active and len(posts) == 1, posts
    page.go_back()
    expect(page.locator("form[data-submitting]")).to_have_count(0)

    chat = page_for(live_rider)
    chat.goto(base + "/app/")
    expect(chat.locator("#trip-chat-panel")).to_be_visible()
    if not chat.locator("#trip-chat-panel").evaluate("node => node.open"):
        chat.locator("#trip-chat-panel summary").click()
    attempts = []

    def lose_first_response(route):
        if route.request.method != "POST":
            route.continue_()
            return
        attempts.append(route.request.post_data_json)
        if len(attempts) == 1:
            response = route.fetch()
            assert response.status == 201
            route.abort("failed")  # Server committed; the browser never received it.
        else:
            route.continue_()

    chat.route(f"**/api/rides/{live.pk}/messages/", lose_first_response)
    chat.locator("#trip-chat-input").fill("Waiting beside the entrance")
    chat.locator("#trip-chat-form [type=submit]").click()
    expect(chat.locator("#trip-chat-status")).to_contain_text("couldn't confirm delivery")
    expect(chat.locator("#trip-chat-input")).to_have_value("Waiting beside the entrance")
    chat.locator("#trip-chat-form [type=submit]").click()
    expect(chat.locator("#trip-chat-input")).to_have_value("")
    assert len(attempts) == 2 and attempts[0]["request_id"] == attempts[1]["request_id"], attempts
    assert database(lambda: RideMessage.objects.filter(ride=live, sender=live_rider).count()) == 1
    expect(chat.locator("#trip-chat-log .chat-message")).to_have_count(1)
    chat.screenshot(path=str(artifacts / "chat-retry.png"), full_page=True, animations="disabled")
    assert not errors, errors
    page.context.close()
    chat.context.close()
    print("Refinement checks passed: accurate discounted records, responsive tables, page transitions, one native POST with action preserved, Back recovery, and one stored chat message after a lost response and retry.")


if __name__ == "__main__":
    from browser_experience_check import main
    main("refinement")
