// Mapa del formulario de personas: ubica la dirección (Nominatim, vía el servidor),
// permite corregir el punto arrastrando el marcador y dibuja la geocerca.
(function () {
  const SANTIAGO = [-33.4489, -70.6693];
  const campo = (id) => document.getElementById(id);
  const lat = campo('id_latitud');
  const lon = campo('id_longitud');
  const fuente = campo('id_fuente_geocodificacion');
  const precision = campo('id_precision_geocodificacion');
  const radio = campo('id_radio_metros');
  const estado = campo('estado-ubicacion');

  const mapa = L.map('mapa').setView(SANTIAGO, 12);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; OpenStreetMap',
  }).addTo(mapa);

  let marcador = null;
  let circulo = null;

  function dibujar(latitud, longitud) {
    const punto = [latitud, longitud];
    if (!marcador) {
      marcador = L.marker(punto, { draggable: true }).addTo(mapa);
      circulo = L.circle(punto, { radius: +radio.value, color: '#4338ca', fillOpacity: 0.15 }).addTo(mapa);
      marcador.on('dragend', () => {
        const p = marcador.getLatLng();
        fijar(p.lat, p.lng, 'MANUAL', 'ALTA');
        mensaje('Ubicación ajustada manualmente.', 'text-green-700');
      });
    }
    marcador.setLatLng(punto);
    circulo.setLatLng(punto);
    mapa.setView(punto, 17);
  }

  function fijar(latitud, longitud, origen, prec) {
    lat.value = latitud.toFixed(6);
    lon.value = longitud.toFixed(6);
    fuente.value = origen;
    precision.value = prec;
    dibujar(latitud, longitud);
  }

  function mensaje(texto, clase) {
    estado.textContent = texto;
    estado.className = 'text-xs ' + (clase || 'text-gray-500');
  }

  const DESCRIPCION = {
    ALTA: 'Dirección encontrada con número de casa.',
    MEDIA: 'Solo se encontró la calle: revise el punto y arrástrelo al domicilio.',
    BAJA: 'Ubicación aproximada (barrio o comuna): marque el domicilio en el mapa.',
  };

  campo('btn-ubicar').addEventListener('click', async function () {
    const direccion = campo('id_direccion_texto').value.trim();
    const comuna = campo('id_comuna').value.trim();
    if (!direccion || !comuna) {
      mensaje('Ingrese la dirección y la comuna.', 'text-red-700');
      return;
    }
    mensaje('Buscando la dirección…');
    const params = new URLSearchParams({ direccion, comuna, region: campo('id_region').value });
    try {
      const resp = await fetch(this.dataset.url + '?' + params);
      const datos = await resp.json();
      if (!resp.ok) {
        mensaje(datos.error, 'text-red-700');
        return;
      }
      fijar(datos.lat, datos.lon, 'NOMINATIM', datos.precision);
      mensaje(DESCRIPCION[datos.precision], datos.precision === 'ALTA' ? 'text-green-700' : 'text-amber-700');
    } catch (e) {
      mensaje('No se pudo consultar el servicio de mapas. Marque el domicilio en el mapa.', 'text-red-700');
    }
  });

  mapa.on('click', (e) => {
    fijar(e.latlng.lat, e.latlng.lng, 'MANUAL', 'ALTA');
    mensaje('Ubicación marcada manualmente.', 'text-green-700');
  });

  radio.addEventListener('input', () => {
    campo('valor-radio').textContent = radio.value;
    if (circulo) circulo.setRadius(+radio.value);
  });

  // Al editar, o si el formulario volvió con errores, mostrar el punto guardado
  if (lat.value && lon.value) dibujar(parseFloat(lat.value), parseFloat(lon.value));
})();
