"""Verify customer care through real browser forms with an isolated database.

Run: .venv/Scripts/python.exe scripts/browser_support_check.py
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def run_scenarios(browser, base, sessions, rider, driver, administrator, ride):
    from django.db import connections
    from playwright.sync_api import expect
    from supportdesk.models import Entry, Ticket

    artifacts = Path(__file__).resolve().parents[1] / "artifacts" / "support"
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

    def page_for(user):
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "sessionid", "value": sessions[user.pk], "url": base}])
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base) else route.abort())
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    def screenshot(page, name):
        for width in (1440, 390, 320):
            page.set_viewport_size({"width": width, "height": 1000})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (name, width)
            page.screenshot(path=str(artifacts / f"{name}-{width}.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})

    customer = page_for(rider)
    customer.goto(base + "/support/")
    expect(customer.get_by_role("heading", name="How can we help?")).to_be_visible()
    screenshot(customer, "help-center")
    customer.locator("#help-search").fill("wallet")
    customer.get_by_role("button", name="Search", exact=True).click()
    expect(customer.locator(".help-card")).to_have_count(1)
    customer.goto(base + f"/app/?ride={ride.pk}")
    customer.get_by_role("link", name="Get help with this trip").click()
    expect(customer.locator("#id_ride")).to_have_value(str(ride.pk))
    customer.locator("#id_category").select_option("PAYMENT")
    customer.locator("#id_subject").fill("Help understanding my fare")
    customer.locator("#id_description").fill("Please explain the quoted fare and final receipt.")
    screenshot(customer, "new-request")
    customer.get_by_role("button", name="Send request").click()
    expect(customer.locator(".support-title h1")).to_have_text("Help understanding my fare")
    ticket_url = customer.url
    ticket_id = ticket_url.rstrip("/").rsplit("/", 1)[1]
    assert database(lambda: Ticket.objects.get(pk=ticket_id).ride_id) == ride.pk
    screenshot(customer, "customer-request")

    operator = page_for(administrator)
    operator.goto(base + "/support/queue/")
    operator.locator('[name="assigned"]').select_option("unassigned")
    operator.get_by_role("button", name="Apply filters").click()
    expect(operator.locator(".ticket-list")).to_contain_text("Help understanding my fare")
    screenshot(operator, "support-queue")
    operator.locator(".ticket-card h2 a").click()

    def staff_action(action, body=""):
        operator.locator("#id_action").select_option(action)
        operator.locator("#id_body").fill(body)
        operator.get_by_role("button", name="Save update").click()
        expect(operator.locator(".ops-notice")).to_contain_text("Request updated")

    staff_action("claim")
    staff_action("note", "Private reconciliation note, not for the customer.")
    expect(operator.locator(".thread-private")).to_contain_text(["Assigned", "Private reconciliation"])
    customer.reload()
    expect(customer.locator(".ticket-thread")).not_to_contain_text("Private reconciliation")
    staff_action("reply", "Please confirm the amount shown on your receipt.")
    customer.reload()
    expect(customer.locator(".ticket-thread")).to_contain_text("Please confirm the amount")
    expect(customer.locator(".support-title .ticket-status")).to_have_text("Awaiting your reply")

    # Customer updates invalidate a staff decision without losing its draft.
    operator.locator("#id_action").select_option("resolve")
    operator.locator("#id_body").fill("Draft resolution requiring a fresh review.")
    customer.locator("#id_body").fill("The amount is BDT 200. There is a detail to check.")
    customer.get_by_role("button", name="Send reply").click()
    expect(customer.locator(".support-title .ticket-status")).to_have_text("In review")
    operator.get_by_role("button", name="Save update").click()
    expect(operator.locator(".support-error")).to_contain_text("not saved")
    expect(operator.locator("#id_body")).to_have_value("Draft resolution requiring a fresh review.")
    expect(operator.locator(".ticket-thread")).to_contain_text("There is a detail to check")
    assert not database(lambda: Entry.objects.filter(body="Draft resolution requiring a fresh review.").exists())
    staff_action("resolve", "We reviewed your receipt. The amount matches the confirmed fare of BDT 200.")
    expect(operator.locator(".support-title .ticket-status")).to_have_text("Resolved")
    screenshot(operator, "resolved-staff-thread")
    customer.reload()
    expect(customer.locator(".ticket-thread")).to_contain_text("We reviewed your receipt")
    customer.locator("#id_body").fill("I still need help with a different receipt detail.")
    customer.get_by_role("button", name="Reopen request").click()
    expect(customer.locator(".support-title .ticket-status")).to_have_text("Open")
    screenshot(customer, "reopened-customer-thread")
    customer.goto(base + "/notifications/")
    expect(customer.locator(".notification-feed")).to_contain_text("Support update")

    other = page_for(driver)
    response = other.goto(ticket_url)
    assert response.status == 404
    response = other.goto(base + "/support/queue/")
    assert response.status == 403
    assert not errors, errors
    print("PASS: help search, trip-linked submission, staff queue/claim/private notes/replies, stale resolution protection with preserved draft, resolution/reopening, notifications, ownership, desktop and 390/320px layouts; no browser errors.")


if __name__ == "__main__":
    from browser_experience_check import main
    main(scenario="support")
