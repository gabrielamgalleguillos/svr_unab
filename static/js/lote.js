// Progreso de una importación CSV: consulta el estado cada 2 segundos hasta que termina
(function () {
  const contenedor = document.getElementById('lote');
  const NOMBRES = { EN_COLA: 'En cola', PROCESANDO: 'Procesando', TERMINADO: 'Terminado', ERROR: 'Error' };
  let consultasEnCola = 0;

  function terminado(estado) {
    return estado === 'TERMINADO' || estado === 'ERROR';
  }

  async function consultar() {
    try {
      const resp = await fetch(contenedor.dataset.urlEstado);
      const datos = await resp.json();
      document.getElementById('estado').textContent = NOMBRES[datos.estado];
      document.getElementById('aceptadas').textContent = datos.aceptadas;
      document.getElementById('rechazadas').textContent = datos.rechazadas;
      document.getElementById('barra').style.width = datos.porcentaje + '%';
      if (datos.estado === 'EN_COLA' && ++consultasEnCola > 5) {
        document.getElementById('aviso-cola').classList.remove('hidden');
      }
      if (terminado(datos.estado)) {
        location.reload(); // para mostrar la tabla de filas rechazadas
        return;
      }
    } catch (e) {
      // un fallo de red puntual no detiene el seguimiento
    }
    setTimeout(consultar, 2000);
  }

  if (!terminado(contenedor.dataset.estado)) setTimeout(consultar, 2000);
})();
