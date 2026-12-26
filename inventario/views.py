from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from core.clinica_activa import clinica_activa, formulario_de_otra_clinica
from core.paginacion import es_ajax, paginar

from .exportar import excel
from .forms import AjusteForm, EntradaForm, FiltroMovimientosForm, ProductoForm, SalidaForm
from .models import Lote, MovimientoInventario, Producto
from .servicios import ExistenciaInsuficiente, LoteCambio, ajustar_lote, registrar_salida

MENSAJE_OTRA_CLINICA = 'El inventario solo está disponible en la clínica médica.'


def clinica_con_inventario(request):
    """La clinica activa, si lleva inventario. None si no (la estetica o sin clinica)."""
    clinica = clinica_activa(request)
    return clinica if clinica and clinica.usa_inventario else None


def producto_de_la_clinica(clinica, producto_id):
    return get_object_or_404(Producto, pk=producto_id, clinica=clinica)


def filtrar_productos(request, clinica):
    """Los productos con los filtros de la URL: los usan la lista y las exportaciones."""
    productos = Producto.objects.filter(clinica=clinica).con_existencia()

    consulta = request.GET.get('q', '').strip()
    if consulta:
        productos = productos.filter(
            Q(nombre__unaccent__icontains=consulta)
            | Q(presentacion__unaccent__icontains=consulta)
            | Q(descripcion__unaccent__icontains=consulta)
        )

    uso = request.GET.get('uso', '')
    if uso == 'venta':
        productos = productos.filter(se_vende=True)
    elif uso == 'insumo':
        productos = productos.filter(se_usa_en_clinica=True)

    # Por defecto solo los activos: los desactivados se consultan aparte.
    estado = request.GET.get('estado', 'activos')
    if estado == 'activos':
        productos = productos.filter(activo=True)
    elif estado == 'inactivos':
        productos = productos.filter(activo=False)

    # Existencia baja: la minima o menos, incluidos los que no tienen nada.
    existencia = request.GET.get('existencia', '')
    if existencia == 'baja':
        productos = productos.filter(existencia__lte=F('stock_minimo'))

    vence = request.GET.get('vence', '')
    if vence in ('por_vencer', 'vencido'):
        productos = productos.con_lotes(vence)

    return productos, {'consulta': consulta, 'uso': uso, 'estado': estado,
                       'existencia': existencia, 'vence': vence}


@login_required
@permission_required('inventario.view_producto', raise_exception=True)
def lista_productos(request):
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')

    productos, filtros = filtrar_productos(request, clinica)
    total = productos.count()
    activos = Producto.objects.filter(clinica=clinica, activo=True)
    contexto = {
        'pagina': paginar(productos, request),
        'total': total,
        **filtros,
        'hay_filtros': filtros['estado'] != 'activos' or any(
            filtros[campo] for campo in ('consulta', 'uso', 'existencia', 'vence')),
        # Aviso arriba de la lista: no cambia con la busqueda.
        'cuantos_bajos': activos.con_existencia_baja().count(),
        'cuantos_por_vencer': activos.con_lotes('por_vencer').count(),
        'cuantos_vencidos': activos.con_lotes('vencido').count(),
    }
    plantilla = 'inventario/resultados_productos.html' if es_ajax(request) else 'inventario/lista_productos.html'
    return render(request, plantilla, contexto)


def guardar_producto(request, clinica, producto=None):
    """Alta y edicion comparten todo menos el mensaje final."""
    form = ProductoForm(request.POST or None, instance=producto, clinica=clinica)
    if request.method == 'POST':
        if formulario_de_otra_clinica(request, clinica):
            messages.warning(
                request,
                f'Cambiaste de clínica en otra pestaña. Ahora trabajas en {clinica.nombre}: '
                'revisa los datos y vuelve a guardar.',
            )
        elif form.is_valid():
            nuevo = form.save(commit=False)
            if producto is None:
                nuevo.clinica = clinica
                nuevo.creado_por = request.user
            nuevo.modificado_por = request.user
            nuevo.save()
            messages.success(
                request, f'Producto {"actualizado" if producto else "registrado"}: {nuevo}.')
            return redirect('inventario:lista_productos')

    return render(request, 'inventario/form_producto.html', {
        'form': form,
        'producto': producto,
        'accion': 'Editar' if producto else 'Nuevo',
    })


@login_required
@permission_required('inventario.add_producto', raise_exception=True)
def crear_producto(request):
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    return guardar_producto(request, clinica)


@login_required
@permission_required('inventario.change_producto', raise_exception=True)
def editar_producto(request, producto_id):
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    return guardar_producto(request, clinica, producto_de_la_clinica(clinica, producto_id))


@require_POST
@login_required
@permission_required('inventario.change_producto', raise_exception=True)
def cambiar_estado_producto(request, producto_id):
    """Los productos no se eliminan: se desactivan, como todo en el sistema."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    producto = producto_de_la_clinica(clinica, producto_id)
    producto.activo = not producto.activo
    producto.modificado_por = request.user
    producto.save(update_fields=['activo', 'modificado_por', 'fecha_modificacion'])
    messages.success(
        request, f'Producto {"activado" if producto.activo else "desactivado"}: {producto}.')
    return redirect('inventario:lista_productos')


@login_required
@permission_required('inventario.view_producto', raise_exception=True)
def detalle_producto(request, producto_id):
    """Datos del producto, su existencia y sus lotes, del que vence primero al ultimo (INV-02)."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    producto = producto_de_la_clinica(clinica, producto_id)
    existencia = producto.calcular_existencia()
    lotes = producto.lotes.filter(activo=True)
    movimientos = None
    if request.user.has_perm('inventario.view_movimientoinventario'):
        movimientos = (MovimientoInventario.objects.filter(lote__producto=producto)
                       .select_related('lote', 'creado_por')[:10])
    return render(request, 'inventario/detalle_producto.html', {
        'producto': producto,
        'existencia': existencia,
        'existencia_baja': existencia <= producto.stock_minimo,
        'lotes': lotes,
        'lotes_con_existencia': [lote for lote in lotes if lote.cantidad_actual > 0],
        'lotes_agotados': [lote for lote in lotes if lote.cantidad_actual == 0],
        'movimientos': movimientos,
    })


@login_required
@permission_required('inventario.add_lote', raise_exception=True)
def registrar_entrada(request, producto_id):
    """
    Entrada de un producto: crea el lote y deja el movimiento en el
    historial, las dos cosas juntas o ninguna.
    """
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    producto = producto_de_la_clinica(clinica, producto_id)
    if not producto.activo:
        messages.error(request, f'{producto} está desactivado: actívalo antes de darle entrada.')
        return redirect('inventario:detalle_producto', producto_id=producto.pk)

    form = EntradaForm(request.POST or None)
    if request.method == 'POST':
        if formulario_de_otra_clinica(request, clinica):
            messages.warning(
                request,
                f'Cambiaste de clínica en otra pestaña. Ahora trabajas en {clinica.nombre}: '
                'revisa los datos y vuelve a guardar.',
            )
        elif form.is_valid():
            with transaction.atomic():
                lote = form.save(commit=False)
                lote.producto = producto
                lote.cantidad_actual = lote.cantidad_inicial
                lote.creado_por = lote.modificado_por = request.user
                lote.save()
                MovimientoInventario.objects.create(
                    lote=lote, tipo=MovimientoInventario.Tipo.ENTRADA, cantidad=lote.cantidad_inicial,
                    referencia=lote.referencia, creado_por=request.user, modificado_por=request.user,
                )
            messages.success(request, f'Entrada registrada: {lote.cantidad_inicial} de {producto}.')
            return redirect('inventario:detalle_producto', producto_id=producto.pk)

    return render(request, 'inventario/form_entrada.html', {
        'form': form,
        'producto': producto,
        'existencia': producto.calcular_existencia(),
    })


@require_GET
@never_cache
@login_required
@permission_required('inventario.view_producto', raise_exception=True)
def buscar_insumos(request):
    """Busqueda en tiempo real de insumos para una aplicacion (INV-03). La consume insumos.js."""
    clinica = clinica_con_inventario(request)
    palabras = request.GET.get('q', '')[:100].split()
    if clinica is None or len(''.join(palabras)) < 2:
        return JsonResponse({'resultados': []})
    productos = Producto.objects.filter(clinica=clinica, activo=True, se_usa_en_clinica=True).con_existencia()
    for palabra in palabras:
        productos = productos.filter(Q(nombre__unaccent__icontains=palabra)
                                     | Q(presentacion__unaccent__icontains=palabra))
    return JsonResponse({'resultados': [
        {'id': p.pk, 'texto': str(p), 'unidad': p.get_unidad_display().lower(),
         'existencia': p.existencia, 'baja': p.existencia <= p.stock_minimo}
        for p in productos[:10]
    ]})


def aviso_otra_pestana(request, clinica):
    messages.warning(
        request,
        f'Cambiaste de clínica en otra pestaña. Ahora trabajas en {clinica.nombre}: '
        'revisa los datos y vuelve a guardar.',
    )


@never_cache
@login_required
@permission_required('inventario.change_lote', raise_exception=True)
def salida(request, producto_id):
    """Salida del producto: se toma del lote que vence primero (INV-04)."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    producto = producto_de_la_clinica(clinica, producto_id)
    form = SalidaForm(request.POST or None)
    if request.method == 'POST':
        if formulario_de_otra_clinica(request, clinica):
            aviso_otra_pestana(request, clinica)
        elif form.is_valid():
            datos = form.cleaned_data
            try:
                registrar_salida(producto, datos['cantidad'], datos['motivo'], datos['referencia'], request.user)
            except ExistenciaInsuficiente as error:
                form.add_error('cantidad', f'No alcanza: quedan {error.disponible}.')
            else:
                messages.success(request, f'Salida registrada: {datos["cantidad"]} de {producto}.')
                return redirect('inventario:detalle_producto', producto_id=producto.pk)
    return render(request, 'inventario/form_movimiento.html', {
        'form': form, 'producto': producto, 'titulo': 'Registrar salida', 'boton': 'Registrar salida',
        'detalle': f'{producto} · existencia actual: {producto.calcular_existencia()}',
        'nota': 'Se toma primero del lote que vence primero.',
    })


@never_cache
@login_required
@permission_required('inventario.change_lote', raise_exception=True)
def ajuste(request, lote_id):
    """Deja el lote en lo contado: conteo, daño, pérdida o desecho de lo vencido (INV-04)."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    lote = get_object_or_404(Lote.objects.select_related('producto'), pk=lote_id, activo=True,
                             producto__clinica=clinica)
    inicial = {'contado': lote.cantidad_actual, 'visto': lote.cantidad_actual}
    form = AjusteForm(request.POST or None, initial=inicial)
    if request.method == 'POST':
        if formulario_de_otra_clinica(request, clinica):
            aviso_otra_pestana(request, clinica)
        elif form.is_valid():
            datos = form.cleaned_data
            try:
                diferencia = ajustar_lote(lote, datos['contado'], datos['visto'], datos['motivo'], request.user)
            except LoteCambio:
                lote.refresh_from_db()
                # Se redibuja con la cantidad nueva, para volver a contar sobre ella.
                form = AjusteForm(initial={'contado': lote.cantidad_actual, 'visto': lote.cantidad_actual,
                                           'motivo': datos['motivo']})
                messages.warning(
                    request, f'El lote cambió mientras lo contabas: ahora tiene {lote.cantidad_actual}. '
                             'No se ajustó nada. Revisa y vuelve a guardar.')
            else:
                if diferencia:
                    messages.success(request, f'Lote ajustado a {datos["contado"]} ({diferencia:+d}).')
                else:
                    messages.info(request, 'Lo contado coincide con el sistema: no hubo nada que ajustar.')
                return redirect('inventario:detalle_producto', producto_id=lote.producto_id)
    return render(request, 'inventario/form_movimiento.html', {
        'form': form, 'producto': lote.producto, 'titulo': 'Ajustar lote', 'boton': 'Guardar ajuste',
        'detalle': f'{lote.producto} · lote {lote.numero_lote or "sin número"} · en el sistema: {lote.cantidad_actual}',
        'nota': 'La diferencia queda en el historial con su motivo.',
    })


def filtrar_movimientos(request, clinica):
    """Los movimientos con los filtros de la URL: los usan el reporte y su exportacion."""
    lista = MovimientoInventario.objects.filter(lote__producto__clinica=clinica).select_related(
        'lote__producto', 'creado_por', 'insumo__aplicacion__consulta__expediente__persona')
    filtro = FiltroMovimientosForm(request.GET)
    if filtro.is_valid():
        datos = filtro.cleaned_data
        for palabra in datos['q'].split():
            lista = lista.filter(Q(lote__producto__nombre__unaccent__icontains=palabra)
                                 | Q(lote__producto__presentacion__unaccent__icontains=palabra)
                                 | Q(lote__numero_lote__icontains=palabra))
        if datos['tipo']:
            lista = lista.filter(tipo=datos['tipo'])
        if datos['desde']:
            lista = lista.filter(fecha__date__gte=datos['desde'])
        if datos['hasta']:
            lista = lista.filter(fecha__date__lte=datos['hasta'])
    else:
        # Con un filtro mal escrito no se muestra todo como si fuera el resultado.
        lista = lista.none()
    return lista, filtro


@never_cache
@login_required
@permission_required('inventario.view_movimientoinventario', raise_exception=True)
def movimientos(request):
    """Reporte de movimientos por fechas, tipo y producto (INV-04)."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    lista, filtro = filtrar_movimientos(request, clinica)
    totales = lista.aggregate(
        entraron=Coalesce(Sum('cantidad', filter=Q(cantidad__gt=0)), 0),
        salieron=Coalesce(Sum('cantidad', filter=Q(cantidad__lt=0)), 0))
    contexto = {
        'pagina': paginar(lista, request),
        'total': lista.count(),
        'entraron': totales['entraron'],
        'salieron': -totales['salieron'],
        'filtro': filtro,
        'errores': [e for lista_de_errores in filtro.errors.values() for e in lista_de_errores],
        've_paciente': request.user.has_perm('pacientes.view_persona'),
        'hay_filtros': any(request.GET.get(campo) for campo in ('q', 'tipo', 'desde', 'hasta')),
    }
    plantilla = 'inventario/resultados_movimientos.html' if es_ajax(request) else 'inventario/movimientos.html'
    return render(request, plantilla, contexto)


@never_cache
@login_required
@permission_required('inventario.view_producto', raise_exception=True)
def exportar_productos(request):
    """Excel de los productos, con los mismos filtros de la lista (INV-05)."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    productos, _ = filtrar_productos(request, clinica)
    return excel('Productos', [
        ('Producto', 34), ('Presentación', 24), ('Unidad', 12), ('Uso', 20), ('Existencia', 12),
        ('Existencia mínima', 18), ('Estado', 11), ('Descripción', 40),
    ], ([p.nombre, p.presentacion, p.get_unidad_display(), ', '.join(p.usos), p.existencia,
         p.stock_minimo, 'Activo' if p.activo else 'Inactivo', p.descripcion] for p in productos))


ESTADOS_DE_LOTE = {'vigente': 'Vigente', 'por_vencer': 'Por vencer', 'vencido': 'Vencido', 'agotado': 'Agotado'}


@never_cache
@login_required
@permission_required('inventario.view_lote', raise_exception=True)
def exportar_lotes(request):
    """Excel de los lotes de los productos filtrados en la lista (INV-05)."""
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    productos, _ = filtrar_productos(request, clinica)
    lotes = (Lote.objects.filter(activo=True, producto__in=[p.pk for p in productos])
             .select_related('producto')
             .order_by('producto__nombre', 'producto__presentacion',
                       F('fecha_vencimiento').asc(nulls_last=True), 'pk'))
    return excel('Lotes', [
        ('Producto', 34), ('Presentación', 24), ('Lote', 18), ('Vence', 13), ('Entró', 13),
        ('Cantidad inicial', 16), ('Quedan', 10), ('Estado', 13), ('Referencia', 28),
    ], ([lote.producto.nombre, lote.producto.presentacion, lote.numero_lote, lote.fecha_vencimiento,
         lote.fecha_entrada, lote.cantidad_inicial, lote.cantidad_actual, ESTADOS_DE_LOTE[lote.estado],
         lote.referencia] for lote in lotes))


@never_cache
@login_required
@permission_required('inventario.view_movimientoinventario', raise_exception=True)
def exportar_movimientos(request):
    """
    Excel del reporte de movimientos, con sus filtros (INV-05). No lleva el
    paciente: el archivo sale del sistema y ahi ya no lo protegen los permisos.
    """
    clinica = clinica_con_inventario(request)
    if clinica is None:
        messages.info(request, MENSAJE_OTRA_CLINICA)
        return redirect('core:home')
    lista, filtro = filtrar_movimientos(request, clinica)
    if filtro.errors:
        messages.error(request, ' '.join(e for errores in filtro.errors.values() for e in errores))
        return redirect('inventario:movimientos')
    return excel('Movimientos', [
        ('Fecha', 18), ('Producto', 34), ('Presentación', 24), ('Lote', 18), ('Tipo', 20),
        ('Cantidad', 11), ('Motivo', 34), ('Referencia', 26), ('Quién', 28),
    ], ([m.fecha, m.lote.producto.nombre, m.lote.producto.presentacion, m.lote.numero_lote,
         m.get_tipo_display(), m.cantidad, m.motivo, m.referencia,
         (m.creado_por.get_full_name() or m.creado_por.username) if m.creado_por else ''] for m in lista))
