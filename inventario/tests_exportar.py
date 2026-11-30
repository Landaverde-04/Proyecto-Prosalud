"""INV-05: los Excel salen con los mismos filtros de la pantalla."""
from io import BytesIO

from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import InsumoAplicado, MovimientoInventario
from .tests_insumos import PruebaDeInsumos


class ExportarTests(PruebaDeInsumos):
    def setUp(self):
        super().setUp()
        self.admin.user_permissions.add(*Permission.objects.filter(codename__in=['view_lote', 'change_lote']))
        self.client.force_login(self.admin)
        self.trabajar_en(self.prosalud)

    def enlace(self, cual):
        return reverse(f'inventario:exportar_{cual}')

    def hoja(self, cual, filtros=None):
        respuesta = self.client.get(self.enlace(cual), filtros or {})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(f'filename="{cual}_', respuesta['Content-Disposition'])
        self.assertIn('no-store', respuesta['Cache-Control'])
        return load_workbook(BytesIO(respuesta.content)).active

    def filas(self, cual, filtros=None):
        return list(self.hoja(cual, filtros).iter_rows(min_row=2, values_only=True))

    def test_productos_con_existencia_y_filtros(self):
        self.lote(self.suero, 7)
        self.lote(self.suero, 9, -1)
        self.producto('Crema', clinica=self.estetica)
        self.assertEqual([(f[0], f[4]) for f in self.filas('productos')], [('Gasa estéril', 0), ('Suero fisiológico', 7)])
        self.assertEqual([f[0] for f in self.filas('productos', {'q': 'fisiologico'})], ['Suero fisiológico'])
        self.assertEqual([f[0] for f in self.filas('productos', {'existencia': 'baja'})], ['Gasa estéril'])

    def test_lotes_de_lo_filtrado_con_su_estado(self):
        self.lote(self.suero, 7, 90), self.lote(self.suero, 9, -1), self.lote(self.gasa, 3)
        filas = self.filas('lotes', {'q': 'suero'})
        self.assertEqual([(f[6], f[7]) for f in filas], [(9, 'Vencido'), (7, 'Vigente')])
        self.assertEqual(filas[0][3].date(), self.lote(self.gasa, 1, -1).fecha_vencimiento)

    def test_movimientos_con_hora_local_y_sin_paciente(self):
        lote = self.lote(self.suero, 10)
        insumo = InsumoAplicado.objects.create(aplicacion=self.aplicacion, producto=self.suero, cantidad=2)
        m = MovimientoInventario.objects.create(lote=lote, insumo=insumo, tipo='uso', cantidad=-2, creado_por=self.admin)
        MovimientoInventario.objects.create(lote=lote, tipo='entrada', cantidad=10, creado_por=self.admin)
        fila, = self.filas('movimientos', {'tipo': 'uso'})
        self.assertEqual((fila[4], fila[5], fila[8]), ('Uso en la clínica', -2, 'admin'))
        self.assertEqual(fila[0].strftime('%d/%m/%Y %H:%M'), timezone.localtime(m.fecha).strftime('%d/%m/%Y %H:%M'))
        self.assertNotIn('Paciente', ' '.join(str(v) for v in fila))
        self.assertEqual(len(self.filas('movimientos')), 2)

    def test_un_texto_con_igual_no_es_formula(self):
        self.producto('=1+1', descripcion='=HYPERLINK("http://x")')
        self.producto('@Control\x0b')
        hoja = self.hoja('productos', {'q': '='})
        self.assertEqual((hoja['A2'].value, hoja['A2'].data_type), ('=1+1', 's'))
        self.assertEqual(hoja['H2'].data_type, 's')
        self.assertIn('@Control', [f[0] for f in self.filas('productos')])

    def test_filtro_invalido_no_exporta_todo(self):
        self.assertRedirects(self.client.get(self.enlace('movimientos'), {'desde': 'ayer'}), reverse('inventario:movimientos'))

    def test_vacio_sale_solo_con_encabezados(self):
        for cual in ('lotes', 'movimientos'):
            self.assertEqual(self.filas(cual), [])

    def test_permisos_y_clinica(self):
        self.client.force_login(self.enfermera)
        self.trabajar_en(self.prosalud)
        self.assertEqual(self.client.get(self.enlace('productos')).status_code, 200)
        for cual in ('lotes', 'movimientos'):
            self.assertEqual(self.client.get(self.enlace(cual)).status_code, 403)
        self.client.force_login(self.admin)
        self.trabajar_en(self.estetica)
        for cual in ('productos', 'lotes', 'movimientos'):
            self.assertRedirects(self.client.get(self.enlace(cual)), reverse('core:home'))

    def test_el_enlace_lleva_los_filtros_y_no_la_pagina(self):
        respuesta = self.client.get(reverse('inventario:lista_productos'), {'q': 'gasa', 'page': 1}, **self.AJAX)
        self.assertContains(respuesta, f'href="{self.enlace("productos")}?q=gasa"')
