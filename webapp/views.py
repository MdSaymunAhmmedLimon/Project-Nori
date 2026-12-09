from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from zoneinfo import ZoneInfo
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import ValidationError

from accounts.models import User
from drivers.models import DriverProfile
from payments.models import DEMO_METHODS, Payment
from rides.models import ACTIVE_STATUSES, DriverRideOffer, Ride

from .forms import RegistrationForm
from .ride_offers import DepartureEditForm, RideOfferForm, dashboard_offers, departure_groups, eligible_drivers


def auth_limited(request):
    key = f"web_auth:{request.META.get('REMOTE_ADDR', '')}"
    if cache.add(key, 1, timeout=60):
        return False
    try:
        return cache.incr(key) > 30
    except ValueError:
        cache.set(key, 1, timeout=60)
        return False


class WebLoginView(LoginView):
    template_name = "webapp/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        if not self.get_redirect_url():
            from accounts.access import dashboard_url
            from django.urls import reverse
            return reverse(dashboard_url(self.request.user))
        return super().get_success_url()

    def post(self, request, *args, **kwargs):
        if auth_limited(request):
            return render(request, self.template_name, {"form": self.get_form(), "rate_error": "Too many attempts. Please wait a minute."}, status=429)
        return super().post(request, *args, **kwargs)


def home(request):
    return render(request, "webapp/home.html", {"public_map": {
        "tileUrl": settings.MAP_TILE_URL, "attribution": settings.MAP_ATTRIBUTION,
        "latitude": settings.MAP_CENTER_LATITUDE, "longitude": settings.MAP_CENTER_LONGITUDE,
    }})


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("webapp:dashboard")
    form = RegistrationForm(request.POST or None, initial={"role": "DRIVER" if request.GET.get("role") == "driver" else "RIDER"})
    if request.method == "POST":
        if auth_limited(request):
            return render(request, "webapp/register.html", {"form": form, "rate_error": "Too many attempts. Please wait a minute."}, status=429)
        if form.is_valid():
            try:
                user = form.save()
            except ValidationError:
                form.add_error(None, "That username or email was just registered. Please choose another.")
            else:
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                return redirect("webapp:dashboard")
    return render(request, "webapp/register.html", {"form": form})


@login_required
@ensure_csrf_cookie
@require_http_methods(["GET", "HEAD", "POST"])
def dashboard(request):
    from accounts.access import dashboard_url
    destination = dashboard_url(request.user)
    if destination != "webapp:dashboard" and request.GET.get("workspace") != "personal":
        return redirect(destination)
    config = {
        "user": {"id": request.user.pk, "role": request.user.role, "name": request.user.get_full_name() or request.user.username},
        "currency": settings.RIDE_CURRENCY, "cardPayments": settings.CARD_PAYMENTS_ENABLED,
        "map": {"tileUrl": settings.MAP_TILE_URL, "attribution": settings.MAP_ATTRIBUTION,
                "latitude": settings.MAP_CENTER_LATITUDE, "longitude": settings.MAP_CENTER_LONGITUDE},
    }
    can_post = request.user.role == "DRIVER" and eligible_drivers().filter(user=request.user).exists()
    with timezone.override(ZoneInfo("Asia/Dhaka")):
        form = RideOfferForm(request.POST if request.method == "POST" else None)
        if request.method == "POST":
            form.is_valid()
    offer_error = ""
    if request.method == "POST" and "confirm_offer" in request.POST:
        from django.http import JsonResponse
        from rest_framework.exceptions import APIException
        from .ride_offers import confirm_offer
        try:
            ride = confirm_offer(
                request.user, request.POST.get("confirm_offer"), request.POST.get("method"),
                request.POST.get("channel"), outcome=request.POST.get("demo_outcome", ""),
                reviewed_fare=request.POST.get("reviewed_fare"),
                reviewed_departure=request.POST.get("reviewed_departure"),
            )
        except APIException as exc:
            offer_error = str(exc.detail)
            if request.headers.get("Accept") == "application/json":
                detail = exc.detail.get("detail", offer_error) if isinstance(exc.detail, dict) else offer_error
                return JsonResponse({"detail": detail}, status=exc.status_code)
        else:
            if request.headers.get("Accept") == "application/json":
                return JsonResponse({"id": str(ride.pk), "quote_id": str(ride.quote_id)})
            return redirect(reverse("webapp:dashboard") + f"?ride={ride.pk}")
    elif request.method == "POST":
        if not can_post:
            raise PermissionDenied
        if form.is_valid():
            form.instance.coordinates = {key: str(form.cleaned_data[key]) for key in ('origin_lat', 'origin_lon', 'destination_lat', 'destination_lon')}
            form.instance.driver = request.user
            form.save()
            return redirect(reverse("webapp:dashboard") + "?workspace=personal#ride-offers")
    return render(request, "webapp/dashboard.html", {
        "app_config": config, "offer_error": offer_error,
        "commission_dues": Payment.objects.filter(ride__driver=request.user, commission_due_at__isnull=False, commission_paid_at__isnull=True),
        "restricted_until": DriverProfile.objects.filter(user=request.user, restricted_until__gt=timezone.now()).values_list("restricted_until", flat=True).first(), "offers": dashboard_offers(request), "can_post_offer": can_post,
        "departure_groups": departure_groups(request.user) if request.user.role == "DRIVER" else (),
        "now": timezone.now(), "offer_form": form, "offer_places": request.user.saved_places.all(),
    })


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def receipt(request, ride_id):
    from rides.fares import fare_summary
    payment = get_object_or_404(
        Payment.objects.select_related("ride__quote", "ride__rider", "ride__driver").filter(
            Q(ride__rider=request.user) | Q(ride__driver=request.user),
            Q(ride__status=Ride.Status.COMPLETED) | Q(method__in=DEMO_METHODS),
        ),
        ride_id=ride_id,
    )
    can_checkout = (settings.CARD_PAYMENTS_ENABLED and payment.method == "CARD"
                    and payment.status == Payment.Status.PENDING and payment.ride.rider_id == request.user.pk)
    return render(request, "webapp/receipt.html", {
        "can_checkout": can_checkout,
        "payment": payment, "ride": payment.ride,
        "driver_copy": request.user.pk == payment.ride.driver_id,
        "driver_net": payment.amount - payment.platform_fee,
        "fare_summary": fare_summary(payment.ride),
    })


@login_required
@never_cache
@require_http_methods(["POST"])
def receipt_checkout(request, ride_id):
    from django.contrib import messages
    from payments.services import create_checkout
    from rest_framework.exceptions import APIException

    get_object_or_404(Payment, ride_id=ride_id, ride__rider=request.user)
    try:
        destination = create_checkout(request.user, ride_id)
    except APIException as exc:
        detail = exc.detail.get("detail") if isinstance(exc.detail, dict) else exc.detail
        messages.error(request, detail)
        destination = None
    return redirect(destination or reverse("webapp:receipt", args=[ride_id]))


@never_cache
@require_http_methods(["GET", "HEAD"])
def shared_trip(request, token):
    return render(request, "webapp/shared_trip.html", {"share_token": token})


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def operations(request):
    from accounts.access import can_view
    from django.core.exceptions import PermissionDenied
    if not can_view(request.user, "accounts.view_operations"):
        raise PermissionDenied
    from rides.models import LostItem, SOSAlert, SurgePricingRule, Ride, ACTIVE_STATUSES
    from drivers.models import DriverProfile
    from payments.models import DemoPrepayment, Payment
    from accounts.models import User
    from django.db.models import Count, Q, Sum
    from django.db.models.functions import TruncDate
    from django.utils import timezone
    import datetime

    # Existing metrics
    user_counts = User.objects.aggregate(total=Count("id"), drivers=Count("id", filter=Q(role="DRIVER")))
    ride_counts = Ride.objects.aggregate(
        total=Count("id"), active=Count("id", filter=Q(status__in=ACTIVE_STATUSES)),
        completed=Count("id", filter=Q(status="COMPLETED")),
        cancelled=Count("id", filter=Q(status="CANCELLED")),
        rider_cancelled=Count("id", filter=Q(status="CANCELLED", cancelled_by__role="RIDER")),
        driver_cancelled=Count("id", filter=Q(status="CANCELLED", cancelled_by__role="DRIVER")),
    )
    driver_counts = DriverProfile.objects.aggregate(
        pending=Count("id", filter=Q(verification_status="PENDING")),
        online=Count("id", filter=Q(is_online=True)),
        approved=Count("id", filter=Q(verification_status="APPROVED")),
    )
    users_count = user_counts["total"]
    active_count = ride_counts["active"]
    completed_count = ride_counts["completed"]
    pending_count = driver_counts["pending"]
    recent_rides = Ride.objects.select_related("rider", "driver", "quote")[:20]
    revenue = Payment.objects.filter(status="PAID").exclude(method__in=["WALLET", "SSL_DEMO"]).values("currency").annotate(gross=Sum("amount"), fees=Sum("platform_fee"))

    # NEW: SOS Alerts
    sos_alerts = SOSAlert.objects.select_related("ride__rider", "ride__driver", "raised_by").order_by("-created_at")[:20]
    unresolved_sos = SOSAlert.objects.filter(resolved_at__isnull=True).count()

    # NEW: Driver verification queue
    pending_drivers = DriverProfile.objects.filter(
        verification_status="PENDING"
    ).select_related("user", "vehicle").prefetch_related("documents").order_by("created_at")[:20]

    # NEW: Revenue analytics (last 30 days daily breakdown)
    thirty_days_ago = timezone.now() - datetime.timedelta(days=30)
    daily_revenue = list(
        Payment.objects.filter(status="PAID", created_at__gte=thirty_days_ago).exclude(method__in=["WALLET", "SSL_DEMO"])
        .annotate(date=TruncDate("created_at"))
        .values("date")
        .annotate(
            total=Sum("amount"),
            fees=Sum("platform_fee"),
            cash=Sum("amount", filter=Q(method="CASH")),
            card=Sum("amount", filter=Q(method="CARD")),
            count=Count("id"),
        )
        .order_by("date")
    )
    # Find max for chart scaling
    max_daily = max((d["total"] or 0 for d in daily_revenue), default=0) if daily_revenue else 0
    max_daily_val = float(max_daily) if max_daily else 0
    for day in daily_revenue:
        tot = float(day["total"] or 0)
        day["percent"] = round((tot / max_daily_val * 100), 1) if max_daily_val > 0 else 0

    # 30-day totals
    revenue_30d_total = sum((d["total"] or 0 for d in daily_revenue), 0)
    revenue_30d_fees = sum((d["fees"] or 0 for d in daily_revenue), 0)
    revenue_30d_cash = sum((d["cash"] or 0 for d in daily_revenue), 0)
    revenue_30d_card = sum((d["card"] or 0 for d in daily_revenue), 0)

    # NEW: Cancellation analytics
    total_rides = ride_counts["total"]
    cancelled_rides = Ride.objects.filter(status="CANCELLED")
    cancelled_count = ride_counts["cancelled"]
    cancellation_rate = round((cancelled_count / total_rides * 100), 1) if total_rides else 0
    rider_cancelled = ride_counts["rider_cancelled"]
    driver_cancelled = ride_counts["driver_cancelled"]
    recent_cancellations = cancelled_rides.select_related("rider", "driver", "quote").order_by("-cancelled_at")[:10]
    # Top cancellation reasons
    cancel_reasons = list(
        cancelled_rides.exclude(cancellation_reason="")
        .values("cancellation_reason")
        .annotate(count=Count("id"))
        .order_by("-count")[:5]
    )

    # NEW: Surge rules
    surge_rules = SurgePricingRule.objects.all()[:20]

    # NEW: Platform totals
    total_drivers = user_counts["drivers"]
    online_drivers = driver_counts["online"]
    approved_drivers = driver_counts["approved"]

    from django.db.models.functions import Coalesce
    from django.db.models import Case, When, F
    online = DemoPrepayment.objects.annotate(refund=Case(
        When(status="REFUNDED", then=Coalesce("quote__ride__payment__refunded_amount", "amount")),
        default=F("amount") * 0,
    ))
    context = {
        "open_lost_items": LostItem.objects.exclude(status__in=["RETURNED", "NOT_FOUND"]).count(),
        "users_count": users_count,
        "active_count": active_count,
        "completed_count": completed_count,
        "pending_count": pending_count,
        "recent_rides": recent_rides,
        "revenue": revenue,
        "online_payments": online.select_related("quote__ride__payment").order_by("-created_at")[:25],
        "online_totals": online.values("currency").annotate(count=Count("id"), gross=Sum("amount"), refunds=Sum("refund")),
        "sos_alerts": sos_alerts,
        "unresolved_sos": unresolved_sos,
        "pending_drivers": pending_drivers,
        "daily_revenue": daily_revenue,
        "max_daily": float(max_daily) if max_daily else 1,
        "revenue_30d_total": revenue_30d_total,
        "revenue_30d_fees": revenue_30d_fees,
        "revenue_30d_cash": revenue_30d_cash,
        "revenue_30d_card": revenue_30d_card,
        "cancelled_count": cancelled_count,
        "cancellation_rate": cancellation_rate,
        "rider_cancelled": rider_cancelled,
        "driver_cancelled": driver_cancelled,
        "recent_cancellations": recent_cancellations,
        "cancel_reasons": cancel_reasons,
        "surge_rules": surge_rules,
        "total_drivers": total_drivers,
        "online_drivers": online_drivers,
        "approved_drivers": approved_drivers,
    }
    return render(request, "webapp/operations.html", context)



@login_required
@require_http_methods(["POST"])
def report_remittance(request, pk):
    payment = get_object_or_404(Payment, pk=pk, ride__driver=request.user, commission_due_at__isnull=False, commission_paid_at__isnull=True)
    if request.POST.get("checkout"):
        from payments.services import create_checkout
        from rest_framework.exceptions import APIException
        try:
            url = create_checkout(request.user, payment.ride_id, commission=True)
        except APIException as exc:
            from django.contrib import messages
            messages.error(request, str(exc.detail))
        else:
            if url:
                return redirect(url)
        return redirect("webapp:dashboard")
    reference = request.POST.get("reference", "").strip()
    if reference and len(reference) <= 100:
        Payment.objects.filter(pk=payment.pk, commission_paid_at__isnull=True).update(remittance_reference=reference)
    return redirect("webapp:dashboard")


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def payment_confirmation(request, pk):
    from payments.models import DemoPrepayment
    payment = get_object_or_404(DemoPrepayment.objects.select_related("quote"), quote_id=pk, user=request.user)
    ride = Ride.objects.filter(quote_id=pk, rider=request.user).first()
    return render(request, "webapp/payment_confirmation.html", {"payment": payment, "ride": ride})


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def quote_invoice(request, pk):
    from rides.models import RideQuote
    from rides.services import validate_promo
    quote = get_object_or_404(RideQuote, pk=pk, rider=request.user)
    method = request.GET.get("method", "CASH")
    if method not in DEMO_METHODS and method != "CASH" and not (method == "CARD" and settings.CARD_PAYMENTS_ENABLED):
        from django.http import Http404
        raise Http404
    prepaid = getattr(quote, "demo_prepayment", None)
    if prepaid:
        method = prepaid.method
    total = prepaid.amount if prepaid else quote.fare
    if not prepaid and request.GET.get("coupon"):
        try:
            _, total, _ = validate_promo(request.user, request.GET["coupon"], total, currency=quote.currency)
        except ValidationError as exc:
            from django.http import HttpResponseBadRequest
            return HttpResponseBadRequest("Coupon unavailable. Refresh the quote.")
    return render(request, "webapp/quote_invoice.html", {"expired": quote.expires_at <= timezone.now(), "discount": quote.fare - total, "quote": quote, "prepaid": prepaid, "total": total, "method": dict(Ride.PaymentMethod.choices)[method]})


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def offer_invoice(request, pk):
    from rides.models import DriverRideOffer
    from django.http import Http404
    method = request.GET.get("method", "CASH")
    if request.user.role != "RIDER" or method != "CASH" and method not in DEMO_METHODS:
        raise Http404
    offer = get_object_or_404(DriverRideOffer, pk=pk, cancelled_at__isnull=True, booking__isnull=True, fare__isnull=False,
        departure__gt=timezone.now(), driver_id__in=eligible_drivers().values("user_id"))
    return render(request, "webapp/quote_invoice.html", {"offer": offer, "total": offer.fare,
        "currency": settings.RIDE_CURRENCY, "method": dict(Ride.PaymentMethod.choices)[method]})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def manage_offer(request, pk):
    if request.user.role != "DRIVER":
        raise PermissionDenied
    offer = get_object_or_404(DriverRideOffer.objects.select_for_update(), driver=request.user, pk=pk)
    if offer.booking_id:
        from decimal import Decimal, InvalidOperation
        from rest_framework.exceptions import APIException
        from rides.services import cancellation_preview, transition_ride

        try:
            preview = cancellation_preview(request.user, offer.booking_id)
            if request.method == "POST":
                if request.POST.get("action") != "cancel" or not request.POST.get("status"):
                    raise PermissionDenied
                transition_ride(request.user, offer.booking_id, "cancel", reason="Rider cancelled departure",
                                expected_status=request.POST["status"],
                                expected_cancellation_fee=Decimal(request.POST.get("fee", "")))
                return redirect(reverse("webapp:dashboard") + "?workspace=personal#ride-offers")
        except (APIException, InvalidOperation) as exc:
            return render(request, "webapp/manage_offer.html", {
                "offer": offer, "error": getattr(exc, "detail", "Review the cancellation terms again."),
            }, status=409)
        return render(request, "webapp/manage_offer.html", {"offer": offer, "preview": preview})
    editable = not offer.booking_id and not offer.cancelled_at and offer.departure > timezone.now()
    action = request.POST.get("action")
    with timezone.override(ZoneInfo("Asia/Dhaka")):
        form = DepartureEditForm(request.POST if action == "edit" else None, instance=offer)
        if request.method == "POST":
            if action == "delete":
                offer.delete()
            elif action == "cancel" and editable:
                offer.cancelled_at = timezone.now()
                offer.save(update_fields=["cancelled_at"])
            elif action == "edit" and editable and eligible_drivers().filter(user=request.user).exists():
                if not form.is_valid():
                    return render(request, "webapp/manage_offer.html", {"offer": offer, "form": form, "editable": True}, status=422)
                form.save()
            else:
                raise PermissionDenied
            return redirect(reverse("webapp:dashboard") + "?workspace=personal#ride-offers")
        return render(request, "webapp/manage_offer.html", {"offer": offer, "form": form, "editable": editable})
