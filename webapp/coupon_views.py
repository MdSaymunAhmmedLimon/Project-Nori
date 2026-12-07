"""Rider coupon collection and permission-scoped campaign management."""
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import APIException

from drivers.review import audit
from rides.coupons import claim, coupon_data, visible_coupons
from rides.models import PromoCode, Ride


class ClaimForm(forms.Form):
    code = forms.RegexField(r"^[A-Za-z0-9_-]+$", max_length=20, label="Coupon code")


class CampaignForm(forms.ModelForm):
    code = forms.RegexField(r"^[A-Za-z0-9_-]+$", max_length=20)
    min_fare = forms.DecimalField(min_value=0, decimal_places=2, max_digits=10, initial=0)
    max_uses = forms.IntegerField(min_value=1, required=False, label="Total redemptions (blank for unlimited)")

    class Meta:
        model = PromoCode
        fields = ("code", "description", "discount_percent", "discount_flat", "max_discount", "min_fare",
                  "max_uses", "starts_at", "expires_at", "is_public", "first_ride_only")
        widgets = {name: forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
                   for name in ("starts_at", "expires_at")}
        labels = {"starts_at": "Starts at (UTC)", "expires_at": "Expires at (UTC)",
                  "is_public": "Show in the customer coupon wallet", "first_ride_only": "Only before the customer's first completed trip"}

    def clean_code(self):
        return self.cleaned_data["code"].upper()

    def clean(self):
        data = super().clean()
        if (data.get("discount_percent") is None) == (data.get("discount_flat") is None):
            raise forms.ValidationError("Choose one discount: percentage or flat amount.")
        start, end = data.get("starts_at"), data.get("expires_at")
        if end and (end <= timezone.now() or (start and end <= start)):
            self.add_error("expires_at", "Expiry must be after the start and in the future.")
        if data.get("max_discount") and data.get("discount_percent") is None:
            self.add_error("max_discount", "A savings cap is only needed for percentage discounts.")
        return data


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def wallet(request):
    if request.user.role != "RIDER":
        return HttpResponseForbidden("The coupon wallet is available to customer accounts.")
    form = ClaimForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            promo = claim(request.user, form.cleaned_data["code"])
        except APIException as exc:
            detail = exc.detail
            form.add_error("code", str(next(iter(detail.values()))) if isinstance(detail, dict) else str(detail))
        else:
            messages.success(request, f"{promo.code} saved. Apply it when you review your fare.")
            return redirect("webapp:coupon-wallet")
    completed = Ride.objects.filter(rider=request.user, status="COMPLETED").exists()
    page = Paginator(visible_coupons(request.user), 12).get_page(request.GET.get("page"))
    coupons = [coupon_data(promo, request.user, completed=completed) for promo in page]
    return render(request, "webapp/coupons.html", {"form": form, "coupons": coupons, "page_obj": page})


@login_required
@permission_required("rides.view_promocode", raise_exception=True)
@never_cache
@require_http_methods(["GET", "POST"])
def campaigns(request):
    form = CampaignForm(request.POST if request.method == "POST" and request.POST.get("action") == "create" else None)
    error, status = "", 200
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            if not request.user.has_perm("rides.add_promocode"):
                return HttpResponseForbidden("You do not have permission to create campaigns.")
            if form.is_valid():
                try:
                    with transaction.atomic():
                        promo = form.save(commit=False)
                        promo.currency = settings.RIDE_CURRENCY
                        promo.save()
                        audit(request.user, promo, "Created coupon campaign")
                except IntegrityError:
                    if not PromoCode.objects.filter(code=form.cleaned_data["code"]).exists():
                        raise
                    form.add_error("code", "This code was just created. Choose a different code.")
                else:
                    messages.success(request, f"Campaign {promo.code} created.")
                    return redirect("webapp:coupon-campaigns")
        elif action in ("pause", "resume"):
            if not request.user.has_perm("rides.change_promocode"):
                return HttpResponseForbidden("You do not have permission to manage campaigns.")
            try:
                campaign_id = int(request.POST.get("campaign", ""))
            except (TypeError, ValueError):
                campaign_id = 0
            if not 1 <= campaign_id <= 9223372036854775807:
                campaign_id = 0
            with transaction.atomic():
                promo = get_object_or_404(PromoCode.objects.select_for_update(), pk=campaign_id)
                if str(promo.version) != request.POST.get("version"):
                    error, status = "This campaign changed. Review its current state and try again.", 409
                else:
                    promo.is_active = action == "resume"
                    promo.version += 1
                    promo.save(update_fields=["is_active", "version"])
                    audit(request.user, promo, f"Campaign {action}")
                    messages.success(request, f"{promo.code} {'resumed' if promo.is_active else 'paused'}.")
                    return redirect("webapp:coupon-campaigns")
        else:
            error, status = "Choose a valid campaign action.", 400
    page = Paginator(PromoCode.objects.order_by("-created_at", "-pk"), 20).get_page(request.GET.get("page"))
    return render(request, "webapp/coupon_campaigns.html", {"form": form, "page_obj": page,
        "error": error, "section": "coupons", "currency": settings.RIDE_CURRENCY}, status=status)
