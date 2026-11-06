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

  let flujoVideo = null;
  let modelosListos = null;

  // ---------- utilidades ----------
  function mostrar(paso) {
    document.querySelectorAll('.paso').forEach((s) => s.classList.toggle('activo', s.dataset.paso === paso));
    if (paso !== 'selfie') detenerCamara();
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

  function aJpeg(fuente, ancho, alto, max = 1280) {
    const escala = Math.min(1, max / Math.max(ancho, alto));
    const lienzo = document.createElement('canvas');
    lienzo.width = Math.round(ancho * escala);
    lienzo.height = Math.round(alto * escala);
    lienzo.getContext('2d').drawImage(fuente, 0, 0, lienzo.width, lienzo.height);
    return new Promise((ok) => lienzo.toBlob(ok, 'image/jpeg', 0.9));
  }

  // ---------- 1. RUN ----------
  $('btn-run').addEventListener('click', async () => {
    error();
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

  // ---------- 3. selfie con prueba de vida ----------
  const RETOS = ['centrar', 'parpadeo', 'giro'];

  function marcarReto(nombre) {
    document.querySelector(`[data-reto="${nombre}"]`).className = 'insignia bg-green-100 text-green-700';
  }

  function distancia(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }

  // Relación de aspecto del ojo: baja bruscamente cuando el ojo se cierra
  function aperturaOjo(ojo) {
    return (distancia(ojo[1], ojo[5]) + distancia(ojo[2], ojo[4])) / (2 * distancia(ojo[0], ojo[3]));
  }

  function detenerCamara() {
    if (flujoVideo) flujoVideo.getTracks().forEach((t) => t.stop());
    flujoVideo = null;
  }

  async function iniciarSelfie() {
    RETOS.forEach((r) => { document.querySelector(`[data-reto="${r}"]`).className = 'insignia bg-gray-100 text-gray-500'; });
    $('btn-manual').classList.add('hidden');
    const video = $('video');
    try {
      flujoVideo = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 720 } }, audio: false });
      video.srcObject = flujoVideo;
      await video.play();
    } catch (e) {
      $('instruccion').textContent = 'No se pudo abrir la cámara. Revise que el navegador tenga permiso.';
      return;
    }
    // Si la guía no funciona en este teléfono, se permite sacar la foto a mano tras 30 s
    const respaldo = setTimeout(() => $('btn-manual').classList.remove('hidden'), 30000);
    $('btn-manual').onclick = () => { clearTimeout(respaldo); capturar(video); };

    try { await cargarModelos(); } catch (e) { $('btn-manual').classList.remove('hidden'); return; }

    const opciones = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.5 });
    const instrucciones = ['Ubique su rostro dentro del óvalo', 'Parpadee una vez', 'Gire lentamente la cabeza hacia un lado', 'Mire de frente a la cámara'];
    let reto = 0;
    let aperturaMax = 0;
    let ojosCerrados = false;

    async function ciclo() {
      if (!flujoVideo) return;
      const r = await faceapi.detectSingleFace(video, opciones).withFaceLandmarks(true);
      $('instruccion').textContent = instrucciones[reto];
      if (r) {
        const caja = r.detection.box;
        const lm = r.landmarks;
        const centrada = caja.width / video.videoWidth > 0.3
          && Math.abs(caja.x + caja.width / 2 - video.videoWidth / 2) < video.videoWidth * 0.15;
        const ojoIzq = lm.getLeftEye();
        const ojoDer = lm.getRightEye();
        const apertura = (aperturaOjo(ojoIzq) + aperturaOjo(ojoDer)) / 2;
        // Posición de la nariz entre los extremos de los ojos: ~0,5 de frente
        const nariz = lm.getNose()[3];
        const giro = (nariz.x - ojoIzq[0].x) / (ojoDer[3].x - ojoIzq[0].x);

        if (reto === 0 && centrada) { marcarReto('centrar'); reto = 1; }
        else if (reto === 1) {
          aperturaMax = Math.max(aperturaMax, apertura);
          if (apertura < aperturaMax * 0.7) ojosCerrados = true;
          else if (ojosCerrados && apertura > aperturaMax * 0.85) { marcarReto('parpadeo'); reto = 2; }
        } else if (reto === 2 && (giro < 0.3 || giro > 0.7)) { marcarReto('giro'); reto = 3; }
        else if (reto === 3 && centrada && giro > 0.4 && giro < 0.6 && apertura > aperturaMax * 0.8) {
          clearTimeout(respaldo);
          capturar(video);
          return;
        }
      }
      setTimeout(ciclo, 120);
    }
    ciclo();
  }

  async function capturar(video) {
    $('instruccion').textContent = 'Foto tomada';
    const foto = await aJpeg(video, video.videoWidth, video.videoHeight);
    detenerCamara();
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
