/*
 * Insumos usados en una aplicacion (INV-03): busca en el inventario mientras
 * se escribe y arma la lista que se envia como `insumo` y `cantidad`.
 * El servidor vuelve a validar todo; esto es solo comodidad.
 * Los textos se ponen con textContent, nunca con innerHTML.
 */
(function () {
    var DEMORA_MS = 300;
    var contenedor = document.querySelector('[data-insumos]');
    if (!contenedor) return;

    var buscar = contenedor.querySelector('[data-insumos-buscar]');
    var resultados = contenedor.querySelector('[data-insumos-resultados]');
    var aviso = contenedor.querySelector('[data-insumos-aviso]');
    var lista = contenedor.querySelector('[data-insumos-lista]');
    var temporizador = null;
    var peticion = null;

    function crear(etiqueta, clase, texto) {
        var el = document.createElement(etiqueta);
        el.className = clase || '';
        if (texto !== undefined) el.textContent = texto;
        return el;
    }

    function limpiar() {
        clearTimeout(temporizador);
        if (peticion) peticion.abort();
        peticion = null;
        resultados.textContent = '';
        aviso.textContent = '';
    }

    function agregar(insumo, cantidad) {
        var existente = lista.querySelector('[data-id="' + Number(insumo.id) + '"] input[name="cantidad"]');
        if (existente) {
            existente.focus();
            existente.select();
            return;
        }
        var fila = crear('div', 'd-flex align-items-center gap-2 border rounded p-2');
        fila.dataset.id = insumo.id;

        var texto = crear('div', 'flex-grow-1 overflow-hidden');
        texto.appendChild(crear('div', 'text-truncate', insumo.texto));
        texto.appendChild(crear('div', 'text-muted small', 'Quedan ' + insumo.existencia + ' (' + insumo.unidad + ')'));
        fila.appendChild(texto);

        var id = crear('input');
        id.type = 'hidden';
        id.name = 'insumo';
        id.value = insumo.id;
        fila.appendChild(id);

        var numero = crear('input', 'form-control form-control-sm');
        numero.type = 'number';
        numero.name = 'cantidad';
        numero.min = 1;
        numero.max = insumo.existencia;
        numero.step = 1;
        numero.required = true;
        numero.value = cantidad || 1;
        numero.style.width = '90px';
        numero.setAttribute('aria-label', 'Cantidad de ' + insumo.texto);
        fila.appendChild(numero);

        var quitar = crear('button', 'btn btn-sm btn-outline-danger');
        quitar.type = 'button';
        quitar.title = 'Quitar';
        quitar.setAttribute('aria-label', 'Quitar ' + insumo.texto);
        quitar.appendChild(crear('i', 'bi bi-x-lg'));
        quitar.addEventListener('click', function () { fila.remove(); buscar.focus(); });
        fila.appendChild(quitar);

        lista.appendChild(fila);
        return numero;
    }

    function mostrar(insumos) {
        resultados.textContent = '';
        aviso.textContent = insumos.length ? '' : 'No hay insumos con ese nombre.';
        insumos.forEach(function (insumo) {
            var boton = crear('button', 'list-group-item list-group-item-action d-flex justify-content-between gap-2');
            boton.type = 'button';
            boton.disabled = insumo.existencia === 0;
            boton.appendChild(crear('span', 'text-truncate', insumo.texto));
            boton.appendChild(crear('span', 'small flex-shrink-0 ' + (insumo.baja ? 'text-danger' : 'text-muted'),
                insumo.existencia ? 'Quedan ' + insumo.existencia : 'Sin existencia'));
            boton.addEventListener('click', function () {
                var numero = agregar(insumo);
                buscar.value = '';
                limpiar();
                if (numero) { numero.focus(); numero.select(); }
            });
            resultados.appendChild(boton);
        });
    }

    function consultar(texto) {
        peticion = new AbortController();
        fetch(contenedor.dataset.url + '?q=' + encodeURIComponent(texto), {
            headers: { 'X-Requested-With': 'XMLHttpRequest' }, signal: peticion.signal
        }).then(function (resp) {
            if (!resp.ok || resp.redirected) throw new Error('respuesta');
            return resp.json();
        }).then(function (datos) {
            mostrar(datos.resultados);
        }).catch(function (error) {
            if (error.name === 'AbortError') return;
            resultados.textContent = '';
            aviso.textContent = 'No se pudo buscar. Revisa la conexión e intenta de nuevo.';
        });
    }

    buscar.addEventListener('input', function () {
        limpiar();
        var texto = buscar.value.trim();
        if (texto.length < 2) return;
        temporizador = setTimeout(function () { consultar(texto); }, DEMORA_MS);
    });

    buscar.addEventListener('keydown', function (evento) {
        if (evento.key === 'Enter') {
            // Enter elige el primero; nunca envia el formulario a medias.
            evento.preventDefault();
            var primero = resultados.querySelector('button:not(:disabled)');
            if (primero) primero.click();
        } else if (evento.key === 'Escape') {
            buscar.value = '';
            limpiar();
        }
    });

    JSON.parse(document.getElementById('insumos-elegidos').textContent).forEach(function (insumo) {
        agregar(insumo, insumo.cantidad);
    });

    // Un doble clic no debe enviar dos veces (el servidor tambien lo impide).
    var formulario = contenedor.closest('form');
    formulario.addEventListener('submit', function () {
        formulario.querySelector('button[type="submit"]').disabled = true;
    });
    window.addEventListener('pageshow', function () {
        formulario.querySelector('button[type="submit"]').disabled = false;
    });
})();
