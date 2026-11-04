import uuid

from django import forms
from django.db.models import Q

from rides.models import Ride
from .models import Ticket


class TripChoice(forms.ModelChoiceField):
    def label_from_instance(self, ride):
        return f"{ride.quote.pickup_label} → {ride.quote.destination_label} · {ride.created_at:%d %b %Y}"


class TicketForm(forms.Form):
    request_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    category = forms.ChoiceField(choices=Ticket.Category.choices, label="What can we help with?")
    ride = TripChoice(queryset=Ride.objects.none(), required=False, empty_label="General request — no trip", label="Related trip (optional)")
    subject = forms.CharField(max_length=120, label="A short summary", widget=forms.TextInput(attrs={"placeholder": "Tell us what happened"}))
    description = forms.CharField(max_length=2000, label="Details", widget=forms.Textarea(attrs={"rows": 6, "placeholder": "Include what happened and what would help resolve it."}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        recent_ids = Ride.objects.filter(Q(rider=user) | Q(driver=user)).order_by("-created_at").values("pk")[:100]
        self.fields["ride"].queryset = Ride.objects.filter(pk__in=recent_ids).select_related("quote").order_by("-created_at")


class ReplyForm(forms.Form):
    request_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
    body = forms.CharField(max_length=2000, label="Your reply", widget=forms.Textarea(attrs={"rows": 5}))


class ReopenForm(forms.Form):
    expected_version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    body = forms.CharField(max_length=2000, label="What still needs attention?", widget=forms.Textarea(attrs={"rows": 5}))


class ManageForm(forms.Form):
    expected_version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    action = forms.ChoiceField(choices=[("claim", "Assign to me"), ("release", "Release assignment"),
        ("review", "Mark in review"), ("reply", "Send reply & await customer"), ("note", "Add private note"), ("resolve", "Resolve with a reply")])
    body = forms.CharField(max_length=2000, required=False, label="Message", widget=forms.Textarea(attrs={"rows": 6}),
                           help_text="Required for replies, private notes and resolution. Private notes are visible only to the support team.")

    def clean(self):
        data = super().clean()
        if data.get("action") in {"reply", "note", "resolve"} and not data.get("body"):
            self.add_error("body", "Add a message for this action.")
        return data
