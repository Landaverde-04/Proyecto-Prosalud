"""Ayudas visuales: los globos de ayuda junto a los campos."""
import re
from unittest.mock import patch

from django.conf import settings
from django.template import Context, Template
from django.test import SimpleTestCase

from inventario.forms import AjusteForm, SalidaForm
from .ayudas import AYUDAS

APPS = ('core', 'seguridad', 'pacientes', 'consultas', 'estetica', 'inventario')


class AyudasTests(SimpleTestCase):
    def dibujar(self, clave):
        return Template('{% load ayudas %}{% ayuda clave %}').render(Context({'clave': clave}))

    def claves_usadas(self):
        usadas = {campo.ayuda for form in (SalidaForm, AjusteForm) for campo in form().fields.values()
                  if hasattr(campo, 'ayuda')}
        for app in APPS:
            for plantilla in (settings.BASE_DIR / app / 'templates').rglob('*.html'):
                usadas |= set(re.findall(r"{%\s*ayuda '([^']+)'", plantilla.read_text()))
        return usadas

    def test_toda_ayuda_usada_existe_y_toda_ayuda_escrita_se_usa(self):
        self.assertEqual(self.claves_usadas(), set(AYUDAS))

    def test_no_llevan_valores_de_ejemplo(self):
        """CD-04: la doctora creyó que un ejemplo era un dato ya escrito."""
        for clave, texto in AYUDAS.items():
            with self.subTest(clave=clave):
                self.assertNotRegex(texto.lower(), r'\b(ej\.?|ejemplo)\b')
                self.assertLessEqual(len(texto), 130)

    def test_dibuja_un_boton_que_no_envia_el_formulario(self):
        html = self.dibujar('salida.motivo')
        self.assertIn('type="button"', html)
        self.assertIn('tabindex="-1"', html)
        self.assertIn(AYUDAS['salida.motivo'], html)

    def test_una_clave_que_no_existe_no_dibuja_nada(self):
        self.assertEqual(self.dibujar('no.existe'), '')
        self.assertEqual(self.dibujar(''), '')

    def test_el_texto_va_escapado(self):
        with patch.dict(AYUDAS, {'x': '"><script>alert(1)</script>'}):
            self.assertNotIn('<script>', self.dibujar('x'))
