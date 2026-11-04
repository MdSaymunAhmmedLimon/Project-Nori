from django.urls import path
from . import api

urlpatterns = [
    path("tickets/", api.TicketList.as_view()),
    path("tickets/<uuid:pk>/", api.TicketDetail.as_view()),
    path("tickets/<uuid:pk>/entries/", api.TicketEntries.as_view()),
    path("tickets/<uuid:pk>/reopen/", api.TicketReopen.as_view()),
]
