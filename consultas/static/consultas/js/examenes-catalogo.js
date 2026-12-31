document.querySelectorAll('[data-catalogo-examenes]').forEach(catalogo => {
    const opciones = Array.from(catalogo.querySelectorAll('[data-opcion-examen]'));
    if (!opciones.length) return;

    const buscador = catalogo.querySelector('[data-buscador-catalogo]');
    const busqueda = buscador.querySelector('input');
    const resumen = catalogo.querySelector('[data-resumen-catalogo]');
    const sinCoincidencias = catalogo.querySelector('[data-sin-examenes]');
    const normalizar = texto => texto.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

    function mostrarSeleccion() {
        const elegidos = opciones.filter(opcion => opcion.querySelector('input').checked)
            .map(opcion => opcion.querySelector('label').textContent.trim());
        resumen.textContent = elegidos.length ? elegidos.join(', ') : 'Seleccionar exámenes';
    }

    buscador.hidden = false;
    busqueda.addEventListener('input', () => {
        const termino = normalizar(busqueda.value.trim());
        opciones.forEach(opcion => {
            opcion.hidden = !normalizar(opcion.textContent).includes(termino);
        });
        sinCoincidencias.hidden = opciones.some(opcion => !opcion.hidden);
    });
    busqueda.addEventListener('keydown', evento => {
        if (evento.key === 'Enter') evento.preventDefault();
    });
    catalogo.addEventListener('change', mostrarSeleccion);
    mostrarSeleccion();
});
