"""Lo que mueve existencias. Vive aparte de las vistas porque tambien lo usa `consultas`."""
from django.db import transaction

from .models import InsumoAplicado, Lote, MovimientoInventario, Producto, lotes_que_cuentan

# Tope por insumo en una aplicacion: evita un error de dedo, no es regla clinica.
CANTIDAD_MAXIMA = 9999


class ExistenciaInsuficiente(Exception):
    def __init__(self, producto, pedido, disponible):
        self.producto, self.pedido, self.disponible = producto, pedido, disponible
        super().__init__(f'{producto}: se pidieron {pedido} y quedan {disponible}.')


def leer_insumos(datos, clinica):
    """
    Lee los insumos del formulario (listas paralelas `insumo` y `cantidad`).
    Devuelve (lineas, errores): lineas es [(producto, cantidad)], con el
    mismo producto sumado en una sola. Todo se valida aqui: lo que llega del
    navegador no es de fiar.
    """
    ids, cantidades = datos.getlist('insumo'), datos.getlist('cantidad')
    if len(ids) != len(cantidades):
        return [], ['Los insumos llegaron incompletos: vuelve a agregarlos.']

    def entero(texto):
        texto = texto.strip()
        return int(texto) if texto.isascii() and texto.isdecimal() and len(texto) <= 9 else None

    numeros = [entero(valor) for valor in ids]
    permitidos = {p.pk: p for p in Producto.objects.filter(
        pk__in=[n for n in numeros if n is not None], clinica=clinica, activo=True, se_usa_en_clinica=True)}
    lineas, errores = {}, []
    for numero, texto in zip(numeros, cantidades):
        producto, cantidad = permitidos.get(numero), entero(texto)
        if producto is None:
            errores.append('Uno de los insumos no está disponible en esta clínica.')
        elif cantidad is None or not 1 <= cantidad <= CANTIDAD_MAXIMA:
            errores.append(f'{producto}: la cantidad debe ser un número entero de 1 a {CANTIDAD_MAXIMA}.')
            lineas.setdefault(producto, 1)
        else:
            lineas[producto] = lineas.get(producto, 0) + cantidad
    return list(lineas.items()), errores


def descontar(producto, cantidad, usuario, tipo, **datos):
    """
    Saca `cantidad` del producto, empezando por el lote que vence primero,
    con un movimiento por cada lote. Se llama DENTRO de una transaccion.
    """
    # Candado sobre el producto: dos descuentos a la vez se esperan.
    Producto.objects.select_for_update().get(pk=producto.pk)
    lotes = list(producto.lotes.select_for_update().filter(lotes_que_cuentan()))
    disponible = sum(lote.cantidad_actual for lote in lotes)
    if disponible < cantidad:
        raise ExistenciaInsuficiente(producto, cantidad, disponible)

    falta = cantidad
    for lote in lotes:
        toma = min(falta, lote.cantidad_actual)
        lote.cantidad_actual -= toma
        lote.modificado_por = usuario
        lote.save(update_fields=['cantidad_actual', 'modificado_por', 'fecha_modificacion'])
        MovimientoInventario.objects.create(
            lote=lote, tipo=tipo, cantidad=-toma, creado_por=usuario, modificado_por=usuario, **datos)
        falta -= toma
        if not falta:
            break


def usar_insumos(aplicacion, lineas, usuario):
    """
    Descuenta lo usado en una aplicacion. Se llama DENTRO de una transaccion:
    si un insumo no alcanza se lanza ExistenciaInsuficiente y no se
    descuenta ninguno.
    """
    # Siempre en el mismo orden: asi dos usos a la vez se esperan y no se traban.
    for producto, cantidad in sorted(lineas, key=lambda linea: linea[0].pk):
        insumo = InsumoAplicado.objects.create(
            aplicacion=aplicacion, producto=producto, cantidad=cantidad,
            creado_por=usuario, modificado_por=usuario)
        descontar(producto, cantidad, usuario, MovimientoInventario.Tipo.USO_EN_CLINICA, insumo=insumo)


@transaction.atomic
def registrar_salida(producto, cantidad, motivo, referencia, usuario):
    """Salida que no es de una aplicacion (INV-04). La venta completa ira en otro modulo."""
    descontar(producto, cantidad, usuario, MovimientoInventario.Tipo.SALIDA,
              motivo=motivo, referencia=referencia)


class LoteCambio(Exception):
    """El lote se movio mientras se contaba."""


@transaction.atomic
def ajustar_lote(lote, contado, visto, motivo, usuario):
    """
    Deja el lote en lo que se conto y guarda la diferencia (INV-04). `visto`
    es la cantidad que mostraba la pantalla: si alguien saco o ajusto
    mientras tanto, ajustar borraria ese movimiento, asi que no se hace.
    Devuelve la diferencia.
    """
    # Mismo orden de candados que descontar: producto y despues lote.
    Producto.objects.select_for_update().get(pk=lote.producto_id)
    lote = Lote.objects.select_for_update().get(pk=lote.pk)
    if lote.cantidad_actual != visto:
        raise LoteCambio
    diferencia = contado - lote.cantidad_actual
    if diferencia:
        lote.cantidad_actual = contado
        lote.modificado_por = usuario
        lote.save(update_fields=['cantidad_actual', 'modificado_por', 'fecha_modificacion'])
        MovimientoInventario.objects.create(
            lote=lote, tipo=MovimientoInventario.Tipo.AJUSTE, cantidad=diferencia, motivo=motivo,
            creado_por=usuario, modificado_por=usuario)
    return diferencia
