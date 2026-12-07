// Control de cumplimiento desde el celular.
// face-api solo GUÍA la captura; la distancia a la geocerca y la comparación facial las
// calcula siempre el servidor, y la página nunca muestra el resultado.
(function () {
  const app = document.getElementById('app');
  const BASE = app.dataset.base;
  const MODELOS = app.dataset.modelos;
  const CSRF = app.querySelector('[name=csrfmiddlewaretoken]').value;
  const $ = (id) => document.getElementById(id);

  const PRECISION_BUENA_M = 30;   // deja de esperar al GPS con esta precisión
  const ESPERA_GPS_MS = 15000;    // o después de este tiempo, con la mejor lectura

  let vida = null;
  let modelosListos = null;

  // ---------- utilidades ----------
  function mostrar(paso) {
    document.querySelectorAll('.paso').forEach((s) => s.classList.toggle('activo', s.dataset.paso === paso));
    if (paso !== 'selfie' && vida) { vida.detener(); vida = null; }
    if (paso === 'selfie') iniciarSelfie();
    if (paso === 'procesando') consultarEstado();
    window.scrollTo(0, 0);
  }

  function error(texto) {
    const caja = $('error');
    caja.textContent = texto || '';
    caja.classList.toggle('hidden', !texto);
  }

  async function enviar(ruta, datos) {
    const cuerpo = datos instanceof FormData ? datos : new URLSearchParams(datos);
    const resp = await fetch(BASE + ruta, {
      method: 'POST', body: cuerpo, headers: { 'X-CSRFToken': CSRF }, credentials: 'same-origin',
    });
    let json = {};
    try { json = await resp.json(); } catch (e) { /* respuesta sin JSON */ }
    if (!resp.ok) throw new Error(json.error || 'Ocurrió un problema. Intente nuevamente.');
    return json;
  }

  function cargarModelos() {
    if (!modelosListos) {
      modelosListos = Promise.all([
        faceapi.nets.tinyFaceDetector.loadFromUri(MODELOS),
        faceapi.nets.faceLandmark68TinyNet.loadFromUri(MODELOS),
      ]);
    }
    return modelosListos;
  }

  // ---------- 1. RUN ----------
  $('btn-run').addEventListener('click', async () => {
    error();
    // Un RUN mal escrito no se envía: no gasta ninguno de los 3 intentos
    if (!Run.esValido($('run').value)) {
      error('El RUN no es válido: revise los números y el dígito verificador.');
      return;
    }
    try {
      const datos = await enviar('run/', { run: $('run').value });
      cargarModelos().catch(() => {});
      mostrar(datos.paso);
    } catch (e) { error(e.message); }
  });

  // ---------- 2. ubicación ----------
  function obtenerUbicacion() {
    return new Promise((ok, falla) => {
      if (!navigator.geolocation) { falla(new Error('sin GPS')); return; }
      let mejor = null;
      let vigilancia = null;
      const terminar = () => {
        navigator.geolocation.clearWatch(vigilancia);
        clearTimeout(tiempo);
        if (mejor) ok(mejor); else falla(new Error('sin lectura'));
      };
      const tiempo = setTimeout(terminar, ESPERA_GPS_MS);
      vigilancia = navigator.geolocation.watchPosition((pos) => {
        if (!mejor || pos.coords.accuracy < mejor.coords.accuracy) mejor = pos;
        $('estado-gps').textContent = 'Buscando la mejor señal…';
        if (pos.coords.accuracy <= PRECISION_BUENA_M) terminar();
      }, (e) => {
        if (e.code === e.PERMISSION_DENIED) { mejor = null; terminar(); }
      }, { enableHighAccuracy: true, maximumAge: 0, timeout: ESPERA_GPS_MS });
    });
  }

  $('btn-gps').addEventListener('click', async () => {
    error();
    $('btn-gps').disabled = true;
    $('estado-gps').textContent = 'Obteniendo su ubicación…';
    try {
      const pos = await obtenerUbicacion();
      await enviar('ubicacion/', {
        latitud: pos.coords.latitude, longitud: pos.coords.longitude, precision: pos.coords.accuracy,
      });
      mostrar('selfie');
    } catch (e) {
      $('estado-gps').textContent = 'Esperando permiso…';
      error(e.message === 'sin GPS' || e.message === 'sin lectura'
        ? 'No pudimos obtener su ubicación. Active el GPS y permita el acceso a la ubicación.'
        : e.message);
    } finally {
      $('btn-gps').disabled = false;
    }
  });

  // ---------- 3. selfie con prueba de vida (prueba_vida.js) ----------
  function iniciarSelfie() {
    if (vida) vida.detener();
    vida = new PruebaDeVida({
      video: $('video'), marco: $('marco'), instruccion: $('instruccion'), botonManual: $('btn-manual'), botonReintentar: $('btn-reintentar-camara'),
      cargarModelos, alCapturar: enviarSelfie,
    });
    vida.iniciar();
  }

  async function enviarSelfie(foto) {
    vida = null;
    const datos = new FormData();
    datos.append('selfie', foto, 'selfie.jpg');
    try {
      await enviar('selfie/', datos);
      mostrar('procesando');
    } catch (e) {
      error(e.message);
      mostrar('selfie');
    }
  }

  // ---------- 4. espera: la respuesta nunca incluye el resultado ----------
  async function consultarEstado() {
    try {
      const resp = await fetch(BASE + 'estado/', { credentials: 'same-origin' });
      const datos = await resp.json();
      if (datos.estado === 'COMPLETADO') { mostrar('completado'); return; }
      if (datos.estado === 'REINTENTAR') {
        error('No pudimos leer bien la foto. Tome otra, con buena luz y mirando de frente.');
        mostrar('selfie');
        return;
      }
    } catch (e) { /* fallo de red puntual: se reintenta */ }
    setTimeout(consultarEstado, 2000);
  }

  // ---------- inicio ----------
  if (app.dataset.paso !== 'run') cargarModelos().catch(() => {});
  mostrar(app.dataset.paso);
})();
