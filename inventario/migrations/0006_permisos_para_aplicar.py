"""
Da a la Enfermera el permiso de ver y marcar aplicaciones (INV-03). No abre
el expediente: las ve en su propia pantalla de pendientes.
"""
from django.contrib.auth.management import create_permissions
from django.db import migrations

CODIGOS = ['view_aplicacion', 'change_aplicacion']


def dar_permisos(apps, schema_editor):
    configuracion = apps.get_app_config('consultas')
    configuracion.models_module = True
    create_permissions(configuracion, apps=apps, verbosity=0)
    configuracion.models_module = None
    rol = apps.get_model('auth', 'Group').objects.filter(name='Enfermera').first()
    if rol:
        rol.permissions.add(*apps.get_model('auth', 'Permission').objects.filter(
            content_type__app_label='consultas', codename__in=CODIGOS))


def quitar_permisos(apps, schema_editor):
    rol = apps.get_model('auth', 'Group').objects.filter(name='Enfermera').first()
    if rol:
        rol.permissions.remove(*apps.get_model('auth', 'Permission').objects.filter(
            content_type__app_label='consultas', codename__in=CODIGOS))


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0005_insumos_aplicados'),
        ('consultas', '0015_aplicacion_tipo_opcional'),
    ]

    operations = [migrations.RunPython(dar_permisos, quitar_permisos)]
