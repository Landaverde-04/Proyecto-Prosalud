"""
Textos de las ayudas visuales (el ícono "?" junto a un campo).

Todos viven aquí: para cambiar lo que dice una ayuda se edita solo este
archivo. En la plantilla se pone junto a la etiqueta del campo:

    {% load ayudas %}
    <label ...>Nombre</label>{% ayuda 'producto.nombre' %}

Cómo escribirlas: una o dos frases que digan qué va en el campo o qué pasa
con él. Sin valores de ejemplo, que parecen datos ya escritos (CD-04,
pedido de la doctora). Solo donde de verdad hace falta, para no saturar.
"""

AYUDAS = {
    # --- Inventario ---
    'producto.nombre': 'Como lo conocen en la clínica. El tamaño o la cantidad va en Presentación.',
    'producto.presentacion': 'El tamaño o la cantidad del envase. Distingue dos productos con el mismo nombre.',
    'producto.unidad': 'Cómo se cuenta al entrar y al salir del inventario.',
    'producto.uso': 'Puede ser las dos cosas. Los insumos son los que enfermería puede registrar al aplicar.',
    'producto.minimo': 'Cuando quede esta cantidad o menos, se avisa como existencia baja.',
    'entrada.cantidad': 'Lo que entra hoy. Cada entrada se guarda como un lote.',
    'entrada.lote': 'El que trae la caja o el empaque. Puede quedar vacío.',
    'entrada.vence': 'Déjalo vacío si el producto no vence. Lo vencido deja de contar en la existencia.',
    'entrada.referencia': 'La factura, el proveedor o de dónde vino.',
    'salida.cantidad': 'Se toma primero del lote que vence primero.',
    'salida.motivo': 'Por qué salió. Queda en el historial.',
    'salida.referencia': 'El número de factura o recibo, si lo hay.',
    'ajuste.contado': 'Lo que hay de verdad en este lote. Pon 0 si ya no queda o se desechó.',
    'ajuste.motivo': 'Por qué no coincide. Queda en el historial.',
    'insumos.buscar': 'Elige lo que usaste y la cantidad. Se descuenta del inventario al marcar la aplicación.',
}
