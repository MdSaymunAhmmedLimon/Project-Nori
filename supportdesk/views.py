from datetime import timedelta
from functools import wraps
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from rest_framework.exceptions import APIException

from . import services
from .forms import ManageForm, ReopenForm, ReplyForm, TicketForm
from .models import Entry, Ticket


ARTICLES = [
    {"title": "Change or cancel a reservation", "category": "Planning", "text": "Open My trips to change an upcoming pickup, download a calendar reminder, or cancel. Pickup must be more than 15 minutes and no more than seven days ahead. Calendar reminders do not update automatically.", "link": "/app/", "label": "Open my dashboard"},
    {"title": "Understand your fare and receipt", "category": "Payments", "text": "Review the fare before confirming. After a completed trip, open it in My trips to view its receipt or trip summary. Use a support request if an amount needs review.", "link": "/support/new/?category=PAYMENT", "label": "Ask about a fare"},
    {"title": "How demo wallet payments work", "category": "Payments", "text": "Nori Wallet and SSLCOMMERZ demo checkout use simulated credits with no cash value. Cancelled demo bookings return their prepayment to the demo wallet. Cash trips are paid to the driver.", "link": "/app/", "label": "Open my dashboard"},
    {"title": "Left something in a vehicle?", "category": "After your trip", "text": "Open a completed trip in My trips and choose Left something behind. Describe the item, then follow its progress under Lost-item reports in My profile.", "link": "/app/", "label": "Find my trip"},
    {"title": "Make pickup easier", "category": "Planning", "text": "Add a pickup note under Make it your ride before booking. The assigned driver can see it during the trip. You can also message each other from the active trip. Save comfort preferences in My profile.", "link": "/app/", "label": "Plan a ride"},
    {"title": "Driver review and going online", "category": "Driving", "text": "Complete your driver profile, vehicle details and required documents, then follow the review feedback. Once approved, share a recent location and choose Go online to receive eligible requests.", "link": "/support/new/?category=ACCOUNT", "label": "Get account help"},
]


def scoped_rows(user):
    return Ticket.objects.filter(requester=user).select_related("ride__quote")


def filtered(rows, params):
    query = params.get("q", "").strip()[:120]
    if query:
        rows = rows.filter(Q(subject__icontains=query) | Q(description__icontains=query))
    status = params.get("status", "")
    if status == "active":
        rows = rows.exclude(status=Ticket.Status.RESOLVED)
    elif status in Ticket.Status.values:
        rows = rows.filter(status=status)
    category = params.get("category", "")
    if category in Ticket.Category.values:
        rows = rows.filter(category=category)
    return rows


def pagination(request, rows):
    params = request.GET.copy()
    params.pop("page", None)
    return {"page": Paginator(rows, 20).get_page(request.GET.get("page")), "page_query": params.urlencode()}


def form_error(form, error):
    if error.status_code == 403:
        raise PermissionDenied from error
    if error.status_code == 404:
        raise Http404 from error
    detail = error.detail
    if isinstance(detail, dict):
        detail = " ".join(f"{key}: {value}" for key, value in detail.items())
    form.add_error(None, str(detail))


def limited(user):
    key = f"support-write:{user.pk}"
    if cache.add(key, 1, timeout=60):
        return False
    try:
        return cache.incr(key) > 30
    except ValueError:
        cache.set(key, 1, timeout=60)
        return False


@login_required
@never_cache
@require_GET
def home(request):
    query = request.GET.get("q", "").strip()[:120]
    articles = [item for item in ARTICLES if query.casefold() in (item["title"] + item["text"] + item["category"]).casefold()]
    rows = scoped_rows(request.user)
    return render(request, "supportdesk/home.html", {"articles": articles, "q": query,
        "recent": rows[:3], "open_count": rows.exclude(status=Ticket.Status.RESOLVED).count()})


@login_required
@never_cache
@require_GET
def tickets(request):
    rows = filtered(scoped_rows(request.user), request.GET)
    return render(request, "supportdesk/list.html", {**pagination(request, rows), "statuses": Ticket.Status.choices,
        "categories": Ticket.Category.choices, "queue": False})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def create(request):
    form = TicketForm(request.POST if request.method == "POST" else None, user=request.user,
                      initial={"ride": request.GET.get("ride"), "category": request.GET.get("category", "TRIP")})
    if request.method == "POST" and limited(request.user):
        form.add_error(None, "Too many requests. Wait a minute before trying again.")
        return render(request, "supportdesk/create.html", {"form": form}, status=429)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data.copy()
        ride = data.pop("ride")
        try:
            ticket, _ = services.create_ticket(request.user, **data, ride_id=ride.pk if ride else None)
        except APIException as error:
            form_error(form, error)
        else:
            messages.success(request, "Your request is in. Follow replies and progress here.")
            return redirect("supportdesk:detail", pk=ticket.pk)
    return render(request, "supportdesk/create.html", {"form": form}, status=400 if form.errors else 200)


def detail_context(request, ticket, *, queue=False, form=None):
    entries = ticket.entries.select_related("author")
    if not queue:
        entries = entries.exclude(kind=Entry.Kind.NOTE)
    # Chronological pages; open the newest page unless a page is requested.
    paginator = Paginator(entries, 30)
    page = paginator.get_page(request.GET.get("page", paginator.num_pages))
    if form is None:
        form = ManageForm(initial={"expected_version": ticket.version, "action": "claim" if ticket.assigned_to_id != request.user.pk else "reply"}) if queue else (
            ReopenForm(initial={"expected_version": ticket.version}) if ticket.status == Ticket.Status.RESOLVED else ReplyForm())
    return {"ticket": ticket, "entries": page, "form": form, "queue": queue,
            "can_manage": services.can_manage(request.user), "section": "tickets"}


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def detail(request, pk):
    ticket = get_object_or_404(scoped_rows(request.user), pk=pk)
    form = None
    if request.method == "POST":
        # The action is explicit so a reply never becomes a reopen after a race.
        reopening = request.POST.get("action") == "reopen"
        form = ReopenForm(request.POST) if reopening else ReplyForm(request.POST)
        if limited(request.user):
            form.add_error(None, "Too many updates. Wait a minute before trying again.")
            return render(request, "supportdesk/detail.html", detail_context(request, ticket, form=form), status=429)
        if form.is_valid():
            try:
                if reopening:
                    services.reopen(request.user, pk, **form.cleaned_data)
                else:
                    services.reply(request.user, pk, **form.cleaned_data)
            except APIException as error:
                ticket.refresh_from_db()
                if error.status_code == 409:
                    data = request.POST.copy()
                    data["expected_version"] = ticket.version
                    data.setdefault("request_id", str(uuid.uuid4()))
                    form = ReopenForm(data) if ticket.status == Ticket.Status.RESOLVED else ReplyForm(data)
                form_error(form, error)
            else:
                messages.success(request, "Request reopened." if reopening else "Reply sent.")
                return redirect("supportdesk:detail", pk=pk)
    return render(request, "supportdesk/detail.html", detail_context(request, ticket, form=form), status=400 if form and form.errors else 200)


def queue_permission(view):
    @wraps(view)
    @login_required
    @never_cache
    def wrapped(request, *args, **kwargs):
        if not request.user.is_active or not request.user.has_perm("supportdesk.view_ticket"):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapped


@queue_permission
@require_GET
def queue(request):
    all_rows = Ticket.objects.all()
    counts = all_rows.aggregate(open=Count("pk", filter=Q(status="OPEN")), review=Count("pk", filter=Q(status="IN_REVIEW")),
        waiting=Count("pk", filter=Q(status="WAITING")), unassigned=Count("pk", filter=Q(assigned_to__isnull=True) & ~Q(status="RESOLVED")))
    rows = filtered(all_rows, request.GET).select_related("requester", "assigned_to", "ride__quote")
    if "status" not in request.GET:
        rows = rows.exclude(status=Ticket.Status.RESOLVED)
    if request.GET.get("assigned") == "mine":
        rows = rows.filter(assigned_to=request.user)
    elif request.GET.get("assigned") == "unassigned":
        rows = rows.filter(assigned_to__isnull=True)
    if request.GET.get("age") == "24h":
        rows = rows.exclude(status=Ticket.Status.RESOLVED).filter(updated_at__lt=timezone.now() - timedelta(hours=24))
    rows = rows.order_by("updated_at", "id")
    return render(request, "supportdesk/list.html", {**pagination(request, rows), "counts": counts,
        "statuses": Ticket.Status.choices, "categories": Ticket.Category.choices, "queue": True, "section": "tickets"})


@queue_permission
@require_http_methods(["GET", "POST"])
def queue_detail(request, pk):
    ticket = get_object_or_404(Ticket.objects.select_related("requester", "assigned_to", "ride__quote"), pk=pk)
    form = None
    if request.method == "POST":
        if not services.can_manage(request.user):
            raise PermissionDenied
        form = ManageForm(request.POST)
        if limited(request.user):
            form.add_error(None, "Too many updates. Wait a minute before trying again.")
            return render(request, "supportdesk/detail.html", detail_context(request, ticket, queue=True, form=form), status=429)
        if form.is_valid():
            try:
                services.manage_ticket(request.user, pk, **form.cleaned_data)
            except APIException as error:
                form_error(form, error)
                ticket.refresh_from_db()
                if error.status_code == 409:
                    # Show current thread and preserve the draft for a reviewed retry.
                    form.data = form.data.copy()
                    form.data["expected_version"] = ticket.version
            else:
                messages.success(request, "Request updated.")
                return redirect("supportdesk:queue-detail", pk=pk)
    return render(request, "supportdesk/detail.html", detail_context(request, ticket, queue=True, form=form), status=400 if form and form.errors else 200)
