from django.db import models

from core.models import ModeloBase


class TipoExamen(ModeloBase):
    codigo = models.SlugField(max_length=50, unique=True)
    nombre = models.CharField(max_length=150)

    class Meta:
        db_table = 'TipoExamenLaboratorio'
        ordering = ['nombre', 'pk']
        verbose_name = 'tipo de examen'
        verbose_name_plural = 'tipos de examen'

    def __str__(self):
        return self.nombre


class SolicitudLaboratorio(ModeloBase):
    """Se crea al confirmar la llegada. fecha_creacion es la hora de recepción."""

    orden = models.OneToOneField(
        'consultas.OrdenExamen', on_delete=models.PROTECT, related_name='solicitud_laboratorio',
    )

    class Meta:
        db_table = 'SolicitudLaboratorio'
        default_permissions = ('add', 'view')
        verbose_name = 'recepción de laboratorio'
        verbose_name_plural = 'recepciones de laboratorio'

    def __str__(self):
        return f'Recepción de orden #{self.orden_id}'


class ExamenSolicitado(ModeloBase):
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'

    solicitud = models.ForeignKey(
        SolicitudLaboratorio, on_delete=models.PROTECT, related_name='examenes',
    )
    detalle_orden = models.OneToOneField(
        'consultas.DetalleOrdenExamen', on_delete=models.PROTECT, related_name='examen_laboratorio',
    )
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)

    class Meta:
        db_table = 'ExamenSolicitadoLaboratorio'
        default_permissions = ()
        ordering = ['detalle_orden_id']
        verbose_name = 'examen solicitado'
        verbose_name_plural = 'exámenes solicitados'

    def __str__(self):
        return self.detalle_orden.tipo_examen
