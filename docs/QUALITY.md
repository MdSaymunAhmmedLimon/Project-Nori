# Interface and reliability

The shared interface uses a restrained slate and mint palette, consistent
surfaces, visible focus states, comfortable touch targets, and larger phone
inputs. The homepage explains booking in three steps and links to help.
Cinematic, calm, and device-reduced motion preferences remain supported.

Dashboard sections have shareable fragments such as `/app/#history` and
`/app/#wallet`. Reload, Back, and Forward restore the section; the page title,
breadcrumb, and current navigation item follow it. Sections unavailable to an
account fall back to booking. Filters and unsaved account edits are not stored
in these links.

## Customer recovery

- A browser connectivity banner explains when live trip details may be stale.
- Dashboard API calls time out after 20 seconds, including reading the response.
- Caller cancellation remains distinct from timeout; forms retain their input.
- A failed write is never automatically replayed. Customers are prompted to
  check trip/payment status because the server may have completed the action.
- Rate limits honor a numeric `Retry-After` value in the customer message.
- Server failures show safe copy and a support reference instead of upstream
  HTML or exception details.
- Branded 400, 403, 404, 500, and CSRF recovery screens offer dashboard, home,
  and help links. The renderer does not run database-backed context processors.
  Django's development 404/500 debugging pages remain available with `DEBUG=True`.
- Unhandled `/api/` errors use JSON with `detail` and `request_id`. Existing
  REST Framework validation responses retain their shape.

The error handlers follow Django's [custom error-view contract](https://docs.djangoproject.com/en/5.2/topics/http/views/#customizing-error-views).

## Diagnostics and health

Every Django response has a server-generated `X-Request-ID`. An error page's
support reference matches this header and the `nori.requests` JSON log record.
This logger records method, route pattern, status, and duration in milliseconds
for 4xx/5xx responses. It does not record bodies, cookies, query strings, real
share tokens, usernames, or raw exception text. Existing Django/platform logging
is separate; apply the deployment's normal retention and access policy there.

To investigate a report, search application logs for its exact `request_id`,
then inspect the route, status, and timestamp alongside server logs. Confirm the
booking/payment record before advising a customer to submit again.

| Endpoint | Purpose | Failure behavior |
| --- | --- | --- |
| `GET /health/live/` | Process liveness; no database access | A process failure is detected by the host |
| `GET /health/` | Database `SELECT 1` and cache set/get/delete readiness | 503, generic body, `Retry-After: 10` |

Both accept HEAD and reject writes. Health responses, API responses, dynamic
HTML, and error responses carry `Cache-Control: no-store` through Django's
never-cache helper. Static asset cache behavior is preserved. Private workspace,
API, and trip-share routes carry `X-Robots-Tag: noindex, nofollow`.

The cache probe uses a unique key with a short expiry; it never flushes shared
data. Vercel Redis connections have bounded connect/read timeouts. These probes
do not validate routing, email delivery, or payment-provider availability;
those integrations require deployment-specific monitoring.

## Verification

```powershell
.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.test_settings --noinput
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=ride_sharing_app.test_settings
.venv/Scripts/python.exe scripts/browser_reliability_check.py
.venv/Scripts/python.exe scripts/browser_qc_regressions_check.py
```

The reliability browser check uses the existing isolated database and routing
fixture. It verifies navigation, mobile menu keyboard behavior, offline recovery,
503 and 429 failures, retained route fields, timeout/cancellation, absence of
automatic write retries, and recovery without unhandled JavaScript errors.
Homepage, rider, driver, operations, support, and error pages are checked at
1440, 768, 390, and 320 pixels. Screenshots are saved to
`artifacts/reliability/`; map tiles in these screenshots are local test fixtures.

The QC regression check verifies immediate fare invalidation after map edits,
updated address labels, typed input and newer selections winning over delayed
lookups, route swaps, mobile keyboard focus above the fixed navigation, and
notification polling recovery after a stalled request times out. It completes
a real local booking and checks the stored pickup against the new selection.
It also holds a cancelled-trip refresh while returning to booking, ensuring that
the late response cannot reopen the dismissed trip.
Delayed startup is exercised while a driver edits a payout request, so initial
navigation cannot reload the form and erase the draft.
Screenshots are saved to `artifacts/qc-regressions/`.

GitHub Actions runs this check with the existing journey, preferences, support,
and coupon browser suites. The PostgreSQL CI job exercises transaction behavior
that SQLite skips. No new dependency, schema migration, or environment variable
is required for this update. Deployment, load testing, and live provider checks
are separate from the local verification.
