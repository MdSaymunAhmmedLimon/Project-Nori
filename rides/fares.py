"""Agreed coupon savings follow the booking, without rewriting its road quote."""
from decimal import Decimal
from .geo import money

VEHICLE_RATES = {"MOTO": 15, "STANDARD": 25, "COMFORT": 30, "XL": 33}
PASSENGER_LIMITS = {"MOTO": 1, "STANDARD": 2, "COMFORT": 2, "XL": 6}


def quote_charges(distance, vehicle_class):
    rate = VEHICLE_RATES[vehicle_class]
    subtotal = money(distance * rate)
    vat = money(subtotal * Decimal("0.15"))
    service = Decimal("40.00")
    return {"rate_per_km": rate, "distance_fare": subtotal, "vat_amount": vat,
            "service_charge": service, "fare": subtotal + vat + service}


def fare_summary(booking):
    usage = getattr(booking, "promo_usage", None)
    quote = booking.quote
    discount = min(quote.fare, usage.discount_applied) if usage else Decimal("0.00")
    total = money(quote.fare - discount)
    fee = money(quote.platform_fee * total / quote.fare) if quote.fare else Decimal("0.00")
    if quote.platform_fee == money(quote.fare * Decimal("0.20")):
        fee = money(total * Decimal("0.20"))
    return {"original_fare": str(quote.fare), "discount_applied": str(discount), "total_fare": str(total),
            "platform_fee": str(fee), "currency": quote.currency,
            "coupon_code": (usage.code_snapshot or usage.promo.code) if usage else ""}
