"""INV-03: la enfermera registra lo que usó al aplicar y se descuenta del inventario."""
from datetime import timedelta
from importlib import import_module

from django.apps import apps
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from django.utils import timezone

from consultas.models import Aplicacion, Consulta
from pacientes.models import Expediente, Persona
from .models import InsumoAplicado, Lote, MovimientoInventario
from .tests import PruebaDeInventario


class PruebaDeInsumos(PruebaDeInventario):
    def setUp(self):
        super().setUp()
        self.hoy = timezone.localdate()
        self.enfermera = self.usuario('enfermera', 'view_producto')
        self.enfermera.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='consultas', codename__in=['view_aplicacion', 'change_aplicacion']))
        self.aplicacion = self.indicar(self.prosalud)
        self.suero = self.producto('Suero fisiológico', presentacion='Bolsa 500 ml')
        self.gasa = self.producto('Gasa estéril')
        self.client.force_login(self.enfermera)
        self.trabajar_en(self.prosalud)
        self.url = reverse('consultas:marcar_aplicacion', args=[self.aplicacion.pk])

    def indicar(self, clinica, texto='Suero IV'):
        persona = Persona.objects.create(nombres='Paciente', apellidos=clinica.nombre, telefono='7000-0000')
        expediente = Expediente.objects.create(persona=persona, clinica=clinica)
        consulta = Consulta.objects.create(expediente=expediente, doctor=self.admin)
        return Aplicacion.objects.create(consulta=consulta, indicaciones=texto)

    def lote(self, producto, cantidad, dias=None):
        return Lote.objects.create(
            producto=producto, cantidad_inicial=cantidad, cantidad_actual=cantidad,
            fecha_vencimiento=None if dias is None else self.hoy + timedelta(days=dias))

    def marcar(self, *lineas, **extra):
        return self.client.post(self.url, {
            'insumo': [str(getattr(p, 'pk', p)) for p, _ in lineas], 'cantidad': [str(c) for _, c in lineas], **extra})

    def nada_cambio(self):
        self.aplicacion.refresh_from_db()
        self.assertFalse(self.aplicacion.ejecutada)
        self.assertFalse(InsumoAplicado.objects.exists())
        self.assertFalse(MovimientoInventario.objects.exists())


class DescontarInsumosTests(PruebaDeInsumos):
    def test_descuenta_primero_el_lote_que_vence_primero(self):
        despues, antes, vencido = self.lote(self.suero, 10, 90), self.lote(self.suero, 2, 5), self.lote(self.suero, 9, -1)
        self.assertRedirects(self.marcar((self.suero, 5)), reverse('consultas:aplicaciones_pendientes'))
        for lote in (despues, antes, vencido):
            lote.refresh_from_db()
        self.assertEqual((antes.cantidad_actual, despues.cantidad_actual, vencido.cantidad_actual), (0, 7, 9))
        insumo = InsumoAplicado.objects.get()
        self.assertEqual((insumo.aplicacion, insumo.cantidad, insumo.creado_por), (self.aplicacion, 5, self.enfermera))
        self.assertEqual(sorted(insumo.movimientos.values_list('cantidad', 'tipo')), [(-3, 'uso'), (-2, 'uso')])
        self.aplicacion.refresh_from_db()
        self.assertEqual(self.aplicacion.ejecutada_por, self.enfermera)

    def test_los_insumos_son_opcionales(self):
        self.marcar()
        self.aplicacion.refresh_from_db()
        self.assertTrue(self.aplicacion.ejecutada)
        self.assertFalse(InsumoAplicado.objects.exists())

    def test_si_uno_no_alcanza_no_se_descuenta_ninguno(self):
        suero, gasa = self.lote(self.suero, 10), self.lote(self.gasa, 1)
        respuesta = self.marcar((self.suero, 2), (self.gasa, 3))
        self.assertContains(respuesta, 'No alcanza la existencia')
        self.assertContains(respuesta, 'se pidieron 3 y quedan 1')
        self.assertEqual([i['cantidad'] for i in respuesta.context['insumos_elegidos']], [2, 3])
        suero.refresh_from_db(), gasa.refresh_from_db()
        self.assertEqual((suero.cantidad_actual, gasa.cantidad_actual), (10, 1))
        self.nada_cambio()

    def test_marcarla_dos_veces_descuenta_una(self):
        lote = self.lote(self.suero, 10)
        self.marcar((self.suero, 2))
        self.marcar((self.suero, 2))
        lote.refresh_from_db()
        self.assertEqual(lote.cantidad_actual, 8)
        self.assertEqual(InsumoAplicado.objects.count(), 1)

    def test_el_mismo_insumo_repetido_se_suma(self):
        self.lote(self.suero, 10)
        self.marcar((self.suero, 2), (self.suero, 3))
        self.assertEqual(InsumoAplicado.objects.get().cantidad, 5)

    def test_lo_vencido_no_se_puede_usar(self):
        self.lote(self.suero, 10, -1)
        self.assertContains(self.marcar((self.suero, 1)), 'quedan 0')
        self.nada_cambio()

    def test_rechaza_cantidades_invalidas(self):
        self.lote(self.suero, 10)
        for cantidad in ('0', '-1', '1.5', '', 'abc', '²', '10000', '9' * 40):
            with self.subTest(cantidad=cantidad):
                self.assertContains(self.marcar((self.suero, cantidad)), 'número entero')
        self.nada_cambio()

    def test_rechaza_productos_que_no_corresponden(self):
        ajeno = self.producto('Crema', clinica=self.estetica)
        inactivo = self.producto('Algodón', activo=False)
        de_venta = self.producto('Protector', se_vende=True, se_usa_en_clinica=False)
        for producto in (ajeno, inactivo, de_venta, '999999', 'x', '9' * 40):
            with self.subTest(producto=producto):
                self.assertContains(self.marcar((producto, 1)), 'no está disponible')
        self.nada_cambio()

    def test_rechaza_listas_que_no_cuadran(self):
        self.assertContains(self.client.post(self.url, {'insumo': [self.suero.pk], 'cantidad': []}), 'incompletos')
        self.nada_cambio()

    def test_rechaza_si_cambio_de_clinica_en_otra_pestana(self):
        self.lote(self.suero, 10)
        self.assertContains(self.marcar((self.suero, 1), clinica_formulario=self.estetica.pk), 'Cambiaste de clínica')
        self.nada_cambio()

    def test_sin_permiso_de_inventario_no_descuenta(self):
        self.lote(self.suero, 10)
        self.enfermera.user_permissions.remove(Permission.objects.get(codename='view_producto'))
        self.assertContains(self.marcar((self.suero, 1)), 'No puedes registrar insumos')
        self.nada_cambio()
        self.assertNotContains(self.client.get(self.url), 'data-insumos')


class PantallasDeAplicacionTests(PruebaDeInsumos):
    pendientes = reverse('consultas:aplicaciones_pendientes')

    def test_la_enfermera_ve_pendientes_sin_permiso_de_expediente(self):
        ajena = self.indicar(self.estetica, 'De otra clínica')
        respuesta = self.client.get(self.pendientes)
        self.assertContains(respuesta, 'Suero IV')
        self.assertNotContains(respuesta, ajena.indicaciones)
        self.assertEqual(self.client.get(reverse(
            'consultas:lista_aplicaciones', args=[self.aplicacion.consulta.expediente_id])).status_code, 403)

    def test_lo_usado_se_ve_en_la_aplicada(self):
        self.lote(self.suero, 10)
        self.marcar((self.suero, 2))
        self.assertContains(self.client.get(self.pendientes), 'Suero fisiológico · Bolsa 500 ml × 2')
        self.enfermera.user_permissions.add(Permission.objects.get(codename='view_expediente'))
        self.assertContains(self.client.get(reverse(
            'consultas:lista_aplicaciones', args=[self.aplicacion.consulta.expediente_id])),
            'Suero fisiológico · Bolsa 500 ml × 2')

    def test_ver_la_pantalla_no_marca(self):
        self.assertContains(self.client.get(self.url), 'data-insumos')
        self.nada_cambio()

    def test_quien_no_marca_no_entra(self):
        self.client.force_login(self.usuario('otra', 'view_producto'))
        self.trabajar_en(self.prosalud)
        for url in (self.url, self.pendientes):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.nada_cambio()

    def test_no_marca_en_una_clinica_que_no_es_suya(self):
        self.enfermera.clinicas.set([self.estetica])
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.nada_cambio()

    def test_regresa_a_donde_venia(self):
        self.enfermera.user_permissions.add(Permission.objects.get(codename='view_expediente'))
        self.assertRedirects(self.client.post(self.url), reverse(
            'consultas:lista_aplicaciones', args=[self.aplicacion.consulta.expediente_id]))

    def test_menu_solo_en_la_clinica_medica(self):
        self.assertContains(self.client.get(reverse('core:home')), self.pendientes)
        self.trabajar_en(self.estetica)
        self.assertNotContains(self.client.get(reverse('core:home')), self.pendientes)
        self.assertRedirects(self.client.get(self.pendientes), reverse('core:home'))


class BuscarInsumosTests(PruebaDeInsumos):
    def buscar(self, q):
        return self.client.get(reverse('inventario:buscar_insumos'), {'q': q}).json()['resultados']

    def test_busca_sin_tildes_y_dice_lo_que_queda(self):
        self.lote(self.suero, 7)
        self.lote(self.suero, 3, -1)
        encontrado, = self.buscar('fisiologico 500')
        self.assertEqual((encontrado['id'], encontrado['existencia']), (self.suero.pk, 7))

    def test_solo_insumos_activos_de_la_clinica(self):
        self.producto('Gasa ajena', clinica=self.estetica)
        self.producto('Gasa inactiva', activo=False)
        self.producto('Gasa de venta', se_vende=True, se_usa_en_clinica=False)
        self.assertEqual([r['id'] for r in self.buscar('gasa')], [self.gasa.pk])

    def test_pide_dos_letras(self):
        self.assertEqual(self.buscar('g'), [])

    def test_exige_permiso(self):
        self.client.force_login(self.usuario('otra'))
        self.assertEqual(self.client.get(reverse('inventario:buscar_insumos'), {'q': 'gasa'}).status_code, 403)

    def test_la_lista_de_productos_sale_en_orden(self):
        for nombre in ('Venda', 'Alcohol', 'Jeringa'):
            self.producto(nombre)
        respuesta = self.client.get(reverse('inventario:lista_productos'))
        nombres = [p.nombre for p in respuesta.context['pagina']]
        self.assertEqual(nombres, sorted(nombres))
        self.assertTrue(respuesta.context['pagina'].paginator.object_list.ordered)

    def test_la_lista_de_productos_tambien_busca_sin_tildes(self):
        self.assertContains(self.client.get(reverse('inventario:lista_productos'), {'q': 'fisiologico'}), self.suero.nombre)


class PermisosDeEnfermeraTests(PruebaDeInsumos):
    def test_la_migracion_da_marcar_pero_no_abre_el_expediente(self):
        rol = Group.objects.create(name='Enfermera')
        import_module('inventario.migrations.0006_permisos_para_aplicar').dar_permisos(apps, None)
        self.assertEqual(set(rol.permissions.values_list('codename', flat=True)), {'view_aplicacion', 'change_aplicacion'})
