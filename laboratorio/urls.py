from django.urls import path

from . import views

app_name = 'laboratorio'

urlpatterns = [
    path('', views.cola, name='cola'),
    path('ordenes/<int:orden_id>/', views.detalle_orden, name='detalle_orden'),
    path('ordenes/<int:orden_id>/recibir/', views.recibir_orden, name='recibir_orden'),
]
