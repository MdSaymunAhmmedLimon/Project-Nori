# Data integrity and interface refinement

Migration `rides.0010_data_integrity` enforces these rules in SQLite and
PostgreSQL, including direct ORM updates and bulk inserts:

| Record | Database rule |
| --- | --- |
| Saved place | One label per owner, compared with database `LOWER(TRIM(label))` |
| Coupon | Codes unique with database `LOWER(TRIM(code))` |
| Reservation | One uncancelled reservation per quote, including dispatched reservations |
| Route stop | Positive position, unique within a quote |
| Trip message | One message per ride, sender, and non-null request ID |
| Saved coordinates | Latitude within −90…90; longitude within −180…180 |

Existing booking request IDs, one-active-trip constraints, wallet transaction
keys, payment/quote relations, contact numbers, and support request keys remain
in place. These are business identities: repeat journeys, independently requested
messages with the same text, cancelled reservation history, and different users'
saved places are legitimate records. Locations may have different saved labels.
Text case comparison follows the database's `LOWER` and collation behavior;
SQLite's built-in case folding is limited for non-ASCII text.

## Apply and inspect

```powershell
.venv/Scripts/python.exe manage.py audit_integrity --settings=ride_sharing_app.local_settings
.venv/Scripts/python.exe manage.py migrate --settings=ride_sharing_app.local_settings
```

For the deployment database use its normal settings with `manage.py migrate`.
The preflight checks the existing records before changing the schema. Conflicts
stop the migration with model names and record IDs, without deleting or merging
history. Resolve conflicting records according to their ownership and booking
history, rerun the read-only audit, then migrate. The audit checks the rules
above that apply to existing records; historical messages have no request ID and
are preserved. It is not an audit of every business rule in the application.

## Safe message retries

`POST /api/rides/<id>/messages/` accepts an optional UUID `request_id`. The dashboard
generates a key for each send attempt and retains it with the draft while retrying
the same text in the same page session. Replaying the key returns the existing
message without another notification. Reusing it with different content returns
409. Matching retries still work after the ride ends, but new messages do not.
Authorization is checked before looking up an existing message.

Older API clients may omit the key and retain their existing behavior. Clients
that need retry safety must supply and reuse the key. The dashboard does not
automatically retry writes or persist chat text to browser storage; reloading
ends the in-memory retry state.

## Interface behavior

Operations tables use keyboard-accessible scrolling, sticky column headers,
clear row focus/hover states, aligned amounts, and actual paginated result counts.
Trip records show agreed fares after coupons, savings, and separate payment status.
The fare is not a claim that money has been collected; cancellation fees remain
separate. Related fare and payment records are fetched together.

Native POST forms reject repeated submissions while a navigation is pending,
retain the submitting button's action value, and recover on Back/Forward. Async
dashboard forms retain their existing busy guards. This browser guard complements
server constraints; it is not a substitute for request idempotency.

Table rows enter with a bounded stagger. Supporting browsers crossfade normal
same-origin navigations using native view transitions. Calm mode uses a short
fade; off and device-reduced motion skip these effects. Unsupported browsers
retain ordinary navigation. See the [browser view-transition contract](https://developer.chrome.com/docs/web-platform/view-transitions/cross-document)
and [Django database constraints](https://docs.djangoproject.com/en/5.2/ref/models/constraints/).

## Verification

```powershell
.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.test_settings --noinput
.venv/Scripts/python.exe scripts/browser_refinement_check.py
.venv/Scripts/python.exe scripts/browser_motion_check.py
```

Tests cover database bypass attempts, migration conflicts without data loss,
API retries and authorization, discounted table totals, repeated native submits,
and a chat response lost after a successful database write. Browser screenshots
are saved to `artifacts/refinement/`. PostgreSQL race tests run in the existing
isolated CI job; SQLite skips tests requiring row locks.
