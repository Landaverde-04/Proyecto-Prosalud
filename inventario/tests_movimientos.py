"""INV-04: salidas, ajustes, vencimientos y reporte de movimientos."""
from datetime import timedelta

from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone

from .models import MovimientoInventario, Producto
from .servicios import ExistenciaInsuficiente, registrar_salida
from .tests import PruebaDeLotes


class PruebaDeMovimientos(PruebaDeLotes):
    def setUp(self):
        super().setUp()
        self.hoy = timezone.localdate()
        self.admin.user_permissions.add(Permission.objects.get(codename='change_lote'))
        self.suero = self.producto('Suero fisiológico')

    def dia(self, dias):
        return self.hoy + timedelta(days=dias)


class SalidaTests(PruebaDeMovimientos):
    def setUp(self):
        super().setUp()
        self.url = reverse('inventario:registrar_salida', args=[self.suero.pk])

    def test_sale_del_que_vence_primero_y_deja_motivo(self):
        despues, antes = self.lote(self.suero, 10, vence=self.dia(90)), self.lote(self.suero, 2, vence=self.dia(3))
        respuesta = self.client.post(self.url, {'cantidad': 5, 'motivo': ' Se  vendió ', 'referencia': 'R-1'})
        self.assertRedirects(respuesta, reverse('inventario:detalle_producto', args=[self.suero.pk]))
        antes.refresh_from_db(), despues.refresh_from_db()
        self.assertEqual((antes.cantidad_actual, despues.cantidad_actual), (0, 7))
        self.assertEqual(sorted(MovimientoInventario.objects.values_list('cantidad', 'tipo', 'motivo', 'referencia')),
                         [(-3, 'salida', 'Se vendió', 'R-1'), (-2, 'salida', 'Se vendió', 'R-1')])
        self.assertEqual(MovimientoInventario.objects.first().creado_por, self.admin)

    def test_no_saca_mas_de_lo_que_hay_ni_lo_vencido(self):
        lote, _ = self.lote(self.suero, 2), self.lote(self.suero, 50, vence=self.dia(-1))
        self.assertContains(self.client.post(self.url, {'cantidad': 3, 'motivo': 'x'}), 'No alcanza: quedan 2')
        lote.refresh_from_db()
        self.assertEqual(lote.cantidad_actual, 2)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_valida_los_datos(self):
        self.lote(self.suero, 10)
        for datos in ({'cantidad': 0, 'motivo': 'x'}, {'cantidad': -1, 'motivo': 'x'}, {'cantidad': '1.5', 'motivo': 'x'},
                      {'cantidad': 'a', 'motivo': 'x'}, {'cantidad': 1, 'motivo': '   '}, {'cantidad': 10**7, 'motivo': 'x'},
                      {'cantidad': 1, 'motivo': 'x' * 256}, {}):
            with self.subTest(datos=datos):
                self.assertEqual(self.client.post(self.url, datos).status_code, 200)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_permiso_y_clinica(self):
        self.lote(self.suero, 10)
        ajeno = self.producto('Crema', clinica=self.estetica)
        datos = {'cantidad': 1, 'motivo': 'x'}
        self.assertEqual(self.client.post(reverse('inventario:registrar_salida', args=[ajeno.pk]), datos).status_code, 404)
        self.client.post(self.url, {**datos, 'clinica_formulario': self.estetica.pk})
        self.client.force_login(self.usuario('enfermera', 'view_producto'))
        self.trabajar_en(self.prosalud)
        self.assertEqual(self.client.post(self.url, datos).status_code, 403)
        self.assertNotContains(self.client.get(reverse('inventario:detalle_producto', args=[self.suero.pk])), self.url)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_el_servicio_no_deja_nada_a_medias(self):
        self.lote(self.suero, 2)
        with self.assertRaises(ExistenciaInsuficiente):
            registrar_salida(self.suero, 3, 'x', '', self.admin)
        self.assertEqual(self.suero.calcular_existencia(), 2)


class AjusteTests(PruebaDeMovimientos):
    def setUp(self):
        super().setUp()
        self.l = self.lote(self.suero, 10, vence=self.dia(-5))
        self.url = reverse('inventario:ajustar_lote', args=[self.l.pk])

    def ajustar(self, contado, visto=10, motivo='Conteo'):
        return self.client.post(self.url, {'contado': contado, 'visto': visto, 'motivo': motivo})

    def test_ajusta_hacia_abajo_y_hacia_arriba(self):
        self.ajustar(0, motivo='Vencido, se desechó')
        self.ajustar(12, visto=0)
        self.l.refresh_from_db()
        self.assertEqual(self.l.cantidad_actual, 12)
        self.assertEqual(sorted(MovimientoInventario.objects.values_list('cantidad', 'tipo')), [(-10, 'ajuste'), (12, 'ajuste')])

    def test_si_coincide_no_deja_movimiento(self):
        self.ajustar(10)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_no_pisa_un_movimiento_hecho_mientras_se_contaba(self):
        self.l.cantidad_actual = 7
        self.l.save()
        respuesta = self.ajustar(10)
        self.assertContains(respuesta, 'ahora tiene 7')
        self.assertEqual(respuesta.context['form'].initial['visto'], 7)
        self.l.refresh_from_db()
        self.assertEqual(self.l.cantidad_actual, 7)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_valida_los_datos(self):
        for contado, visto, motivo in ((-1, 10, 'x'), ('', 10, 'x'), ('a', 10, 'x'), (5, '', 'x'), (5, 10, ' '), (10**7, 10, 'x')):
            with self.subTest(contado=contado, visto=visto, motivo=motivo):
                self.assertEqual(self.ajustar(contado, visto, motivo).status_code, 200)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_permiso_y_clinica(self):
        ajeno = self.lote(self.producto('Crema', clinica=self.estetica), 5)
        self.assertEqual(self.client.get(reverse('inventario:ajustar_lote', args=[ajeno.pk])).status_code, 404)
        self.client.force_login(self.usuario('enfermera', 'view_producto'))
        self.trabajar_en(self.prosalud)
        self.assertEqual(self.ajustar(0).status_code, 403)


class VencimientosTests(PruebaDeMovimientos):
    url = reverse('inventario:lista_productos')

    def test_filtra_y_avisa_sin_alterar_la_existencia(self):
        self.lote(self.suero, 5, vence=self.dia(10))
        self.lote(self.suero, 4, vence=self.dia(20))
        gasa = self.producto('Gasa')
        self.lote(gasa, 3, vence=self.dia(-1))
        self.lote(self.producto('Venda'), 3, vence=self.dia(31))
        self.lote(self.producto('Agotado'), 3, vence=self.dia(-1), actual=0)
        por_vencer = self.client.get(self.url, {'vence': 'por_vencer'})
        self.assertEqual([(p.nombre, p.existencia) for p in por_vencer.context['pagina']], [('Suero fisiológico', 9)])
        vencidos = self.client.get(self.url, {'vence': 'vencido'})
        self.assertEqual([p.nombre for p in vencidos.context['pagina']], ['Gasa'])
        self.assertContains(vencidos, '1 producto con lotes vencidos')
        self.assertContains(vencidos, '1 producto con lotes por vencer')
        self.assertContains(self.client.get(reverse('core:home')), '1 con lotes vencidos')

    def test_vence_hoy_todavia_es_por_vencer(self):
        self.lote(self.suero, 1, vence=self.hoy)
        self.assertEqual(Producto.objects.con_lotes('por_vencer').count(), 1)
        self.assertEqual(Producto.objects.con_lotes('vencido').count(), 0)


class ReporteMovimientosTests(PruebaDeMovimientos):
    url = reverse('inventario:movimientos')

    def mover(self, producto, cantidad, tipo, dias=0, **datos):
        return MovimientoInventario.objects.create(
            lote=producto.lotes.first() or self.lote(producto, 50), cantidad=cantidad, tipo=tipo,
            fecha=timezone.now() - timedelta(days=dias), creado_por=self.admin, **datos)

    def test_totales_y_filtros(self):
        gasa = self.producto('Gasa')
        self.mover(self.suero, 20, 'entrada', 10)
        self.mover(self.suero, -3, 'salida', 2, motivo='Prestado')
        self.mover(gasa, -4, 'ajuste')
        todo = self.client.get(self.url)
        self.assertEqual((todo.context['total'], todo.context['entraron'], todo.context['salieron']), (3, 20, 7))
        self.assertContains(todo, 'Prestado')
        for filtros, total in (({'tipo': 'salida'}, 1), ({'q': 'fisiologico'}, 2), ({'desde': self.dia(-5)}, 2),
                               ({'hasta': self.dia(-5)}, 1), ({'desde': self.dia(-3), 'hasta': self.dia(-1)}, 1)):
            with self.subTest(filtros=filtros):
                self.assertEqual(self.client.get(self.url, filtros, **self.AJAX).context['total'], total)

    def test_un_filtro_invalido_avisa_y_no_muestra_todo(self):
        self.mover(self.suero, 20, 'entrada')
        for filtros in ({'desde': 'ayer'}, {'hasta': '2026-13-40'}, {'tipo': 'x'}, {'desde': self.hoy, 'hasta': self.dia(-1)}):
            with self.subTest(filtros=filtros):
                respuesta = self.client.get(self.url, filtros)
                self.assertEqual(respuesta.context['total'], 0)
                self.assertTrue(respuesta.context['errores'])

    def test_solo_la_clinica_y_con_permiso(self):
        self.mover(self.producto('Crema', clinica=self.estetica), 5, 'entrada')
        self.assertEqual(self.client.get(self.url).context['total'], 0)
        self.client.force_login(self.usuario('enfermera', 'view_producto'))
        self.trabajar_en(self.prosalud)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('core:home')), self.url)
