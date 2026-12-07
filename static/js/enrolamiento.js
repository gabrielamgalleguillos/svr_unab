// Enrolamiento desde el celular.
// face-api solo GUÍA la captura (rostro visible, parpadeo y giro). El resultado
// (comparación facial y anti-suplantación) lo calcula siempre el servidor.
(function () {
  const app = document.getElementById('app');
  const BASE = app.dataset.base;
  const MODELOS = app.dataset.modelos;
  const CSRF = app.querySelector('[name=csrfmiddlewaretoken]').value;
  const $ = (id) => document.getElementById(id);

  let fotoCedula = null;     // Blob JPEG
  let fotoPendiente = null;  // foto recién tomada, a la espera de «Usar esta foto»
  let captura = null;
  let vida = null;
  let modelosListos = null;

  // ---------- utilidades ----------
  function mostrar(paso) {
    document.querySelectorAll('.paso').forEach((s) => s.classList.toggle('activo', s.dataset.paso === paso));
    if (paso !== 'selfie' && vida) { vida.detener(); vida = null; }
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
      mostrar('run');
      cargarModelos(); // se descargan mientras la persona escribe su RUN
    } catch (e) { error(e.message); }
  });

  // ---------- 2. RUN ----------
  $('btn-run').addEventListener('click', async () => {
    error();
    // Un RUN mal escrito no se envía: no gasta ninguno de los 3 intentos
    if (!Run.esValido($('run').value)) {
      error('El RUN no es válido: revise los números y el dígito verificador.');
      return;
    }
    try {
      await enviar('run/', { run: $('run').value });
      abrirCedula();
    } catch (e) { error(e.message); }
  });

  // ---------- 3. cédula (frente, con captura en vivo) ----------
  function abrirCedula() {
    fotoPendiente = null;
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
      botonManual: $('btn-manual-cedula'), conRostro: true,
      alCapturar: (blob, vista) => revisarCedula(blob, vista),
    });
    try {
      await cargarModelos().catch(() => {});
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

  $('btn-repetir-cedula').addEventListener('click', abrirCedula);
  $('btn-usar-cedula').addEventListener('click', () => {
    fotoCedula = fotoPendiente;
    mostrar('selfie');
    iniciarSelfie();
  });

  // ---------- 4. selfie con prueba de vida (prueba_vida.js) ----------
  function iniciarSelfie() {
    if (vida) vida.detener();
    vida = new PruebaDeVida({
      video: $('video'), marco: $('marco'), instruccion: $('instruccion'), botonManual: $('btn-manual'), botonReintentar: $('btn-reintentar-camara'),
      cargarModelos, alCapturar: enviarFotos,
    });
    vida.iniciar();
  }

  async function enviarFotos(selfie) {
    vida = null;
    mostrar('procesando');
    const datos = new FormData();
    datos.append('cedula', fotoCedula, 'cedula.jpg');
    datos.append('selfie', selfie, 'selfie.jpg');
    try {
      await enviar('fotos/', datos);
      consultarEstado();
    } catch (e) {
      error(e.message);
      abrirCedula();
    }
  }

  // ---------- 5. resultado ----------
  async function consultarEstado() {
    try {
      const resp = await fetch(BASE + 'estado/', { credentials: 'same-origin' });
      const datos = await resp.json();
      if (datos.estado === 'LISTO') { mostrar('final'); return; }
      if (datos.estado === 'REINTENTAR' || datos.estado === 'EN_CURSO') {
        error('No pudimos validar las fotos. Repita la foto de la cédula y la selfie, con buena luz.');
        fotoCedula = null;
        abrirCedula();
        return;
      }
    } catch (e) { /* fallo de red puntual: se reintenta */ }
    setTimeout(consultarEstado, 2000);
  }

  // ---------- inicio ----------
  const pasoInicial = app.dataset.paso;
  if (pasoInicial === 'cedula') abrirCedula();
  else mostrar(pasoInicial);
  if (pasoInicial === 'procesando') consultarEstado();
  if (pasoInicial !== 'consentimiento') cargarModelos();
})();
