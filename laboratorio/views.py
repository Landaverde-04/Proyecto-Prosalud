from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, F, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from consultas.models import DetalleOrdenExamen, OrdenExamen
from core.clinica_activa import clinica_activa, formulario_de_otra_clinica
from core.paginacion import es_ajax, paginar

from .models import ExamenSolicitado, SolicitudLaboratorio


def clinica_con_laboratorio(request):
    clinica = clinica_activa(request)
    if not clinica or not clinica.usa_laboratorio:
        raise PermissionDenied
    return clinica


def detalles_prosalud():
    return DetalleOrdenExamen.objects.filter(activo=True, destino=DetalleOrdenExamen.Destino.PROSALUD)


def ordenes_laboratorio(clinica):
    return OrdenExamen.objects.filter(
        activo=True, fecha_emision__isnull=False, persona__activo=True, consulta__activo=True,
        consulta__expediente__activo=True, consulta__expediente__clinica=clinica,
        consulta__expediente__persona_id=F('persona_id'),
    ).filter(Exists(detalles_prosalud().filter(orden_id=OuterRef('pk'))))


def ordenes_con_datos(ordenes):
    return ordenes.select_related(
        'persona', 'creado_por', 'emitida_por', 'consulta__doctor', 'solicitud_laboratorio__creado_por',
    ).prefetch_related(Prefetch('detalles', queryset=detalles_prosalud(), to_attr='detalles_prosalud'))


@require_GET
@never_cache
@login_required
@permission_required('laboratorio.view_solicitudlaboratorio', raise_exception=True)
def cola(request):
    clinica = clinica_con_laboratorio(request)
    recibidas = request.GET.get('estado') == 'recibidas'
    busqueda = request.GET.get('q', '').strip()[:100]
    ordenes = ordenes_laboratorio(clinica)
    ordenes = ordenes.filter(solicitud_laboratorio__isnull=not recibidas)
    numero = busqueda.removeprefix('#')
    if numero.isascii() and numero.isdecimal() and len(numero) <= 18:
        ordenes = ordenes.filter(pk=int(numero))
    else:
        for palabra in busqueda.split():
            ordenes = ordenes.filter(
                Q(persona__nombres__unaccent__icontains=palabra)
                | Q(persona__apellidos__unaccent__icontains=palabra),
            )

    fecha = 'solicitud_laboratorio__fecha_creacion' if recibidas else 'fecha_emision'
    pagina = paginar(ordenes_con_datos(ordenes).order_by(fecha, 'pk'), request)
    plantilla = 'laboratorio/resultados_cola.html' if es_ajax(request) else 'laboratorio/cola.html'
    return render(request, plantilla, {
        'recibidas': recibidas, 'busqueda': busqueda, 'pagina': pagina,
    })


@require_GET
@never_cache
@login_required
@permission_required('laboratorio.view_solicitudlaboratorio', raise_exception=True)
def detalle_orden(request, orden_id):
    clinica = clinica_con_laboratorio(request)
    orden = get_object_or_404(ordenes_con_datos(ordenes_laboratorio(clinica)), pk=orden_id)
    solicitud = getattr(orden, 'solicitud_laboratorio', None)
    return render(request, 'laboratorio/detalle_orden.html', {
        'orden': orden,
        'solicitud': solicitud,
        'examenes': solicitud.examenes.select_related('detalle_orden') if solicitud else (),
    })


@require_POST
@never_cache
@login_required
@permission_required(('laboratorio.view_solicitudlaboratorio', 'laboratorio.add_solicitudlaboratorio'),
                     raise_exception=True)
def recibir_orden(request, orden_id):
    clinica = clinica_con_laboratorio(request)
    if formulario_de_otra_clinica(request, clinica):
        raise PermissionDenied

    with transaction.atomic():
        # Serializa la recepción: dos envíos sobre la misma orden comparten una solicitud.
        orden = get_object_or_404(
            ordenes_laboratorio(clinica).select_for_update(of=('self',)), pk=orden_id,
        )
        solicitud, creada = SolicitudLaboratorio.objects.get_or_create(
            orden=orden, defaults={'creado_por': request.user, 'modificado_por': request.user},
        )
        if creada:
            ExamenSolicitado.objects.bulk_create([
                ExamenSolicitado(
                    solicitud=solicitud, detalle_orden=detalle,
                    creado_por=request.user, modificado_por=request.user,
                )
                for detalle in detalles_prosalud().filter(orden=orden)
            ])
    if creada:
        messages.success(request, 'Recepción confirmada.')
    else:
        messages.info(request, 'Esta orden ya había sido recibida.')
    return redirect('laboratorio:detalle_orden', orden_id=orden_id)
