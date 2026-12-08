"""Real-browser checks for navigation, failure recovery, and responsive layouts."""

from pathlib import Path
import re


def run_scenarios(browser, base, sessions, rider, driver, administrator):
    from playwright.sync_api import expect

    artifacts = Path(__file__).resolve().parents[1] / "artifacts" / "reliability"
    artifacts.mkdir(parents=True, exist_ok=True)
    errors = []

    def page_for(user=None):
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        if user:
            context.add_cookies([{"name": "sessionid", "value": sessions[user.pk], "url": base}])
        # A local map fixture keeps layout checks independent of public services.
        def intercept(route):
            if route.request.url.startswith(base):
                route.continue_()
            elif "tile.openstreetmap.org" in route.request.url:
                route.fulfill(content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#d5dfd9"/><path d="M0 60H256M0 190H256M60 0V256M190 0V256" stroke="#f8faf7" stroke-width="10"/><path d="M0 110H256M110 0V256" stroke="#edf2ee" stroke-width="5"/></svg>')
            else:
                route.abort()
        context.route("**/*", intercept)
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    def screenshots(page, name):
        viewports = [(width, 844) for width in (320, 360, 375, 390, 412, 430, 768)]
        viewports.extend([(1024, 768), (1280, 720), (1366, 768), (1440, 900), (1920, 1080), (2560, 1440)])
        for width, height in viewports:
            page.set_viewport_size({"width": width, "height": height})
            expect(page.locator("body")).to_be_visible()
            for theme in ("light", "dark"):
                for appearance in ("flat", "cinematic"):
                    page.evaluate("""([theme, appearance]) => {
                        for (const [id, value] of [['theme-mode', theme], ['motion-mode', appearance]]) {
                            const select = document.getElementById(id);
                            select.value = value;
                            select.dispatchEvent(new Event('change', {bubbles:true}));
                        }
                    }""", [theme, appearance])
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (name, width, theme, appearance)
                if width in (320, 768, 1440):
                    page.screenshot(path=str(artifacts / f"{name}-{width}-{theme}.png"), full_page=True, animations="disabled")
        page.set_viewport_size({"width": 1440, "height": 1000})

    guest = page_for()
    guest.goto(base)
    expect(guest.get_by_role("heading", name="Your next ride. Made simple.")).to_be_visible()
    expect(guest.locator(".journey-steps li")).to_have_count(3)
    screenshots(guest, "home")
    guest.set_viewport_size({"width": 390, "height": 844})
    theme = guest.get_by_role("button", name=re.compile("^Color theme"))
    theme.click()
    chosen = guest.locator("html").get_attribute("data-theme")
    guest.reload()
    expect(guest.locator("html")).to_have_attribute("data-theme", chosen)
    expect(theme).to_have_text(chosen.title())
    guest.locator("#nav-toggle").click()
    expect(guest.locator("#nav-toggle")).to_have_attribute("aria-expanded", "true")
    guest.keyboard.press("Escape")
    expect(guest.locator("#nav-toggle")).to_be_focused()
    expect(guest.locator("#nav-toggle")).to_have_attribute("aria-expanded", "false")

    page = page_for(rider)
    page.goto(base + "/app/#history")
    expect(page.locator("#tab-history")).to_be_visible()
    expect(page).to_have_title("My trips · Nori")
    expect(page.locator("#history-list")).to_contain_text("Gulshan")
    page.reload()
    expect(page.locator("#tab-history")).to_be_visible()
    page.locator("[data-tab=wallet]").click()
    expect(page.locator("#tab-wallet")).to_be_visible()
    expect(page).to_have_url(base + "/app/#wallet")
    page.go_back()
    expect(page.locator("#tab-history")).to_be_visible()
    page.go_forward()
    expect(page.locator("#tab-wallet")).to_be_visible()
    page.locator("[data-tab=ride]").click()
    expect(page.locator("#workspace-section")).to_have_text("Book a ride")
    expect(page.locator("[data-tab=ride]")).to_have_attribute("aria-current", "page")
    expect(page.locator("#connection-status")).to_have_text("Live updates connected")
    screenshots(page, "workspace")

    page.context.set_offline(True)
    expect(page.locator("#connectivity-banner")).to_be_visible()
    expect(page.locator("#connectivity-message")).to_contain_text("You're offline")
    page.context.set_offline(False)
    expect(page.locator("#connectivity-message")).to_contain_text("back online")

    # A failed quote retains the route and displays a safe, traceable message.
    page.locator("[data-recent-ride]").first.click()
    expect(page.locator("#pickup-label")).to_have_value("Banani")
    requests = []
    reference = "f" * 32
    def fail_quote(route):
        requests.append(route.request.method)
        route.fulfill(status=503, content_type="text/html", headers={"X-Request-ID": reference}, body="private-upstream-error")
    page.route("**/api/rides/quotes/", fail_quote)
    page.locator("#quote-form [type=submit]").click()
    expect(page.locator("#toast")).to_contain_text(reference)
    expect(page.locator("#toast")).not_to_contain_text("private-upstream-error")
    expect(page.locator("#pickup-label")).to_have_value("Banani")
    expect(page.locator("#quote-form [type=submit]")).to_be_enabled()
    assert requests == ["POST"], "Writes must not be retried automatically"
    page.unroute("**/api/rides/quotes/", fail_quote)

    def rate_limit(route):
        route.fulfill(status=429, content_type="application/json", headers={"Retry-After": "15"}, body='{"detail":"Throttled"}')
    page.route("**/api/rides/quotes/", rate_limit)
    page.locator("#quote-form [type=submit]").click()
    expect(page.locator("#toast")).to_contain_text("15 seconds")
    page.unroute("**/api/rides/quotes/", rate_limit)
    def malformed_quote(route):
        route.fulfill(status=200, content_type="text/html", body="unexpected-gateway-page")
    page.route("**/api/rides/quotes/", malformed_quote)
    page.locator("#quote-form [type=submit]").click()
    expect(page.locator("#toast")).to_contain_text("unexpected response")
    expect(page.locator("#toast")).to_contain_text("status before trying again")
    expect(page.locator("#pickup-label")).to_have_value("Banani")
    page.unroute("**/api/rides/quotes/", malformed_quote)
    page.locator("#quote-form [type=submit]").click()
    expect(page.locator("#quote-result")).to_be_visible()

    # Exercise timeout and caller cancellation against an actual stalled fetch.
    stalled = []
    stalled_routes = []
    def stall(route):
        stalled.append(route.request.method)
        stalled_routes.append(route)
    page.route("**/api/transport-probe/", stall)
    result = page.evaluate("""async () => {
      try { await NoriHTTP.request('/api/transport-probe/', {method:'POST', timeout:150}); }
      catch (error) { return error.message; }
    }""")
    assert "took too long" in result and "status before trying again" in result, result
    assert stalled == ["POST"]
    result = page.evaluate("""async () => {
      const controller = new AbortController();
      const pending = NoriHTTP.request('/api/transport-probe/', {signal:controller.signal});
      controller.abort();
      try { await pending; } catch (error) { return error.name; }
    }""")
    assert result == "AbortError", result
    for route in stalled_routes:
        route.abort()
    page.unroute("**/api/transport-probe/", stall)

    # Unknown fragment must recover to the user's allowed workspace.
    page.goto(base + "/app/#payouts")
    expect(page.locator("#workspace-section")).to_have_text("Book a ride")
    expect(page.locator("#tab-ride")).to_be_visible()
    page.goto(base + "/operations/")
    expect(page.get_by_role("heading", name="This page isn't available to your account")).to_be_visible()
    expect(page.locator(".reference code")).to_have_text(re.compile(r"^[a-f0-9]{32}$"))
    screenshots(page, "access-recovery")

    for user, url, name in [(driver, "/app/", "driver"), (administrator, "/operations/", "operations"), (rider, "/support/", "support")]:
        other = page_for(user)
        other.goto(base + url)
        if url == "/app/":
            expect(other.locator("#connection-status")).to_have_text("Live updates connected")
        screenshots(other, name)
    assert not errors, errors
    print("Browser checks passed: deep links, reload/back/forward, offline recovery, 503/429 errors, timeout/cancellation, no write retries, and 1440/768/390/320px layouts.")


if __name__ == "__main__":
    from browser_experience_check import main
    main("reliability")
