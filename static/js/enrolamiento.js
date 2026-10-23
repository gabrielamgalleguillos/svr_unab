// Enrolamiento desde el celular.
// face-api solo GUÍA la captura (rostro visible, parpadeo y giro). El resultado
// (comparación facial y anti-suplantación) lo calcula siempre el servidor.
(function () {
  const app = document.getElementById('app');
  const BASE = app.dataset.base;
  const MODELOS = app.dataset.modelos;
  const CSRF = app.querySelector('[name=csrfmiddlewaretoken]').value;
  const $ = (id) => document.getElementById(id);

  const fotos = { frente: null, reverso: null };  // Blobs JPEG
  let reversoEnviado = false;  // en un reintento no se vuelve a pedir el reverso
  let ladoActual = 'frente';
  let fotoPendiente = null;
  let captura = null;
  let flujoVideo = null;
  let modelosListos = null;

  // ---------- utilidades ----------
  function mostrar(paso) {
    document.querySelectorAll('.paso').forEach((s) => s.classList.toggle('activo', s.dataset.paso === paso));
    if (paso !== 'selfie') detenerCamara();
    if (paso !== 'cedula' && captura) { captura.detener(); captura = null; }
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

  // Reduce la imagen a 1280 px como máximo antes de subirla (menos datos móviles)
  function aJpeg(fuente, ancho, alto, max = 1280) {
    const escala = Math.min(1, max / Math.max(ancho, alto));
    const lienzo = document.createElement('canvas');
    lienzo.width = Math.round(ancho * escala);
    lienzo.height = Math.round(alto * escala);
    lienzo.getContext('2d').drawImage(fuente, 0, 0, lienzo.width, lienzo.height);
    return new Promise((ok) => lienzo.toBlob(ok, 'image/jpeg', 0.9));
  }

  // ---------- 1. consentimiento ----------
  $('acepto').addEventListener('change', (e) => { $('btn-consentimiento').disabled = !e.target.checked; });
  $('btn-consentimiento').addEventListener('click', async () => {
    error();
    try {
      await enviar('consentimiento/', { acepto: '1' });
      mostrar('rut');
      cargarModelos(); // se descargan mientras la persona escribe su RUT
    } catch (e) { error(e.message); }
  });

  // ---------- 2. RUT ----------
  $('btn-rut').addEventListener('click', async () => {
    error();
    try {
      await enviar('rut/', { rut: $('rut').value });
      abrirCedula('frente');
    } catch (e) { error(e.message); }
  });

  // ---------- 3. cédula (frente y reverso) ----------
  function abrirCedula(lado) {
    ladoActual = lado;
    fotoPendiente = null;
    $('titulo-cedula').textContent = lado === 'frente' ? 'Frente de su cédula (lado de la foto)' : 'Reverso de su cédula';
    $('contador-cedula').textContent = lado === 'frente' ? 'Paso 1 de 2' : 'Paso 2 de 2';
    $('contador-cedula').classList.toggle('hidden', reversoEnviado);
    $('revision-cedula').classList.add('hidden');
    $('respaldo-cedula').classList.add('hidden');
    $('camara-cedula').classList.remove('hidden');
    $('btn-manual-cedula').classList.add('hidden');
    mostrar('cedula');
    iniciarCapturaCedula();
  }

  async function iniciarCapturaCedula() {
    if (captura) captura.detener();
    captura = new CapturaCedula({
      video: $('video-cedula'), marco: $('marco-cedula'), mensaje: $('mensaje-cedula'),
      botonManual: $('btn-manual-cedula'), conRostro: ladoActual === 'frente',
      alCapturar: (blob, vista) => revisarCedula(blob, vista),
    });
    try {
      if (ladoActual === 'frente') await cargarModelos().catch(() => {});
      await captura.iniciar();
    } catch (e) {
      // Sin cámara en vivo (permiso denegado o navegador antiguo): cámara normal del teléfono
      captura = null;
      $('camara-cedula').classList.add('hidden');
      $('respaldo-cedula').classList.remove('hidden');
    }
  }

  function revisarCedula(blob, vista) {
    fotoPendiente = blob;
    $('vista-cedula').src = vista;
    $('camara-cedula').classList.add('hidden');
    $('respaldo-cedula').classList.add('hidden');
    $('revision-cedula').classList.remove('hidden');
  }

  $('archivo-cedula').addEventListener('change', async (e) => {
    const archivo = e.target.files[0];
    if (!archivo) return;
    const img = new Image();
    img.src = URL.createObjectURL(archivo);
    await img.decode();
    revisarCedula(await aJpeg(img, img.naturalWidth, img.naturalHeight, 1600), img.src);
  });

  $('btn-repetir-cedula').addEventListener('click', () => abrirCedula(ladoActual));
  $('btn-usar-cedula').addEventListener('click', () => {
    fotos[ladoActual] = fotoPendiente;
    if (ladoActual === 'frente' && !reversoEnviado && !fotos.reverso) {
      abrirCedula('reverso');
    } else {
      mostrar('selfie');
      iniciarSelfie();
    }
  });

  // ---------- 4. selfie con prueba de vida ----------
  const RETOS = ['centrar', 'parpadeo', 'giro'];

  function marcarReto(nombre) {
    const chip = document.querySelector(`[data-reto="${nombre}"]`);
    chip.className = 'insignia bg-green-100 text-green-700';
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
    let reto = 0;
    let aperturaMax = 0;
    let ojosCerrados = false;

    const instrucciones = ['Ubique su rostro dentro del óvalo', 'Parpadee una vez', 'Gire lentamente la cabeza hacia un lado', 'Mire de frente a la cámara'];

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
    const selfie = await aJpeg(video, video.videoWidth, video.videoHeight);
    detenerCamara();
    mostrar('procesando');
    const datos = new FormData();
    datos.append('cedula', fotos.frente, 'cedula_frente.jpg');
    if (!reversoEnviado) datos.append('cedula_reverso', fotos.reverso, 'cedula_reverso.jpg');
    datos.append('selfie', selfie, 'selfie.jpg');
    try {
      await enviar('fotos/', datos);
      reversoEnviado = true;
      consultarEstado();
    } catch (e) {
      error(e.message);
      abrirCedula('frente');
    }
  }

  // ---------- 5. resultado ----------
  async function consultarEstado() {
    try {
      const resp = await fetch(BASE + 'estado/', { credentials: 'same-origin' });
      const datos = await resp.json();
      if (datos.estado === 'LISTO') { mostrar('final'); return; }
      if (datos.estado === 'REINTENTAR' || datos.estado === 'EN_CURSO') {
        error('No pudimos validar las fotos. Repita el frente de la cédula y la selfie, con buena luz.');
        fotos.frente = null;
        abrirCedula('frente');
        return;
      }
    } catch (e) { /* fallo de red puntual: se reintenta */ }
    setTimeout(consultarEstado, 2000);
  }

  // ---------- inicio ----------
  const pasoInicial = app.dataset.paso;
  if (pasoInicial === 'cedula') abrirCedula('frente');
  else mostrar(pasoInicial);
  if (pasoInicial === 'procesando') consultarEstado();
  if (pasoInicial !== 'consentimiento') cargarModelos();
})();
