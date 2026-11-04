# Project audit — 2026-11-04

The current working tree has **12 confirmed findings**, including four high-priority issues in money handling, account recovery, and emergency notification. A successful Vercel deployment does not resolve these application defects. Address findings 1–4 before relying on the app for real payouts or emergency assistance.

This review covers the local working tree, including existing uncommitted changes. It is not evidence that the same revision is running on GitHub or Vercel. Application code was not changed during this audit.

## Scope and evidence

Reviewed authentication and recovery, roles and operations permissions, driver onboarding and documents, booking and dispatch, scheduling, payments and payouts, coupons and demo wallets, trip sharing and messages, notifications, support tickets, dashboard behavior, migrations, CI, and Vercel configuration.

Thirteen isolated reproduction tests confirmed the twelve findings below; finding 1 has two reproductions. The probes use a disposable SQLite test database and synthetic accounts. Routing and SMTP failure scenarios are mocked. No production records, real charges, transfers, or emails were created.

Local reproduction: `artifacts/audit/probes.py`; output: `artifacts/audit/results.log`. Run with `.venv/Scripts/python.exe artifacts/audit/probes.py`. These files are under the ignored artifacts directory. Their assertions deliberately confirm **current defective behavior**; an `OK` result means the defects were reproduced, not that the application is correct. They must not be adopted unchanged as regression tests for a fix.

The existing regression suite was rerun with `.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.test_settings --noinput`: **377 discovered, 367 passed, 10 PostgreSQL-only tests skipped**. Output is in `artifacts/audit/regression.log`. Django reported no system-check issues, and `pip check` found no dependency conflicts. These results show that existing tests do not cover the reproduced defects; they do not override the findings.

Priorities: **P1** = fix before depending on the affected production feature; **P2** = functional/security defect to fix next; **P3** = incomplete product behavior.

## 1. P1 — Withdrawable balances include money never collected

**Code:** `drivers/services.py:76`, `drivers/services.py:82`, `rides/services.py:761`.

`get_driver_balance()` includes completed-ride payments without requiring `status=PAID`. It also credits every eligible `RideTip` even though creating a tip performs no collection and records no settlement status.

**Reproduced:** a BDT 200 card fare with BDT 30 platform fee, still `PENDING`, yields BDT 170 available and an accepted payout request (HTTP 201). Separately, adding a BDT 500 tip to a paid BDT 200 ride raises availability from BDT 170 to BDT 670, while the underlying payment remains BDT 200. A request for BDT 670 succeeds.

**Impact:** operations can approve payouts against fictitious earnings. The payout workflow records requests and manual processing; these probes did not execute a bank transfer. Cash is also included in this aggregation, so the settlement design must distinguish cash already held by drivers from funds owed by the platform.

**Fix:** calculate availability from collected, reconciled funds and an explicit settlement ledger. Collect or confirm tips before crediting them. Keep demo funds and cash settlement rules separate, and enforce the same accounting rules across all entry points.

## 2. P1 — The payout API can rewrite a paid request and restore its balance

**Code:** `drivers/services.py:122`, especially line 139; compare `webapp/operations.py:217` and `drivers/admin.py:123`.

The operations page restricts status transitions and requires a transfer reference/rejection reason. `process_payout()`, called directly by the API, does not enforce these rules. The Django admin also has independent update paths.

**Reproduced:** an authorized staff API caller moves a request from `PENDING` directly to `PAID`, then to `REJECTED`, both with HTTP 200. The balance is restored and the driver can request the same amount again (HTTP 201).

**Impact:** a staff mistake or compromised payout-management account can erase final payment state and create a duplicate payout obligation. Ordinary riders cannot invoke this staff-only endpoint.

**Fix:** put the transition rules, required transfer reference, audit record, and final-state protection in the shared service. Route API, operations, and admin mutations through it. Record corrections as explicit reversal entries rather than overwriting paid history.

## 3. P1 — Recovery settings bypass password-change reauthentication

**Code:** `accounts/serializers.py:48`, `accounts/serializers.py:148`, `accounts/views.py:47`, `static/webapp/app.js:1875`.

An authenticated user can replace the recovery question and answer through `PATCH /api/auth/me/` without the current password or another fresh verification. The public recovery endpoint then accepts that answer alone to set a new password. This bypasses the current-password check in the normal password-change endpoint.

**Reproduced:** an authenticated session changes the answer (HTTP 200); an unauthenticated request supplies the replacement answer and changes the password (HTTP 200). The original password was never supplied.

**Impact:** someone with temporary access to a session/token can turn that access into lasting account control. Independently, common personal-information answers are weak as the sole recovery credential. OWASP advises against using security questions as the only reset mechanism. [OWASP Forgot Password guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html#security-questions).

**Fix:** require fresh verification before changing recovery credentials; use expiring, single-use recovery tokens delivered to a verified channel. Align the browser and API recovery paths, notify the account owner of recovery changes, and apply account-aware abuse controls without enabling attacker-triggered lockouts.

## 4. P1 — SOS delivery failures are hidden behind a success claim

**Code:** `rides/services.py:472`, especially lines 495–498; `static/webapp/app.js:1071`.

SOS creates a database record and notifies the other trip participant. Operations email uses `fail_silently=True`, and exceptions are swallowed. There is no persistent delivery/retry status or operations in-app notification in this path. The browser nevertheless says, “Support has been notified.”

**Reproduced:** force the email operation to raise an SMTP-related error; the SOS endpoint still returns HTTP 201, the other participant gets a notification, and the operations account gets none.

**Impact:** a rider can believe staff were alerted when no staff notification was delivered. The alert remains visible if an operator opens the SOS queue; it is not deleted or entirely lost.

**Fix:** record and retry operations delivery, provide a durable operations notification, monitor failures, and distinguish “alert recorded” from confirmed delivery in the UI. Do not rely on notifying the other participant as the operations escalation mechanism.

## 5. P2 — Case-variant usernames break password recovery

**Code:** `accounts/serializers.py:76`, `accounts/serializers.py:157`, `webapp/account_views.py:85`.

Registration permits usernames differing only by letter case, but API recovery calls `get(username__iexact=...)`. It catches missing users but not multiple matches. Browser recovery uses the first match instead, making the intended account ambiguous.

**Reproduced:** register `CaseAudit` and `caseaudit` with different emails; registration succeeds, then API recovery for `CaseAudit` returns HTTP 500.

**Impact:** another registration can disable an existing user's API recovery; browser recovery can select the wrong account.

**Fix:** use one username comparison policy consistently. If usernames should be case insensitive, first audit existing collisions and resolve them deliberately, then enforce a database constraint and matching validation. Do not automatically merge accounts.

## 6. P2 — Cancellation fees have no supported settlement path

**Code:** `rides/services.py:383`, `payments/services.py:29`, `payments/services.py:42`.

Late cancellation creates a pending fee payment on a `CANCELLED` ride. Both cash confirmation and card checkout require the ride to be `COMPLETED`.

**Reproduced:** late cancellation creates a BDT 50 payment for both a cash and a card ride; the corresponding settlement endpoint rejects each with HTTP 409.

**Impact:** the app records a fee as applied but cannot collect it through its payment workflows.

**Fix:** model cancellation charges explicitly and provide an authorized settlement path with matching UI and accounting. Simply allowing every cancelled ride through normal full-fare checkout would be insufficient.

## 7. P2 — Suspended accounts can still dispatch scheduled rides

**Code:** `rides/services.py:606`, especially line 611; `webapp/operations.py:194`.

Account deactivation checks active rides but leaves future reservations intact. Scheduled dispatch loads the rider without checking `is_active`, and the shared booking role check does not reject that inactive user.

**Reproduced:** deactivate a rider with a due reservation, run scheduled dispatch, and a new `SEARCHING` ride is created.

**Impact:** suspended accounts can continue generating ride work through reservations made before suspension.

**Fix:** enforce account activity within booking/dispatch services under the existing user lock. Define how suspension cancels or pauses reservations and handles their prepayments and notifications.

## 8. P2 — The matching cap can exclude nearby drivers

**Code:** `rides/services.py:246`.

Dispatch takes the first 500 eligible profiles before applying geographic distance filtering. There is no proximity ordering or geographic prefilter before that limit.

**Reproduced:** with 500 distant eligible drivers and one nearby eligible driver, dispatch produces no offer. Taking one distant driver offline makes the nearby driver enter the candidate set, and the next dispatch produces an offer.

**Impact:** booking can fail despite available nearby drivers as the fleet grows. Repeated dispatch does not reliably repair this because distant drivers remain in the limited set without receiving offers.

**Fix:** apply a geographic bounding filter or spatial nearest-neighbor query before limiting candidates, then calculate road distances for the resulting local shortlist. Test against realistic driver distributions and production PostgreSQL.

## 9. P2 — Trip verification PINs provide no verification

**Code:** `rides/serializers.py:106`, `rides/serializers.py:166`, `rides/services.py:365`.

A PIN is generated and serialized to both the rider and the assigned driver, but the start-trip action neither accepts nor checks a PIN. The current UI does not complete a PIN-confirmation flow.

**Reproduced:** the driver reads the PIN in the ride response and starts the trip without submitting one (HTTP 200, `IN_PROGRESS`).

**Impact:** the existing PIN field is an unfinished safety feature, not evidence of rider verification. This finding does not imply that the UI currently promises PIN protection.

**Fix:** if rider-confirmed starts are intended, show the PIN only to the rider, require and validate it for the driver start action, and limit failed attempts. Otherwise remove the unused feature and claims from the API/docs where applicable.

## 10. P2 — Driver onboarding cannot select the vehicle service class

**Code:** `templates/webapp/dashboard.html:191`, `drivers/models.py:67`, `rides/services.py:236`.

The driver vehicle form has no `vehicle_class` input. New vehicles default to `STANDARD`, while rider booking offers multiple classes and matching requires an exact class match.

**Reproduced:** the authenticated driver page contains no vehicle-class field in the vehicle form.

**Impact:** drivers using normal onboarding cannot configure MOTO, COMFORT, or XL service. These can be configured through API/admin, so they are not universally unavailable, but the customer workflow is incomplete.

**Fix:** expose service class with appropriate vehicle validation and operations review, or clearly establish operations as the required configuration path and communicate that to drivers.

## 11. P2, optional feature — Passengers can join completed carpools

**Code:** `rides/services.py:685`, especially line 695; `rides/services.py:732`.

`join_carpool()` checks `is_open` but not the underlying ride status. Trip completion does not close the carpool; leaving can also reopen it.

**Reproduced:** enable `ALLOW_MULTIPLE_RIDERS_PER_TRIP`, create a carpool, complete its ride, and have another rider join. The API returns HTTP 201 with a confirmed passenger.

**Impact:** an enabled carpool feature accepts bookings for finished trips. This flag is disabled by default, so this is not asserted to affect the current production configuration.

**Fix:** validate ride lifecycle during join/leave operations and close carpools when the trip ends, using consistent locks. Keep the feature disabled until these invariants are enforced.

## 12. P3 — Three advertised dashboard features are empty

**Code:** `templates/webapp/dashboard.html:188`, `:189`, `:190`; supporting models/serializers in `rides/models.py` and `rides/serializers.py`.

Price locks, carbon footprint, and loyalty/badges render explanatory text and empty containers. The application JavaScript never populates these containers; model/serializer definitions do not complete those user workflows. Per-trip carbon calculation does exist, but the aggregate dashboard is unfinished.

**Reproduced:** the authenticated HTML has all three empty containers and the application JavaScript has no references to their IDs.

**Impact:** the dashboard advertises features users cannot operate or inspect.

**Fix:** complete each feature across service, API, and UI, or hide the corresponding panels until it is available.

## Additional risks and verification limits

- **Dispatch latency:** each eligible driver's offers request calls global `dispatch_waiting()`, which can process 50 searching rides. Routing calls run within each ride transaction and may issue multiple network requests. This is a code-observed scaling risk; no load test or production latency claim is made. Move dispatch to controlled background execution and keep polling reads inexpensive.
- **Unattended scheduling:** the repository documents an external dispatch worker/scheduler. Vercel deployment alone does not configure it. Verify the existing production scheduler before promising dispatch while every browser is closed. See `docs/VERCEL.md:40` and `:186`.
- **Dependency reproducibility:** `requirements.txt` allows version ranges and has no complete pinned dependency lock. A later rebuild can install different transitive versions. A lock/constraints process would improve reproducibility; this audit did not perform a complete dependency CVE scan.
- **Live deployment:** existing Vercel project access previously returned HTTP 403 for deployment details. Production environment variables, logs, SMTP delivery, Stripe integration, database contents, and deployed revision remain unverified. No new project, push, deployment, or production migration was performed.
- **Database coverage:** the defect reproductions use SQLite. PostgreSQL concurrency tests require a dedicated database and were not executed locally; the repository includes a CI PostgreSQL job. Passing SQLite tests does not establish production lock behavior.

Recommended order: correct monetary accounting and payout finality; harden recovery and SOS delivery; fix lifecycle and matching defects; finish or hide incomplete features; then validate PostgreSQL races, external integrations, worker operation, and the exact Vercel deployment.
