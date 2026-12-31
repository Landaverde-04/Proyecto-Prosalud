from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('seguridad/', include('seguridad.urls')),
    path('pacientes/', include('pacientes.urls')),
    path('consultas/', include('consultas.urls')),
    path('estetica/', include('estetica.urls')),
    path('inventario/', include('inventario.urls')),
    path('laboratorio/', include('laboratorio.urls')),
]
