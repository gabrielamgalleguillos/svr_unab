// Selfie con prueba de vida, compartida por el enrolamiento y la verificación diaria.
// face-api solo GUÍA la captura (rostro en el óvalo, parpadeo y giro); la comparación facial y la
// anti-suplantación las calcula siempre el servidor.
//
// - La cámara frontal se pide de forma estricta: nunca cae a la trasera ni a otra cámara.
// - Todo se mide respecto del óvalo que se ve en pantalla (la parte visible del video), así lo que
//   la persona ve coincide con lo que el sistema evalúa.
// - El parpadeo se detecta contra la apertura habitual de los ojos de esa persona, analizando
//   cuadros seguidos sin pausa para no perder un parpadeo rápido.
(function () {
  const OVALO = { ancho: 0.62, alto: 0.66 };  // fracción del recuadro visible (igual que el CSS de #marco)
  const COLORES = { nada: 'rgba(255,255,255,0.7)', visto: 'rgba(250,204,21,0.95)', bien: 'rgba(34,197,94,0.95)' };
  const ESPERA_MANUAL_MS = 8000; // tras este tiempo se ofrece sacar la foto a mano
  const INSTRUCCIONES = ['Ubique su rostro dentro del óvalo', 'Parpadee una vez', 'Gire un poco la cabeza hacia un lado', 'Vuelva a mirar de frente'];

  function distancia(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }
  // Relación de aspecto del ojo: baja bruscamente cuando el ojo se cierra
  function aperturaOjo(ojo) {
    return (distancia(ojo[1], ojo[5]) + distancia(ojo[2], ojo[4])) / (2 * distancia(ojo[0], ojo[3]));
  }

  class PruebaDeVida {
    constructor({ video, marco, instruccion, botonManual, botonReintentar, cargarModelos, alCapturar }) {
      Object.assign(this, { video, marco, instruccion, botonManual, botonReintentar, cargarModelos, alCapturar });
      this.flujo = null;
    }

    chip(nombre, listo) {
      const el = document.querySelector(`[data-reto="${nombre}"]`);
      if (el) el.className = listo ? 'insignia bg-green-100 text-green-700' : 'insignia bg-gray-100 text-gray-500';
    }

    mostrarManual() {
      if (!this.botonManual.classList.contains('hidden')) return;
      this.botonManual.classList.remove('hidden');
      this.botonManual.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }

    detener() {
      clearTimeout(this.respaldo);
      if (this.flujo) this.flujo.getTracks().forEach((t) => t.stop());
      this.flujo = null;
    }

    async iniciar() {
      ['centrar', 'parpadeo', 'giro'].forEach((r) => this.chip(r, false));
      this.botonManual.classList.add('hidden');
      if (this.botonReintentar) this.botonReintentar.classList.add('hidden');
      this.marco.style.borderColor = COLORES.nada;
      this.instruccion.textContent = 'Preparando la cámara…';
      try {
        this.flujo = await window.abrirCamaraEnVivo(this.video, [
          { facingMode: { exact: 'user' }, width: { ideal: 720 }, height: { ideal: 960 } },
          { facingMode: 'user', width: { ideal: 720 }, height: { ideal: 960 } },
          { facingMode: 'user' },
        ]);
      } catch (e) {
        // Sin cámara no hay otra salida: se explica cómo dar el permiso y se ofrece reintentar (QA-04)
        this.instruccion.textContent = e && e.name === 'NotAllowedError'
          ? 'La cámara está bloqueada. Toque el candado o el ícono junto a la dirección de la página, permita la cámara y luego toque «Reintentar».'
          : 'No se pudo abrir la cámara. Cierre otras aplicaciones que la usen y toque «Reintentar».';
        if (this.botonReintentar) {
          this.botonReintentar.onclick = () => this.iniciar();
          this.botonReintentar.classList.remove('hidden');
          this.botonReintentar.scrollIntoView({ behavior: 'smooth', block: 'end' });
        }
        return;
      }
      // Si la guía no funciona en este teléfono, se permite sacar la foto a mano (QA-04: a los 8 s y bien visible)
      this.respaldo = setTimeout(() => this.mostrarManual(), ESPERA_MANUAL_MS);
      this.botonManual.onclick = () => this.capturar();
      try { await this.cargarModelos(); } catch (e) { this.mostrarManual(); return; }

      this.opciones = new faceapi.TinyFaceDetectorOptions({ inputSize: 256, scoreThreshold: 0.4 });
      this.reto = 0;
      this.base = null;       // apertura habitual de los ojos (ojos abiertos)
      this.cuadrosBase = 0;
      this.cerrados = false;
      this.ciclo();
    }

    // Posición del rostro respecto del óvalo visible: 0 = centro, 1 = borde del óvalo
    medir(caja) {
      const v = window.zonaVisible(this.video);
      const a = v.w * OVALO.ancho / 2;
      const b = v.h * OVALO.alto / 2;
      const dx = (caja.x + caja.width / 2 - (v.x + v.w / 2)) / a;
      const dy = (caja.y + caja.height / 2 - (v.y + v.h / 2)) / b;
      return { desvio: Math.hypot(dx, dy), tamano: caja.width / (2 * a) };
    }

    async ciclo() {
      if (!this.flujo) return;
      let r = null;
      try { r = await faceapi.detectSingleFace(this.video, this.opciones).withFaceLandmarks(true); } catch (e) { /* cuadro perdido */ }
      if (!this.flujo) return;

      if (!r) {
        this.instruccion.textContent = 'No vemos su rostro: mire a la cámara con buena luz';
        this.marco.style.borderColor = COLORES.nada;
        requestAnimationFrame(() => this.ciclo());
        return;
      }

      const { desvio, tamano } = this.medir(r.detection.box);
      const centrada = desvio < 0.45 && tamano > 0.45 && tamano < 1.25;
      this.marco.style.borderColor = centrada ? COLORES.bien : COLORES.visto;

      const lm = r.landmarks;
      const ojoIzq = lm.getLeftEye();
      const ojoDer = lm.getRightEye();
      const apertura = (aperturaOjo(ojoIzq) + aperturaOjo(ojoDer)) / 2;
      // Posición de la nariz entre los extremos de los ojos: ~0,5 de frente
      const giro = (lm.getNose()[3].x - ojoIzq[0].x) / (ojoDer[3].x - ojoIzq[0].x);

      let texto = INSTRUCCIONES[this.reto];
      if ((this.reto === 0 || this.reto === 3) && !centrada) {
        texto = tamano <= 0.45 ? 'Acérquese un poco a la cámara' : tamano >= 1.25 ? 'Aléjese un poco de la cámara' : 'Centre su rostro en el óvalo';
      }
      this.instruccion.textContent = texto;

      if (this.reto === 0 && centrada) {
        this.chip('centrar', true); this.reto = 1;
      } else if (this.reto === 1) {
        if (this.base === null) this.base = apertura;
        if (!this.cerrados && this.cuadrosBase >= 2 && apertura < this.base * 0.8) {
          this.cerrados = true;
        } else if (this.cerrados && apertura > this.base * 0.88) {
          this.chip('parpadeo', true); this.reto = 2;
        } else if (!this.cerrados) {
          this.base = this.base * 0.7 + apertura * 0.3; // se adapta a los ojos de cada persona
          this.cuadrosBase++;
        }
      } else if (this.reto === 2 && (giro < 0.38 || giro > 0.62)) {
        this.chip('giro', true); this.reto = 3;
      } else if (this.reto === 3 && centrada && giro > 0.4 && giro < 0.6 && apertura > this.base * 0.8) {
        this.capturar();
        return;
      }
      requestAnimationFrame(() => this.ciclo());
    }

    async capturar() {
      clearTimeout(this.respaldo);
      this.instruccion.textContent = 'Foto tomada';
      const v = this.video;
      const escala = Math.min(1, 1280 / Math.max(v.videoWidth, v.videoHeight));
      const lienzo = document.createElement('canvas');
      lienzo.width = Math.round(v.videoWidth * escala);
      lienzo.height = Math.round(v.videoHeight * escala);
      lienzo.getContext('2d').drawImage(v, 0, 0, lienzo.width, lienzo.height);
      this.detener();
      const foto = await new Promise((ok) => lienzo.toBlob(ok, 'image/jpeg', 0.9));
      this.alCapturar(foto);
    }
  }

  window.PruebaDeVida = PruebaDeVida;
})();
