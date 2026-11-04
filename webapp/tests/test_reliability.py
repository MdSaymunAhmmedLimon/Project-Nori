"""Recovery, cache privacy, diagnostics, and health endpoint contracts."""

import json
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.db import DatabaseError
from django.http import HttpResponse
from django.test import Client, RequestFactory, SimpleTestCase, override_settings
from django.urls import include, path

from webapp.errors import server_error
from webapp.middleware import RequestDiagnosticsMiddleware


def broken_view(request):
    raise RuntimeError("private-provider-key-and-database-details")


def denied_view(request):
    raise PermissionDenied("private internal permission")


def invalid_view(request):
    raise SuspiciousOperation("private internal validation")


urlpatterns = [
    path("test-failure/", broken_view),
    path("api/test-failure/", broken_view),
    path("test-denied/", denied_view),
    path("test-invalid/", invalid_view),
    path("", include("ride_sharing_app.urls")),
]
handler400 = "webapp.errors.bad_request"
handler403 = "webapp.errors.permission_denied"
handler404 = "webapp.errors.page_not_found"
handler500 = "webapp.errors.server_error"


@override_settings(DEBUG=False, ROOT_URLCONF=__name__, ALLOWED_HOSTS=["testserver"])
class RecoveryTests(SimpleTestCase):
    def test_browser_errors_are_useful_without_disclosing_internal_details(self):
        for url, status in [("/missing/", 404), ("/test-denied/", 403), ("/test-invalid/", 400), ("/test-failure/", 500)]:
            with self.subTest(status=status):
                response = Client(raise_request_exception=False).get(url)
                self.assertContains(response, "Go to dashboard", status_code=status)
                self.assertContains(response, "Support reference", status_code=status)
                self.assertContains(response, response["X-Request-ID"], status_code=status)
                self.assertNotContains(response, "private", status_code=status)
                self.assertIn("no-store", response["Cache-Control"])

    def test_unhandled_api_errors_and_unknown_routes_return_json(self):
        for url, status in [("/api/test-failure/", 500), ("/api/unknown/", 404)]:
            with self.subTest(url=url):
                response = Client(raise_request_exception=False).get(url)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response["Content-Type"], "application/json")
                self.assertEqual(response.json()["request_id"], response["X-Request-ID"])
                self.assertNotIn("private", response.content.decode())

    def test_csrf_recovery_preserves_security_and_hides_reason(self):
        response = Client(enforce_csrf_checks=True).post("/login/", {"username": "someone"})
        self.assertContains(response, "refresh your session", status_code=403)
        self.assertNotContains(response, "CSRF cookie not set", status_code=403)

    def test_error_renderer_never_runs_database_context_processors(self):
        request = RequestFactory().get("/test-failure/")
        request.request_id = "a" * 32
        with patch("webapp.context_processors.workspace_access", side_effect=AssertionError("Must not access the database")):
            response = server_error(request)
        self.assertContains(response, "temporary roadblock", status_code=500)

    def test_request_ids_are_unique_and_generated_by_server(self):
        first = self.client.get("/health/live/", HTTP_X_REQUEST_ID="untrusted-client-value")
        second = self.client.get("/health/live/")
        self.assertRegex(first["X-Request-ID"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(first["X-Request-ID"], second["X-Request-ID"])
        self.assertNotEqual(first["X-Request-ID"], "untrusted-client-value")

    def test_diagnostics_do_not_log_query_strings_bodies_or_actual_paths(self):
        with self.assertLogs("nori.requests", level="WARNING") as captured:
            response = self.client.post("/api/missing/private-token/?answer=secret", {"password": "hidden-password"})
        record = json.loads(captured.records[-1].getMessage())
        self.assertEqual(record["request_id"], response["X-Request-ID"])
        self.assertEqual(record["route"], "unmatched")
        self.assertEqual(record["status"], 404)
        self.assertGreaterEqual(record["duration_ms"], 0)
        for sensitive in ("private-token", "secret", "hidden-password"):
            self.assertNotIn(sensitive, str(captured.output))

    def test_private_responses_are_not_cached_but_static_assets_can_be(self):
        factory = RequestFactory()
        for path_name, content_type, private in [
            ("/app/", "text/html", True),
            ("/api/auth/me/", "application/json", True),
            ("/share/private-token/", "text/html", True),
            ("/static/webapp/app.js", "application/javascript", False),
        ]:
            with self.subTest(path=path_name):
                middleware = RequestDiagnosticsMiddleware(lambda request: HttpResponse("ok", content_type=content_type))
                response = middleware(factory.get(path_name))
                self.assertEqual("no-store" in response.get("Cache-Control", ""), private)
                self.assertEqual(response.get("X-Robots-Tag") == "noindex, nofollow", private)

    def test_health_liveness_works_without_a_database(self):
        with patch("webapp.health.connection") as database:
            database.cursor.side_effect = DatabaseError("private database details")
            live = self.client.get("/health/live/")
            ready = self.client.get("/health/")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json(), {"status": "ok"})
        self.assertEqual(ready.status_code, 503)
        self.assertEqual(ready.json(), {"status": "unavailable"})
        self.assertEqual(ready["Retry-After"], "10")
        self.assertIn("no-store", ready["Cache-Control"])

    def test_health_endpoints_accept_head_and_reject_writes(self):
        response = self.client.head("/health/live/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")
        for url in ("/health/", "/health/live/"):
            self.assertEqual(self.client.post(url).status_code, 405)

    def test_readiness_requires_a_working_cache_and_hides_service_errors(self):
        with patch("webapp.health.connection"), patch("webapp.health.cache") as cache:
            cache.set.side_effect = ConnectionError("private Redis connection details")
            response = self.client.get("/health/")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"status": "unavailable"})
            self.assertEqual(self.client.get("/health/live/").status_code, 200)

    def test_readiness_checks_cache_round_trip_and_cleans_its_probe(self):
        with patch("webapp.health.connection"), patch("webapp.health.cache") as cache:
            cache.get.return_value = None
            self.assertEqual(self.client.get("/health/").status_code, 503)
            cache.get.return_value = "ok"
            self.assertEqual(self.client.get("/health/").status_code, 200)
            self.assertEqual(cache.delete.call_count, 2)
            keys = [call.args[0] for call in cache.set.call_args_list]
            self.assertNotEqual(keys[0], keys[1])
