from django.urls import path

from . import views


urlpatterns = [
    path('', views.index, name='index'),
    path('api/state', views.api_state, name='api_state'),
    path('api/speed', views.api_speed, name='api_speed'),
    path('api/toggle', views.api_toggle, name='api_toggle'),
]


