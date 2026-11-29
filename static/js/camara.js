// Cámara en vivo compartida por el enrolamiento y la verificación.
// Abre la cámara probando de la configuración más exigente a la más simple y espera a que el
// video tenga tamaño real; así la vista queda en vivo aunque el teléfono no acepte alta resolución.
window.abrirCamaraEnVivo = async function (video, configuraciones) {
  let ultimoError = null;
  for (const config of configuraciones) {
    try {
      const flujo = await navigator.mediaDevices.getUserMedia({ audio: false, video: config });
      video.setAttribute('playsinline', '');
      video.muted = true;
      video.srcObject = flujo;
      await new Promise((listo) => {
        if (video.videoWidth) return listo();
        video.addEventListener('loadedmetadata', listo, { once: true });
        setTimeout(listo, 4000);
      });
      try { await video.play(); } catch (e) { /* autoplay silenciado: el video igual se muestra */ }
      if (video.videoWidth) {
        // Enfoque continuo donde el teléfono lo permite (ayuda con la cédula de cerca)
        const pista = flujo.getVideoTracks()[0];
        try { await pista.applyConstraints({ advanced: [{ focusMode: 'continuous' }] }); } catch (e) { /* no soportado */ }
        return flujo;
      }
      flujo.getTracks().forEach((t) => t.stop());
    } catch (e) {
      ultimoError = e;
      if (e && e.name === 'NotAllowedError') break; // permiso denegado: no tiene sentido reintentar
    }
  }
  throw ultimoError || new Error('Cámara sin imagen');
};

// Parte del video que realmente se ve en pantalla cuando el <video> usa object-fit: cover,
// en coordenadas del video. Sirve para que el marco dibujado y el análisis calcen exactamente.
window.zonaVisible = function (video) {
  const vw = video.videoWidth;
  const vh = video.videoHeight;
  const cw = video.clientWidth || vw;
  const ch = video.clientHeight || vh;
  const escala = Math.max(cw / vw, ch / vh);
  const w = cw / escala;
  const h = ch / escala;
  return { x: (vw - w) / 2, y: (vh - h) / 2, w, h };
};
