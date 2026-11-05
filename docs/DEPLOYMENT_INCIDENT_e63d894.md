# Deployment investigation: e63d894

Investigated 5 November 2026. Repository: `MdSaymunAhmmedLimon/Project-Nori`,
branch `main`, full commit `e63d894cac39a4b688b09fb272f890d298882a45`.

## GitHub: verified root cause and fix

The repository contains one workflow, `.github/workflows/quality.yml`.
[Project quality run 41864838382](https://github.com/MdSaymunAhmmedLimon/Project-Nori/actions/runs/41864838382)
was triggered by a push of this exact commit:

| Check | Recorded result |
| --- | --- |
| Django / Python 3.11 | Success |
| Django / Python 3.12 | Success |
| Browser / customer and operations workflows | Success |
| PostgreSQL / transactions and concurrency | Failure |

The complete [failed job log](https://github.com/MdSaymunAhmmedLimon/Project-Nori/actions/runs/41864838382/job/126696299205)
was retrieved. Dependency installation and PostgreSQL startup succeeded. The
`Full suite including database lock races` step ran 377 tests and failed with
three errors in `drivers.tests.test_documents.PrivateDocumentTests`:

- `test_owner_and_authorized_staff_only_can_download`
- `test_replacement_rolls_back_with_the_transaction`
- `test_upload_download_and_replacement_need_no_filesystem`

All three report `django.db.utils.OperationalError: the connection is closed`.
This was reproduced unchanged on an isolated local PostgreSQL 17.11 server.

The tests exhausted `response.streaming_content`, which makes Django's test
client close the response while temporarily disconnecting `close_old_connections`
from `request_finished`. They then explicitly called `response.close()` again.
That second close sends `request_finished` with connection cleanup reconnected,
closing the PostgreSQL connection inside the class's shared test transaction.
The legacy-file test runs before the three affected tests and damages that
shared connection. In-memory SQLite ignores connection closes and hid the defect.

`drivers/tests/test_documents.py` now asserts that the consumed responses are
closed instead of closing them a second time. Existing authorization, private
storage, replacement, and rollback assertions remain. No application code,
database schema, dependency, security setting, or workflow gate needed changing
for this verified failure.

## Vercel: separate failure, access limitation, and live evidence

GitHub's separate `Vercel` commit status is failed and points to
[deployment dpl_7YTEWTc2o8z8c93ctiNchWr3QjYw](https://vercel.com/saymun/project-nori/7YTEWTc2o8z8c93ctiNchWr3QjYw).
Its failure was recorded at `2026-11-04T16:11:24Z`; the PostgreSQL job began at
`16:11:30Z`. The workflow runs tests only and does not invoke Vercel deployment.
The PostgreSQL test failure therefore did not trigger this provisioning failure.

The dashboard error supplied for this investigation is **Integration provisioning
error — Resource provisioning failed**. This identifies a provisioning failure,
but does not identify the provider, resource, or underlying cause. It is not
evidence that Django compilation, requirements, or migrations failed.

Authenticated project, deployment, and deployment-log requests returned HTTP 403:
the connected Vercel app has no access to team `saymun`
(`team_12gX8kvJZp7BgsEvjqmDFC6s`). A Vercel team authorization link was requested
and supplied to the owner. The project-local CLI also has no existing login.
No provisioning logs or production environment values could be inspected.
Provider billing, permissions, quota, and platform configuration remain possible
causes, not verified diagnoses.

Direct HTTPS checks of the actual production domain returned:

| URL | Result |
| --- | --- |
| `https://project-nori.vercel.app/` | 200, Nori HTML |
| `https://project-nori.vercel.app/login/` | 200 |
| `https://project-nori.vercel.app/static/webapp/style.css` | 200 |
| `https://project-nori.vercel.app/health/` | 503, `{"status": "unavailable"}` |
| `https://project-nori.vercel.app/health/live/` | 404 |

The missing liveness endpoint and older CSS differ from this checkout and
indicate an older deployment is serving the domain. Its exact commit cannot be
confirmed without project/deployment access. The readiness failure establishes
that production is unhealthy; its response alone cannot distinguish PostgreSQL
from Redis, or establish a connection to the provisioning failure. Successful
public pages do not establish that booking or account workflows work.

During recovery, the production CSS matched the version introduced in `9f5f006`
byte-for-byte after normalizing line endings, and did not match `e63d894`.
The immediately preceding `48c6ca6` source has no `/health/live/` route and its
`/health/` checks only PostgreSQL with `SELECT 1`; it does not check Redis.
Together these observations support an outdated deployment and a failing
PostgreSQL probe. They do not identify the deployed SHA or the underlying
database error, which still require Vercel deployment/runtime access.

## Repository and deployment review

| Area | Deployment-relevant responsibility |
| --- | --- |
| `accounts` | Custom users, authentication, security questions, roles, profile photos, invitations |
| `drivers` | Driver profiles, vehicles, private database-backed verification files, payouts |
| `rides` | Quotes, routing, booking, transaction locks, dispatch, schedules, coupons, integrity migrations |
| `notifications` | Persistent notifications and Channels broadcasts through Redis |
| `payments` | Cash, optional Stripe checkout/webhooks, isolated demo wallet/payment flows |
| `ride_sharing_app` | Django settings, URLs, WSGI/ASGI, isolated test configurations |
| `webapp`, `supportdesk` | Customer/operations UI, health endpoints, support workflows |
| `templates`, `static`, `scripts` | Server-rendered UI, assets, browser checks, Vercel build |

`vercel.json` selects Django, installs `requirements.txt`, runs
`python scripts/vercel_build.py`, and uses `staticfiles`. `.python-version`
selects 3.12. The framework discovers the ASGI entrypoint, preferring it when
both ASGI and WSGI are configured, and automatically runs `collectstatic`.
This agrees with [Vercel's Django documentation](https://vercel.com/docs/frameworks/full-stack/django).

The build performs deployment checks, migration drift checks, a Redis round trip,
and database migrations. It must not be run against production as a supposedly
read-only diagnostic. The existing integrity migration stops on conflicting
records rather than deleting or merging them. `.gitignore` and `.vercelignore`
exclude local secrets, databases, documents, tools, and test artifacts.

Required production variables remain `DJANGO_SECRET_KEY`, `DATABASE_URL`
(PostgreSQL with TLS), and `REDIS_URL` (Redis protocol, not a REST URL).
Vercel system variables provide project-specific hosts and HTTPS origins.
If explicitly configured, `PUBLIC_BASE_URL` must be
`https://project-nori.vercel.app` or the actual custom HTTPS origin. Existing
Stripe and SMTP configuration must be retained for their respective features.
No secret values were read or changed in the Vercel project.

## Manual recovery and release steps

1. Approve the Vercel app's access to the **saymun** team using the supplied
   authorization link. If it expires, request a fresh team-access link. This
   enables read access to the exact deployment and integration details; it does
   not require weakening deployment protection or supplying credentials in chat.
2. Open the linked failed deployment under **saymun → project-nori → Deployments**.
   Expand the integration provisioning error and record its provider, resource ID,
   and full error. These details determine the required change; the generic error
   alone is insufficient to prescribe a particular billing or resource action.
3. In **saymun → Integrations → [identified integration] → Manage**, inspect
   **Installed Products** and the existing resource. Complete only the repair
   indicated by its actual error, such as provider reauthorization or pending
   terms. A billing/plan change needs the owner's decision. Confirm the existing
   resource is connected to `project-nori` and the Production environment. Do not
   uninstall the integration, delete a resource, or provision a replacement
   database to clear this error. If no actionable provider error is shown,
   contact Vercel support with the project, deployment ID, and failure timestamp.
4. In **project-nori → Settings → Environment Variables**, verify the required
   variable names and Production scope. If the integration supplies only an
   alternative name, have the owner map the existing connection to the name the
   app requires. Preserve the existing signing key and service credentials.
   Do not copy `.env.example`'s local HTTP origin into Production. Check the
   existing PostgreSQL/Redis resources in their provider dashboards; readiness
   must recover without disabling TLS, authentication, or rate limiting.
5. Review and approve merging the recovery pull request into `main`. No push to
   `main` has been made.
   The connected Git integration can deploy that push, including existing
   pending migrations, so arrange the existing database backup/release process
   first. Confirm the quality workflow passes on the new commit. Rerunning
   `e63d894` alone will run the original broken tests again.
6. After provisioning is repaired, redeploy the approved commit and inspect its
   deployment/build logs until it is `READY`. Verify that exact deployment is
   assigned to `project-nori.vercel.app`, then require 200 responses from both
   health endpoints, login, and assets. Complete an authorized rider/driver
   journey and document download with designated test accounts before declaring
   production healthy.

Dashboard references:
[manage native integrations](https://vercel.com/docs/integrations/install-an-integration/manage-integrations),
[Marketplace storage](https://vercel.com/docs/marketplace-storage).

## Validation

- Original SQLite suite: 377 tests, passed with 10 PostgreSQL-only skips.
- Original PostgreSQL document tests: 10 tests, reproduced the same three errors.
- Fixed document + Vercel startup/build-script tests: 24 tests passed. Production
  settings checks, ASGI/WSGI startup, required-variable rejection, TLS enforcement,
  CSRF/host checks, and production static collection ran with synthetic settings.
  Build-script service/migration ordering tests use mocks; they are not a live
  production build.
- Browser journey suite: passed, including document upload, database persistence,
  driver/staff download, booking flows, operations, and mobile layout; no browser
  errors. Uses disposable local data and a routing fixture.
- Dependency consistency, Django system checks, migration drift, JavaScript
  syntax (11 files), static collection (212 files), and whitespace checks passed.
- Full PostgreSQL 17.11 suite after the fix: all 377 tests passed in 115.227
  seconds, with no skips, including transaction/concurrency tests. Local Python
  was 3.11, Django 5.2.17, and psycopg 3.3.6. GitHub CI results for the proposed
  changes will be recorded on the recovery pull request.

## Recovery pull request and deployment approval

The owner authorized publishing a recovery PR and running GitHub CI on
`fix/nori-postgres-ci-e63d894`. Its first published commit includes a
`vercel.json` rule setting `git.deploymentEnabled` to `false` for that exact
branch, so Git integration does not deploy it without release approval.
All other branches keep their existing deployment behavior. This is an
approval safeguard, not a fix for the provisioning error; it does not disable
GitHub tests, security checks, or deployment protection. See
[Vercel Git configuration](https://vercel.com/docs/project-configuration/git-configuration).

Neither PR creation nor successful CI authorizes merging to `main`, modifying
production secrets, or releasing a deployment. Vercel access remains necessary
to identify the failing resource, inspect runtime failures, and verify the live
deployment's exact commit. The app still returned team-access HTTP 403 when
recovery resumed; a fresh authorization link was provided to the owner.

Publishing the PR was also blocked: GitHub's `create_tree` tool returned
`MCP tool call requires approval, but approval policy is never`. No commit tree,
remote branch, pull request, or new GitHub CI run was created. The workspace
contains the four proposed files, plus an ignored patch, PR description, and
step-by-step publishing instructions under `artifacts/deployment-audit/`.
An owner can publish those exact changes from an authenticated terminal, or
provide a session in which the GitHub write action can be approved.

The repeated public readiness checks still returned 503 and 404 respectively,
with no `X-Request-ID` or `Retry-After` headers. This is additional evidence
that the live app predates the current request diagnostics and liveness route.
It does not expose database credentials, the failed connection reason, or the
integration provider's provisioning error.

A full Vercel production build, provisioning repair, and redeployment remain
unverified because team access is unavailable and no release has been made.
The local test fix is reviewable; the production deployment is **not yet ready
to be declared healthy**. Existing production data, secrets, resources, and
security checks were preserved.
