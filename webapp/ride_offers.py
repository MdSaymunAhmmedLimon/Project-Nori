from django import forms
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from drivers.models import DriverProfile
from rides.models import DriverRideOffer, SavedPlace


class RideOfferForm(forms.ModelForm):
    class Meta:
        model = DriverRideOffer
        fields = ["origin", "destination", "departure"]
        widgets = {
            "origin": forms.TextInput(attrs={"list": "offer-saved-places"}),
            "destination": forms.TextInput(attrs={"list": "offer-saved-places"}),
            "departure": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def clean_departure(self):
        departure = self.cleaned_data["departure"]
        if departure <= timezone.now():
            raise forms.ValidationError("Choose a future departure.")
        return departure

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
    )


def dashboard_offers(request):
    places = SavedPlace.objects.filter(user=request.user)
    matches = places.filter(Q(address__iexact=OuterRef("origin")) | Q(address__iexact=OuterRef("destination")))
    offers = DriverRideOffer.objects.filter(
        departure__gt=timezone.now(), driver_id__in=eligible_drivers().values("user_id"),
    ).select_related("driver").annotate(saved_match=Exists(matches)).order_by("-saved_match", "departure", "pk")
    return Paginator(offers, 10).get_page(request.GET.get("offer_page"))
