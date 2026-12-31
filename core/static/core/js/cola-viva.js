(() => {
    const resultados = document.querySelector('[data-cola-resultados]');
    if (!resultados) return;

    const aviso = document.getElementById('cola-actualizada');
    const reloj = new Intl.DateTimeFormat('es-SV', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    let actualizando = false;

    function marcarHora() {
        if (aviso) aviso.textContent = reloj.format(new Date());
    }

    async function refrescar() {
        if (document.hidden || actualizando || resultados.contains(document.activeElement)) return;
        actualizando = true;
        try {
            const respuesta = await fetch(window.location.href, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
            if (respuesta.redirected) {
                window.location.assign(respuesta.url);
                return;
            }
            if (respuesta.status === 401 || respuesta.status === 403) {
                window.location.reload();
                return;
            }
            if (!respuesta.ok) return;
            const html = await respuesta.text();
            // No quitar el foco si la persona empezó a navegar mientras respondía el servidor.
            if (resultados.contains(document.activeElement)) return;
            resultados.innerHTML = html;
            marcarHora();
        } catch {
            // Conservar la lista visible si se interrumpe la conexión.
        } finally {
            actualizando = false;
        }
    }

    document.querySelector('[data-cola-en-vivo]')?.removeAttribute('hidden');
    marcarHora();
    setInterval(refrescar, 30000);
    document.addEventListener('visibilitychange', refrescar);
})();
