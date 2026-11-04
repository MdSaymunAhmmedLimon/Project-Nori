from django.utils.cache import add_never_cache_headers
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import Entry, Ticket
from .serializers import EntrySerializer, ReplyInput, ReopenInput, TicketInput, TicketSerializer


class PrivateMixin:
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "support"

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        add_never_cache_headers(response)
        return response


class TicketList(PrivateMixin, generics.ListAPIView):
    serializer_class = TicketSerializer

    def get_queryset(self):
        rows = Ticket.objects.filter(requester=self.request.user)
        status = self.request.query_params.get("status")
        if status in Ticket.Status.values:
            rows = rows.filter(status=status)
        return rows

    def post(self, request):
        data = TicketInput(data=request.data)
        data.is_valid(raise_exception=True)
        ticket, created = services.create_ticket(request.user, **data.validated_data)
        return Response(TicketSerializer(ticket).data, status=201 if created else 200)


class TicketDetail(PrivateMixin, generics.RetrieveAPIView):
    serializer_class = TicketSerializer

    def get_queryset(self):
        return Ticket.objects.filter(requester=self.request.user)


class TicketEntries(PrivateMixin, generics.ListAPIView):
    serializer_class = EntrySerializer

    def get_queryset(self):
        ticket = generics.get_object_or_404(Ticket, pk=self.kwargs["pk"], requester=self.request.user)
        return ticket.entries.exclude(kind=Entry.Kind.NOTE)

    def post(self, request, pk):
        data = ReplyInput(data=request.data)
        data.is_valid(raise_exception=True)
        ticket, created = services.reply(request.user, pk, **data.validated_data)
        return Response(TicketSerializer(ticket).data, status=201 if created else 200)


class TicketReopen(PrivateMixin, APIView):
    def post(self, request, pk):
        data = ReopenInput(data=request.data)
        data.is_valid(raise_exception=True)
        ticket = services.reopen(request.user, pk, **data.validated_data)
        return Response(TicketSerializer(ticket).data)
