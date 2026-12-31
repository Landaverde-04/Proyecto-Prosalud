from django.contrib.auth.management import create_permissions
from django.db import migrations


CATALOGO = (
    ('hemograma', 'Hemograma'),
    ('general-orina', 'Examen general de orina'),
    ('general-heces', 'Examen general de heces'),
    ('glucosa', 'Glucosa'),
    ('creatinina-serica', 'Creatinina sérica'),
)
ROLES = ('Laboratorio', 'Doctora Administradora')
PERMISOS = ('view_solicitudlaboratorio', 'add_solicitudlaboratorio')


def cargar_catalogo(apps, schema_editor):
    TipoExamen = apps.get_model('laboratorio', 'TipoExamen')
    base = schema_editor.connection.alias
    for codigo, nombre in CATALOGO:
        TipoExamen.objects.using(base).get_or_create(codigo=codigo, defaults={'nombre': nombre})


def roles_y_permisos(apps, base):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    permisos = list(Permission.objects.using(base).filter(
        content_type__app_label='laboratorio', codename__in=PERMISOS,
    ))
    roles = Group.objects.using(base).filter(name__in=ROLES)
    return roles, permisos


def asignar_permisos(apps, schema_editor):
    base = schema_editor.connection.alias
    configuracion = apps.get_app_config('laboratorio')
    # Las migraciones de datos corren antes de que post_migrate cree los permisos.
    modulo_anterior = getattr(configuracion, 'models_module', None)
    try:
        configuracion.models_module = True
        create_permissions(configuracion, apps=apps, using=base, verbosity=0)
    finally:
        configuracion.models_module = modulo_anterior
    roles, permisos = roles_y_permisos(apps, base)
    for rol in roles:
        rol.permissions.add(*permisos)


def retirar_permisos(apps, schema_editor):
    roles, permisos = roles_y_permisos(apps, schema_editor.connection.alias)
    for rol in roles:
        rol.permissions.remove(*permisos)


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('consultas', '0016_orden_examen_destino'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('laboratorio', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(cargar_catalogo, migrations.RunPython.noop),
        migrations.RunPython(asignar_permisos, retirar_permisos),
    ]
