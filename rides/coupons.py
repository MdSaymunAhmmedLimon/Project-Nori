from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .geo import money
from .models import PromoCode, PromoUsage, Ride, SavedCoupon
from .services import require_role


def unavailable(promo, user, *, used=None, completed=None):
    now = timezone.now()
    if not promo.is_active:
        return "This coupon is paused."
    if promo.eligible_rider_id and promo.eligible_rider_id != user.pk:
        return "This coupon is not available for your account."
    if promo.starts_at and promo.starts_at > now:
        return "This coupon has not started yet."
    if promo.expires_at and promo.expires_at <= now:
        return "This coupon has expired."
    if promo.max_uses is not None and promo.uses >= promo.max_uses:
        return "This coupon has reached its redemption limit."
    already_used = used if used is not None else PromoUsage.objects.filter(promo=promo, rider=user).exists()
    if already_used:
        return "You have already redeemed this coupon."
    if promo.first_ride_only and (completed if completed is not None else Ride.objects.filter(rider=user, status="COMPLETED").exists()):
        return "This coupon is for your first completed ride."
    return ""


def validate_code(user, code, fare, *, currency=None, lock=False):
    require_role(user, "RIDER")
    rows = PromoCode.objects.select_for_update() if lock else PromoCode.objects
    promo = rows.filter(code=code.strip().upper()).first()
    if not promo:
        raise ValidationError({"promo_code": "Coupon not found."})
    reason = unavailable(promo, user)
    if reason:
        raise ValidationError({"promo_code": reason})
    if promo.currency != (currency or settings.RIDE_CURRENCY):
        raise ValidationError({"promo_code": "This coupon uses a different currency."})
    fare = money(fare)
    if fare < promo.min_fare:
        raise ValidationError({"promo_code": f"Minimum fare: {promo.currency} {promo.min_fare}."})
    if promo.discount_percent is not None and Decimal("0") < promo.discount_percent <= Decimal("100"):
        discount = money(fare * promo.discount_percent / 100)
    elif promo.discount_flat is not None and promo.discount_flat > 0:
        discount = money(promo.discount_flat)
    else:
        raise ValidationError({"promo_code": "This coupon's discount is not configured correctly."})
    if promo.max_discount is not None:
        discount = min(discount, promo.max_discount)
    discount = max(Decimal("0.00"), min(discount, fare))
    return promo, money(fare - discount), money(discount)


@transaction.atomic
def redeem(user, booking, code):
    promo, _, discount = validate_code(user, code, booking.quote.fare, currency=booking.quote.currency, lock=True)
    promo.uses += 1
    promo.save(update_fields=["uses"])
    relation = {"ride": booking} if isinstance(booking, Ride) else {"scheduled_ride": booking}
    usage = PromoUsage.objects.create(promo=promo, rider=user, discount_applied=discount, code_snapshot=promo.code, **relation)
    # Assign the reverse cache too: callers immediately calculate payment totals.
    booking.promo_usage = usage
    return usage


def visible_coupons(user):
    require_role(user, "RIDER")
    return PromoCode.objects.filter(
        Q(is_public=True, is_active=True) | Q(eligible_rider=user) | Q(saves__rider=user) | Q(usage_records__rider=user)
    ).filter(Q(eligible_rider__isnull=True) | Q(eligible_rider=user)).distinct().annotate(
        redeemed=Exists(PromoUsage.objects.filter(promo_id=OuterRef("pk"), rider=user)),
        saved=Exists(SavedCoupon.objects.filter(promo_id=OuterRef("pk"), rider=user)),
    ).order_by("-created_at", "-pk")


def coupon_data(promo, user, *, completed=False):
    reason = unavailable(promo, user, used=promo.redeemed, completed=completed)
    return {"id": promo.pk, "code": promo.code, "description": promo.description,
            "discount_percent": str(promo.discount_percent) if promo.discount_percent is not None else None,
            "discount_flat": str(promo.discount_flat) if promo.discount_flat is not None else None,
            "max_discount": str(promo.max_discount) if promo.max_discount is not None else None,
            "min_fare": str(promo.min_fare), "currency": promo.currency, "starts_at": promo.starts_at,
            "expires_at": promo.expires_at, "first_ride_only": promo.first_ride_only,
            "redeemed": promo.redeemed, "saved": promo.saved, "available": not reason, "reason": reason}


def claim(user, code):
    require_role(user, "RIDER")
    promo = PromoCode.objects.filter(code=code.strip().upper()).first()
    if not promo or (promo.eligible_rider_id and promo.eligible_rider_id != user.pk):
        raise ValidationError({"code": "Coupon not found for your account."})
    reason = unavailable(promo, user)
    if reason:
        raise ValidationError({"code": reason})
    SavedCoupon.objects.get_or_create(rider=user, promo=promo)
    return promo
