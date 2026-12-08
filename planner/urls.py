from django.urls import path

from . import views

urlpatterns = [
    path("api/<path:route>", views.dispatch),
]
