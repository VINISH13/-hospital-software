from django.urls import path

from . import views

app_name = "appointments"

urlpatterns = [
    path("", views.appointment_list, name="list"),
    path("new/", views.appointment_create, name="create"),
    path("book/", views.book, name="book"),
    path("mine/", views.my_appointments, name="my"),
    path("<int:pk>/<str:action>/", views.appointment_action, name="action"),
    path("queue/", views.queue, name="queue"),
    path("api/slots/", views.slots_api, name="slots_api"),
    path("api/queue/", views.queue_api, name="queue_api"),
]
