from django.urls import path
from . import views

app_name = "supportdesk"
urlpatterns = [
    path("", views.home, name="home"),
    path("requests/", views.tickets, name="tickets"),
    path("new/", views.create, name="create"),
    path("queue/", views.queue, name="queue"),
    path("queue/<uuid:pk>/", views.queue_detail, name="queue-detail"),
    path("<uuid:pk>/", views.detail, name="detail"),
]
