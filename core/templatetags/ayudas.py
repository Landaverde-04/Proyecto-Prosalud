from django import template
from django.utils.html import format_html

from core.ayudas import AYUDAS

register = template.Library()


@register.simple_tag
def ayuda(clave):
    """
    Ícono "?" con un globo de ayuda. El texto está en core/ayudas.py. Si la
    clave no existe no se dibuja nada: una ayuda no debe tumbar la pantalla
    (la prueba de core revisa que todas existan).

    Fuera del orden de Tab a propósito: al escribir una consulta se pasa de
    un campo a otro sin detenerse en cada "?". El lector de pantalla sí lo lee.
    """
    texto = AYUDAS.get(clave)
    if not texto:
        return ''
    return format_html(
        '<button type="button" class="ayuda" tabindex="-1" data-ayuda title="{0}" aria-label="Ayuda: {0}">'
        '<i class="bi bi-question-circle" aria-hidden="true"></i></button>', texto)
