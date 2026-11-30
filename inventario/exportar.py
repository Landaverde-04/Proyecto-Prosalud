"""Excel del inventario (INV-05, 29/11/2026)."""
from datetime import datetime
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

TIPO_EXCEL = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _celda(hoja, valor):
    if isinstance(valor, datetime):
        # Excel no maneja zonas: se guarda la hora de El Salvador.
        valor = timezone.localtime(valor).replace(tzinfo=None)
    if not isinstance(valor, str):
        celda = WriteOnlyCell(hoja, value=valor)
        if hasattr(valor, 'year'):
            celda.number_format = 'dd/mm/yyyy hh:mm' if isinstance(valor, datetime) else 'dd/mm/yyyy'
        return celda
    celda = WriteOnlyCell(hoja, value=ILLEGAL_CHARACTERS_RE.sub('', valor))
    # Siempre texto: un nombre que empieza con "=" no debe correr como formula.
    celda.data_type = 's'
    return celda


def excel(titulo, columnas, filas):
    """`columnas` es [(encabezado, ancho)]; `filas`, listas de valores en ese orden."""
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet(titulo)
    for numero, (_, ancho) in enumerate(columnas, start=1):
        hoja.column_dimensions[get_column_letter(numero)].width = ancho
    hoja.freeze_panes = 'A2'
    encabezado = []
    for nombre, _ in columnas:
        celda = _celda(hoja, nombre)
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='2F6B52')
        encabezado.append(celda)
    hoja.append(encabezado)
    total = 1
    for fila in filas:
        hoja.append([_celda(hoja, valor) for valor in fila])
        total += 1
    hoja.auto_filter.ref = f'A1:{get_column_letter(len(columnas))}{total}'

    memoria = BytesIO()
    libro.save(memoria)
    respuesta = HttpResponse(memoria.getvalue(), content_type=TIPO_EXCEL)
    respuesta['Content-Disposition'] = (
        f'attachment; filename="{titulo.lower()}_{timezone.localdate():%Y-%m-%d}.xlsx"')
    return respuesta
