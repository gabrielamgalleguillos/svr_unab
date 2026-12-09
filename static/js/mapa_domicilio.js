// Mapa del formulario de personas: sugiere direcciones mientras se escribe (Photon) y al
// elegir una completa comuna, región y ubicación; también puede ubicar la dirección con
// Nominatim, permite corregir el punto arrastrando el marcador y dibuja la geocerca.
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
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    // OSM exige identificar el sitio de origen; solo se envía el dominio, nunca la ruta (con el enlace)
    referrerPolicy: 'strict-origin-when-cross-origin',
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
    // Si se escribió «calle número, comuna» en un solo campo, se separa la comuna
    const partes = campo('id_direccion_texto').value.split(',').map((x) => x.trim()).filter(Boolean);
    if (partes.length > 1 && !campo('id_comuna').value.trim()) {
      campo('id_direccion_texto').value = partes[0].toUpperCase();
      campo('id_comuna').value = partes[1].toUpperCase();
    }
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

  // ---------- sugerencias de dirección ----------
  const entrada = campo('id_direccion_texto');
  const lista = campo('sugerencias');
  let espera = null;
  let ultimaConsulta = '';
  let opciones = [];
  let marcada = -1;

  function cerrarLista() {
    lista.classList.add('hidden');
    lista.innerHTML = '';
    opciones = [];
    marcada = -1;
  }

  // Número de casa escrito por la persona (p. ej. «copao 304, puente alto» → «304»)
  function numeroEscrito() {
    const m = entrada.value.split(',')[0].match(/\s(\d+[a-zA-Z]?)\s*$/);
    return m ? m[1].toUpperCase() : '';
  }

  function elegir(s) {
    // Si el mapa solo conoce la calle, se conserva el número que se escribió
    const numero = numeroEscrito();
    entrada.value = s.precision !== 'ALTA' && numero ? s.direccion + ' ' + numero : s.direccion;
    campo('id_comuna').value = s.comuna;
    campo('id_region').value = s.region;
    fijar(s.lat, s.lon, 'PHOTON', s.precision);
    mensaje(DESCRIPCION[s.precision], s.precision === 'ALTA' ? 'text-green-700' : 'text-amber-700');
    cerrarLista();
  }

  function avisoLista(texto) {
    lista.innerHTML = '';
    const item = document.createElement('li');
    item.className = 'px-4 py-3 text-gray-500';
    item.textContent = texto;
    lista.appendChild(item);
    lista.classList.remove('hidden');
  }

  function pintarLista() {
    lista.innerHTML = '';
    const numero = numeroEscrito();
    opciones.forEach((s, i) => {
      const item = document.createElement('li');
      item.className = 'px-4 py-2 cursor-pointer hover:bg-primario-50' + (i === marcada ? ' bg-primario-50' : '');
      item.setAttribute('role', 'option');
      item.textContent = s.etiqueta;
      if (s.precision !== 'ALTA' && numero) {
        // El número no está en el mapa: se muestra la calle con el número escrito
        item.textContent = s.direccion + ' ' + numero + ', ' + [s.comuna, s.region].filter(Boolean).join(', ');
        const nota = document.createElement('span');
        nota.className = 'block text-xs text-amber-700';
        nota.textContent = 'El mapa tiene la calle, pero no el número: revise el punto.';
        item.appendChild(nota);
      }
      // mousedown (y no click) para elegir antes de que el campo pierda el foco
      item.addEventListener('mousedown', (e) => { e.preventDefault(); elegir(s); });
      lista.appendChild(item);
    });
    lista.classList.toggle('hidden', opciones.length === 0);
  }

  async function buscar(texto) {
    ultimaConsulta = texto;
    try {
      const resp = await fetch(lista.dataset.url + '?' + new URLSearchParams({ q: texto }));
      const datos = await resp.json();
      if (texto !== ultimaConsulta) return; // llegó tarde: ya se escribió otra cosa
      opciones = datos.sugerencias || [];
      marcada = -1;
      if (datos.disponible === false) {
        avisoLista('Las sugerencias no están disponibles en este momento. Escriba la dirección y la comuna, y toque «Ubicar dirección en el mapa».');
      } else if (!opciones.length) {
        avisoLista('Sin sugerencias. Complete la comuna y toque «Ubicar dirección en el mapa».');
      } else {
        pintarLista();
      }
    } catch (e) {
      cerrarLista();
    }
  }

  entrada.addEventListener('input', () => {
    clearTimeout(espera);
    const texto = entrada.value.trim();
    if (texto.length < 4) { cerrarLista(); return; }
    espera = setTimeout(() => buscar(texto), 450); // espera a que se deje de escribir
  });

  entrada.addEventListener('keydown', (e) => {
    if (!opciones.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      marcada = (marcada + (e.key === 'ArrowDown' ? 1 : -1) + opciones.length) % opciones.length;
      pintarLista();
    } else if (e.key === 'Enter' && marcada >= 0) {
      e.preventDefault();
      elegir(opciones[marcada]);
    } else if (e.key === 'Escape') {
      cerrarLista();
    }
  });

  entrada.addEventListener('blur', () => setTimeout(cerrarLista, 150));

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
