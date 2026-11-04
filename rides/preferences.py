"""Validated booking snapshots; pickup notes are never saved as account defaults."""

from rest_framework import serializers

from accounts.serializers import WritableFieldsOnlyMixin

from .models import RiderPreferences


class StrictBooleanField(serializers.BooleanField):
    def to_internal_value(self, data):
        if type(data) is not bool:
            self.fail("invalid", input=data)
        return data


class ComfortPreferencesSerializer(WritableFieldsOnlyMixin, serializers.Serializer):
    quiet_ride = StrictBooleanField(default=False)
    help_with_luggage = StrictBooleanField(default=False)


class RidePreferencesSerializer(ComfortPreferencesSerializer):
    pickup_note = serializers.CharField(max_length=300, allow_blank=True, default="")


def saved_preferences(user):
    return RiderPreferences.objects.filter(rider=user).values("quiet_ride", "help_with_luggage").first() or {
        "quiet_ride": False, "help_with_luggage": False,
    }


def booking_preferences(user, value):
    # Omitted preferences use defaults; an explicit object replaces them.
    serializer = RidePreferencesSerializer(data=saved_preferences(user) if value is None else value)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)
