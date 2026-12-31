import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def conservar_ordenes_existentes(apps, schema_editor):
    OrdenExamen = apps.get_model('consultas', 'OrdenExamen')
    # Antes de habilitar borradores, guardar la orden ya la dejaba emitida.
    OrdenExamen.objects.using(schema_editor.connection.alias).update(
        fecha_emision=models.F('fecha_creacion'),
        emitida_por_id=models.F('creado_por_id'),
    )


class Migration(migrations.Migration):
    dependencies = [
        ('consultas', '0016_orden_examen_destino'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='ordenexamen',
            name='fecha_emision',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='ordenexamen',
            name='emitida_por',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='ordenes_examen_emitidas', to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(conservar_ordenes_existentes, migrations.RunPython.noop),
    ]
