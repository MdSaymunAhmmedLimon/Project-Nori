# Support workspace and release checks

## Customer workflow

Open **Help & support** from the header, use Quick actions, or select **Get help
with this trip** in any trip panel. The help center searches the product's own
answers. Riders and drivers can create requests for a trip they participated in
or ask a general question. The browser picker lists their latest 100 trips;
the API accepts any trip belonging to the requester.

Each request has a reference, category, original description, status and private
conversation. Public staff updates create in-app notifications linking to the
request. Customers can reply to open requests and reopen resolved ones with an
explanation. Reload the conversation to see new messages; notification delivery
uses the existing WebSocket and polling recovery. No email provider is required.

Statuses: **Open → In review → Awaiting your reply → Resolved**. A customer reply
to a waiting request moves it back into review. A reopened request becomes Open.
Support does not automatically issue refunds, charge payments, or cancel trips.
The existing lost-item and SOS workflows remain available in their original tools.

## Staff workflow and access

The queue is `/support/queue/`. Superusers have access. Other staff or approved
custom positions need `supportdesk.view_ticket`; changes also require
`supportdesk.change_ticket`. A staff flag alone does not grant support access.
The permission picker adds the view dependency when granting change access.
Existing positions keep their previously approved powers.

The queue defaults to unresolved requests, oldest update first. Filter by text,
status, category, assignment or no updates in 24 hours. The age filter measures
time since the last update, not a promised response deadline.

1. Assign the request to yourself.
2. Mark it in review, add a private investigation note, or send a public reply.
3. Resolve it with a public explanation when the issue is addressed.

Only the assignee can post updates. The assignee or a superuser can release an
assignment. Another teammate must then claim it. A resolved request can be
reopened by the requester. Assignment events and private notes are visible only
to accounts with queue-view permission. Customer APIs never include those entries,
their counts, staff identities or assignee information.

## Integrity and privacy

- All mutations run in transactions. Ticket row locks serialize replies,
  assignments and decisions. Staff actions require the version they reviewed;
  stale requests cannot overwrite a new reply or decision.
- Ticket creation and customer replies take UUID request IDs. Identical retries
  return the original result. Reusing a request ID for different content returns
  409. Browser forms use the same service functions as the API.
- Subjects have a 120-character limit; descriptions and replies have a
  2,000-character limit. The requester can have up to 10 unresolved requests.
- Browser writes and API traffic each have a 30-per-minute, per-user rate limit.
  Production rate-limit storage uses the existing Redis cache configuration.
- Pages and API responses are private and uncached. Session writes require CSRF.
  Templates escape customer text. Private notes never trigger customer notifications.
- Conversation pages are bounded (30 entries in the browser, 20 through the API).
  Queue and owner indexes support the paginated lists.
- Staff conflict responses show the current conversation and keep the draft.
  The new revision is attached to the form for a reviewed retry.

## Setup

Apply migrations using the environment's existing database configuration. Locally:

```powershell
.venv/Scripts/python.exe manage.py migrate --settings=ride_sharing_app.local_settings
```

Include the new `supportdesk` app and its migration, as well as the preceding
pickup-preferences migration, when deploying. There are no new runtime dependencies.

## Verification and CI

```powershell
.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.test_settings --noinput
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=ride_sharing_app.test_settings
.venv/Scripts/python.exe scripts/browser_support_check.py
```

The browser check uses disposable data and a local routing fixture. It verifies
help search, trip linkage, assignment, private notes, replies, stale decisions,
resolution, reopening, notifications, unauthorized access and 390/320px layouts.
Screenshots live in Git-ignored `artifacts/support/`.

Verified on 28 October 2026: all 317 tests passed on an isolated PostgreSQL
17.11 server, including all seven concurrency checks. The support and existing
journey browser workflows passed in Edge, including 390px and 320px support
layouts. The workflow file passed actionlint 1.7.12 validation. This validates
the local implementation; GitHub-hosted jobs run after the changes are pushed.

`.github/workflows/quality.yml` runs on pushes, pull requests and manual dispatch:

- Python 3.11 and 3.12: Django checks, migration drift and the complete SQLite suite.
- PostgreSQL 17: the complete suite, including ride and support concurrency races.
- Chromium: journey, preference and support browser workflows, with screenshots
  and diagnostic logs retained for seven days.

Actions are pinned to verified commit IDs and receive read-only repository
permissions. The workflow uses an isolated PostgreSQL service and no deployment
credentials. Its service configuration follows [GitHub's PostgreSQL service guide](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers).
It runs checks; branch-protection requirements must be configured in the repository
settings if these jobs should be required before merging.

To run the PostgreSQL suite yourself, provide an isolated server and a role that
can create test databases:

```powershell
$env:CI_POSTGRES_HOST = '127.0.0.1'
$env:CI_POSTGRES_PORT = '5432'
$env:CI_POSTGRES_USER = 'nori_ci'
# Set CI_POSTGRES_PASSWORD for that test role in your environment.
.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.postgres_test_settings --noinput
```

This settings module uses `nori_ci` and creates/drops `test_nori_ci`; it does not
read deployment `DATABASE_URL` or `DB_*` credentials. Never point it at a database
used by a live application. SQLite skips row-lock concurrency checks.
