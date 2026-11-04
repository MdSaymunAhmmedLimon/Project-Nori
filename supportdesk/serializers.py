from rest_framework import serializers

from accounts.serializers import WritableFieldsOnlyMixin
from .models import Entry, Ticket


class TicketInput(WritableFieldsOnlyMixin, serializers.Serializer):
    request_id = serializers.UUIDField()
    subject = serializers.CharField(max_length=120)
    category = serializers.ChoiceField(choices=Ticket.Category.choices)
    description = serializers.CharField(max_length=2000)
    ride_id = serializers.UUIDField(required=False, allow_null=True)


class ReplyInput(WritableFieldsOnlyMixin, serializers.Serializer):
    request_id = serializers.UUIDField()
    body = serializers.CharField(max_length=2000)


class ReopenInput(WritableFieldsOnlyMixin, serializers.Serializer):
    expected_version = serializers.IntegerField(min_value=1)
    body = serializers.CharField(max_length=2000)


class EntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = Entry
        fields = ("id", "kind", "body", "from_support", "created_at")


class TicketSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    category_label = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Ticket
        fields = ("id", "reference", "subject", "category", "category_label", "description", "ride_id",
                  "status", "status_label", "version", "created_at", "updated_at", "resolved_at")
