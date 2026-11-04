"""Agreed coupon savings follow the booking, without rewriting its road quote."""
from decimal import Decimal
from .geo import money


def fare_summary(booking):
    usage = getattr(booking, "promo_usage", None)
    quote = booking.quote
    discount = min(quote.fare, usage.discount_applied) if usage else Decimal("0.00")
    total = money(quote.fare - discount)
    fee = money(quote.platform_fee * total / quote.fare) if quote.fare else Decimal("0.00")
    return {"original_fare": str(quote.fare), "discount_applied": str(discount), "total_fare": str(total),
            "platform_fee": str(fee), "currency": quote.currency,
            "coupon_code": (usage.code_snapshot or usage.promo.code) if usage else ""}
