"""Safe, consistent failures for browser and API clients."""

from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string

ERRORS = {
    400: ("We couldn't process that request", "Check the address or return to your dashboard and try again."),
    403: ("This page isn't available to your account", "You may need to sign in with a different account. If you need access, contact your administrator."),
    404: ("This stop isn't on the map", "The page may have moved, or the link may have expired. Let's get you back on your way."),
    500: ("We've hit a temporary roadblock", "Please try again in a moment. If you were booking or paying, check your trips before submitting again."),
}


def error_response(request, status, *, title=None, description=None):
    default_title, default_description = ERRORS[status]
    context = {
        "status": status,
        "title": title or default_title,
        "description": description or default_description,
        "request_id": getattr(request, "request_id", ""),
    }
    if request.path_info.startswith("/api/"):
        return JsonResponse({"detail": context["description"], "request_id": context["request_id"]}, status=status)
    # No RequestContext: authentication and notification processors can need
    # the very database that caused this error. Keep recovery self-contained.
    return HttpResponse(render_to_string("webapp/error.html", context), status=status)


def bad_request(request, exception):
    return error_response(request, 400)


def permission_denied(request, exception):
    return error_response(request, 403)


def page_not_found(request, exception):
    return error_response(request, 404)


def server_error(request):
    return error_response(request, 500)


def csrf_failure(request, reason=""):
    return error_response(request, 403, title="Let's refresh your session", description=(
        "This form could not be verified. Open the page again, then retry. "
        "If the problem continues, check that cookies are enabled."
    ))
