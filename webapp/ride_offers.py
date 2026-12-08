import uuid
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from drivers.models import DriverProfile
from rides.models import DriverRideOffer, SavedPlace


class DepartureEditForm(forms.ModelForm):
    fare = forms.DecimalField(min_value=Decimal("0.01"), max_digits=10, decimal_places=2)
    departure = forms.DateTimeField(
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
    )

    class Meta:
        model = DriverRideOffer
        fields = ("departure", "fare")

    def clean_departure(self):
        departure = self.cleaned_data["departure"]
        if departure <= timezone.now():
            raise forms.ValidationError("Choose a future departure.")
        return departure


class RideOfferForm(DepartureEditForm):
    origin_lat = forms.DecimalField(min_value=-90, max_value=90, decimal_places=6)
    origin_lon = forms.DecimalField(min_value=-180, max_value=180, decimal_places=6)
    destination_lat = forms.DecimalField(min_value=-90, max_value=90, decimal_places=6)
    destination_lon = forms.DecimalField(min_value=-180, max_value=180, decimal_places=6)

    class Meta:
        model = DriverRideOffer
        fields = ["origin", "destination", "departure", "fare"]
        widgets = {
            "origin": forms.TextInput(attrs={"id": "offer-origin-label", "autocomplete": "off", "placeholder": "Search pickup address"}),
            "destination": forms.TextInput(attrs={"id": "offer-destination-label", "autocomplete": "off", "placeholder": "Search destination address"}),
        }

    def clean(self):
        data = super().clean()
        if data.get("origin") and data["origin"].casefold() == data.get("destination", "").casefold():
            self.add_error("destination", "Choose a destination different from the starting point.")
        return data


def eligible_drivers():
    return DriverProfile.objects.filter(
        user__is_active=True, user__role="DRIVER",
        verification_status=DriverProfile.Verification.APPROVED,
        license_expiry_date__gte=timezone.localdate(),
    ).exclude(pk__in=DriverProfile.objects.blocked_from_rides().values('pk'))


def departure_groups(driver):
    groups = {name: [] for name in ("Active · Upcoming", "Booked", "Completed", "Cancelled", "Expired")}
    now = timezone.now()
    for offer in driver.driverrideoffer_set.select_related("booking").order_by("departure", "pk"):
        if offer.cancelled_at or (offer.booking_id and offer.booking.status == "CANCELLED"):
            name = "Cancelled"
        elif offer.booking_id:
            name = "Completed" if offer.booking.status == "COMPLETED" else "Booked"
        else:
            name = "Expired" if offer.departure <= now else "Active · Upcoming"
        groups[name].append(offer)
    return groups.items()


def dashboard_offers(request):
    places = SavedPlace.objects.filter(user=request.user)
    matches = places.filter(Q(address__iexact=OuterRef("origin")) | Q(address__iexact=OuterRef("destination")))
    offers = DriverRideOffer.objects.filter(
        cancelled_at__isnull=True, booking__isnull=True, departure__gt=timezone.now(), driver_id__in=eligible_drivers().values("user_id"),
    ).select_related("driver").annotate(saved_match=Exists(matches)).order_by("-saved_match", "departure", "pk")
    return Paginator(offers, 10).get_page(request.GET.get("offer_page"))


@transaction.atomic
def confirm_offer(customer, offer_id, method, channel, *, outcome="", reviewed_fare=None, reviewed_departure=None):
    from payments.demo import attach_prepayment, prepay_quote
    from rides.geo import money
    from rides.models import ACTIVE_STATUSES, Ride
    from rides.services import Conflict, create_quote, generate_verification_pin, record_status, require_role

    require_role(customer, "RIDER")
    if method not in ("CASH", "WALLET", "SSL_DEMO"):
        raise Conflict("Choose a payment method.")
    get_user_model().objects.select_for_update().get(pk=customer.pk)
    if not str(offer_id).isdecimal() or len(str(offer_id)) > 18:
        raise Conflict("Choose a valid offer.")
    offer = get_object_or_404(DriverRideOffer.objects.select_for_update(), pk=offer_id)
    if offer.booking_id and offer.booking.rider_id == customer.pk:
        return offer.booking
    profile = DriverProfile.objects.select_for_update().get(user_id=offer.driver_id)
    if (offer.cancelled_at or offer.booking_id or offer.departure <= timezone.now() or not offer.coordinates
            or not eligible_drivers().filter(pk=profile.pk).exists()):
        raise Conflict("This offer is no longer available.")
    if ((reviewed_fare is not None and reviewed_fare != str(offer.fare))
            or (reviewed_departure is not None and reviewed_departure != offer.departure.isoformat())):
        raise Conflict("This departure changed. Review the updated offer before booking.")
    if Ride.objects.filter(Q(rider=customer) | Q(driver_id=offer.driver_id), status__in=ACTIVE_STATUSES).exists():
        raise Conflict("You or the rider already have an active trip.")
    coords = offer.coordinates
    quote = create_quote(customer, dict(pickup_label=offer.origin, destination_label=offer.destination,
        pickup_latitude=Decimal(coords["origin_lat"]), pickup_longitude=Decimal(coords["origin_lon"]),
        destination_latitude=Decimal(coords["destination_lat"]), destination_longitude=Decimal(coords["destination_lon"]),
        vehicle_class=profile.vehicle.vehicle_class if hasattr(profile, "vehicle") else "STANDARD"))
    quote.fare, quote.platform_fee = offer.fare, money(offer.fare * Decimal("0.20"))
    quote.rate_per_km = quote.distance_fare = quote.vat_amount = quote.service_charge = None
    quote.save()
    prepaid = prepay_quote(customer, quote, method, demo_channel=channel, demo_outcome=outcome)
    ride = Ride.objects.create(rider=customer, driver_id=offer.driver_id, quote=quote,
        request_id=uuid.uuid4(), accepted_at=timezone.now(), verification_pin=generate_verification_pin(),
        payment_method=method)
    attach_prepayment(ride, prepaid)
    offer.booking = ride
    offer.save(update_fields=["booking"])
    record_status(ride, Ride.Status.ACCEPTED, f"Offer confirmed for {timezone.localtime(offer.departure):%d %b %H:%M}.")
    return ride
