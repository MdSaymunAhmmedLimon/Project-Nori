"""Request diagnostics without recording customer data or credentials."""

import json
import logging
from time import perf_counter
from uuid import uuid4

from django.utils.cache import add_never_cache_headers

logger = logging.getLogger("nori.requests")


class RequestDiagnosticsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Always generate this locally; arbitrary incoming IDs are not trusted.
        request.request_id = uuid4().hex
        started = perf_counter()
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        match = getattr(request, "resolver_match", None)
        # Do not evaluate a lazy session user here: error pages must also work
        # during a database outage. API responses and private HTML are never cached.
        if (
            response.status_code >= 400
            or request.path_info.startswith(("/api/", "/app/", "/operations/", "/support/", "/share/", "/health/", "/password/"))
            or response.get("Content-Type", "").startswith("text/html")
        ):
            add_never_cache_headers(response)
        if request.path_info.startswith(("/api/", "/app/", "/operations/", "/support/", "/share/", "/password/")):
            response["X-Robots-Tag"] = "noindex, nofollow"
        if response.status_code >= 400:
            logger.log(logging.ERROR if response.status_code >= 500 else logging.WARNING, json.dumps({
                "event": "http_error",
                "request_id": request.request_id,
                "method": request.method,
                # Route patterns contain placeholders, never real share tokens,
                # ride identifiers, query strings, request bodies, or usernames.
                "route": match.route if match else "unmatched",
                "status": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000, 1),
            }))
        return response
