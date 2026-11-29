// Captura en vivo de la cédula con la cámara trasera.
//
// El teléfono se usa en vertical, como siempre: el marco es HORIZONTAL (proporción de la cédula,
// 85,6 × 54 mm) y la foto se recorta horizontal desde el video, así no hay que girar nada.
// La foto se toma sola en cuanto la imagen está nítida y quieta con la cédula dentro del marco
// (al menos dos bordes calzando) y, en el frente, face-api encuentra la foto de la persona.
// Todo se analiza en una copia reducida del video (360 px) para que funcione en teléfonos modestos;
// la foto final se recorta del video a resolución completa.
(function () {
  const PROPORCION = 85.6 / 54;
  const ANCHO_MARCO = 0.86;      // fracción del ancho visible que ocupa el marco
  const ANCHO_ANALISIS = 360;
  const UMBRAL_BORDE = 24;       // diferencia de gris que cuenta como borde
  const FRACCION_BORDE = 0.35;   // parte de cada lado que debe verse como borde
  const LADOS_MINIMOS = 2;       // reflejos o un fondo claro pueden ocultar los otros bordes
  const UMBRAL_NITIDEZ = 25;     // varianza del laplaciano dentro del marco
  const UMBRAL_QUIETO = 9;       // diferencia media entre cuadros consecutivos
  const CUADROS_ESTABLES = 2;
  const SEGUNDOS_RESPALDO = 5;

  class CapturaCedula {
    constructor({ video, marco, mensaje, botonManual, conRostro, alCapturar }) {
      Object.assign(this, { video, marco, mensaje, botonManual, conRostro, alCapturar });
      this.lienzo = document.createElement('canvas');
      this.ctx = this.lienzo.getContext('2d', { willReadFrequently: true });
      this.anterior = null;
      this.estables = 0;
      this.activa = false;
      this.clave = '';
    }

    async iniciar() {
      this.flujo = await window.abrirCamaraEnVivo(this.video, [
        { facingMode: { exact: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        { facingMode: { ideal: 'environment' } },
      ]);
      this.activa = true;
      this.respaldo = setTimeout(() => this.botonManual.classList.remove('hidden'), SEGUNDOS_RESPALDO * 1000);
      this.botonManual.onclick = () => this.capturar();
      this.ciclo();
    }

    detener() {
      this.activa = false;
      clearTimeout(this.respaldo);
      if (this.flujo) this.flujo.getTracks().forEach((t) => t.stop());
      this.flujo = null;
    }

    // Rectángulo horizontal del marco, centrado en la parte visible del video, y su dibujo en pantalla
    calcularMarco() {
      const v = window.zonaVisible(this.video);
      let mw = v.w * ANCHO_MARCO;
      let mh = mw / PROPORCION;
      if (mh > v.h * 0.85) { mh = v.h * 0.85; mw = mh * PROPORCION; }
      this.rect = { x: v.x + (v.w - mw) / 2, y: v.y + (v.h - mh) / 2, w: mw, h: mh };
      Object.assign(this.marco.style, {
        left: ((this.rect.x - v.x) / v.w * 100) + '%', top: ((this.rect.y - v.y) / v.h * 100) + '%',
        width: (mw / v.w * 100) + '%', height: (mh / v.h * 100) + '%',
      });
      this.escala = ANCHO_ANALISIS / this.video.videoWidth;
      this.lienzo.width = ANCHO_ANALISIS;
      this.lienzo.height = Math.round(this.video.videoHeight * this.escala);
      this.anterior = null;
    }

    gris() {
      this.ctx.drawImage(this.video, 0, 0, this.lienzo.width, this.lienzo.height);
      const { data } = this.ctx.getImageData(0, 0, this.lienzo.width, this.lienzo.height);
      const g = new Float32Array(this.lienzo.width * this.lienzo.height);
      for (let i = 0, j = 0; i < data.length; i += 4, j++) g[j] = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      return g;
    }

    // Fracción de un lado del marco donde hay un borde marcado (cambio fuerte de gris)
    ladoConBorde(g, lado) {
      const W = this.lienzo.width;
      const H = this.lienzo.height;
      const r = { x: this.rect.x * this.escala, y: this.rect.y * this.escala, w: this.rect.w * this.escala, h: this.rect.h * this.escala };
      const holgura = Math.max(3, Math.round(r.h * 0.09));
      const horizontal = lado === 'arriba' || lado === 'abajo';
      const linea = Math.round({ arriba: r.y, abajo: r.y + r.h, izquierda: r.x, derecha: r.x + r.w }[lado]);
      const desde = Math.round(horizontal ? r.x + r.w * 0.1 : r.y + r.h * 0.1);
      const hasta = Math.round(horizontal ? r.x + r.w * 0.9 : r.y + r.h * 0.9);
      let conBorde = 0;
      let total = 0;
      for (let p = desde; p < hasta; p += 2) {
        let maximo = 0;
        for (let d = -holgura; d <= holgura; d++) {
          const q = linea + d;
          if (horizontal) {
            if (q < 1 || q >= H - 1 || p < 0 || p >= W) continue;
            maximo = Math.max(maximo, Math.abs(g[(q + 1) * W + p] - g[(q - 1) * W + p]));
          } else {
            if (q < 1 || q >= W - 1 || p < 0 || p >= H) continue;
            maximo = Math.max(maximo, Math.abs(g[p * W + q + 1] - g[p * W + q - 1]));
          }
        }
        total++;
        if (maximo > UMBRAL_BORDE) conBorde++;
      }
      return total ? conBorde / total : 0;
    }

    // Nitidez (varianza del laplaciano) y movimiento respecto del cuadro anterior, dentro del marco
    nitidezYMovimiento(g) {
      const W = this.lienzo.width;
      const H = this.lienzo.height;
      const x0 = Math.max(1, Math.round(this.rect.x * this.escala) + 4);
      const y0 = Math.max(1, Math.round(this.rect.y * this.escala) + 4);
      const x1 = Math.min(W - 1, Math.round((this.rect.x + this.rect.w) * this.escala) - 4);
      const y1 = Math.min(H - 1, Math.round((this.rect.y + this.rect.h) * this.escala) - 4);
      let suma = 0, suma2 = 0, n = 0, dif = 0;
      for (let y = y0; y < y1; y += 2) {
        for (let x = x0; x < x1; x += 2) {
          const i = y * W + x;
          const lap = 4 * g[i] - g[i - 1] - g[i + 1] - g[i - W] - g[i + W];
          suma += lap; suma2 += lap * lap; n++;
          if (this.anterior) dif += Math.abs(g[i] - this.anterior[i]);
        }
      }
      const media = suma / n;
      return { nitidez: suma2 / n - media * media, movimiento: this.anterior ? dif / n : 999 };
    }

    estado(texto, color) {
      this.mensaje.textContent = texto;
      this.marco.style.borderColor = color;
    }

    async ciclo() {
      if (!this.activa) return;
      // El marco se recalcula si cambia el tamaño del video o de la pantalla (rotación, barra del navegador)
      const clave = [this.video.videoWidth, this.video.videoHeight, this.video.clientWidth, this.video.clientHeight].join('x');
      if (clave !== this.clave) { this.clave = clave; this.calcularMarco(); }

      const g = this.gris();
      const lados = ['arriba', 'abajo', 'izquierda', 'derecha'].map((l) => this.ladoConBorde(g, l))
        .filter((f) => f > FRACCION_BORDE).length;
      const { nitidez, movimiento } = this.nitidezYMovimiento(g);
      this.anterior = g;

      if (lados < LADOS_MINIMOS) {
        this.estables = 0;
        this.estado(lados === 1 ? 'Ajuste la cédula para que calce en el marco'
          : 'Acerque la cédula hasta que llene el marco', lados === 1 ? '#facc15' : 'rgba(255,255,255,0.85)');
      } else if (nitidez < UMBRAL_NITIDEZ) {
        this.estables = 0;
        this.estado('Borrosa: aleje un poco el teléfono o busque más luz', '#facc15');
      } else if (movimiento > UMBRAL_QUIETO) {
        this.estables = 0;
        this.estado('Mantenga quieto el teléfono…', '#facc15');
      } else if (++this.estables >= CUADROS_ESTABLES) {
        this.estado('Tomando la foto…', '#22c55e');
        if (!this.conRostro || await this.hayRostroEnFoto()) { this.capturar(); return; }
        this.estables = 0;
        this.estado('No se ve la foto de la cédula: muestre el lado del frente', '#facc15');
      } else {
        this.estado('Mantenga quieto el teléfono…', '#22c55e');
      }
      setTimeout(() => this.ciclo(), 60);
    }

    // Recorte horizontal del marco (con un pequeño margen) a resolución completa
    recorte(maximo = 1600) {
      const m = 0.04;
      const sx = Math.max(0, this.rect.x - this.rect.w * m);
      const sy = Math.max(0, this.rect.y - this.rect.h * m);
      const sw = Math.min(this.video.videoWidth - sx, this.rect.w * (1 + 2 * m));
      const sh = Math.min(this.video.videoHeight - sy, this.rect.h * (1 + 2 * m));
      const escala = Math.min(1, maximo / sw);
      const c = document.createElement('canvas');
      c.width = Math.round(sw * escala);
      c.height = Math.round(sh * escala);
      c.getContext('2d').drawImage(this.video, sx, sy, sw, sh, 0, 0, c.width, c.height);
      return c;
    }

    async hayRostroEnFoto() {
      try {
        const c = this.recorte(640);
        const cara = await faceapi.detectSingleFace(c, new faceapi.TinyFaceDetectorOptions({ inputSize: 416, scoreThreshold: 0.25 }));
        return !!cara && (cara.box.x + cara.box.width / 2) < c.width * 0.6;
      } catch (e) {
        return true; // si face-api falla en el teléfono, decide el servidor
      }
    }

    capturar() {
      if (!this.rect) this.calcularMarco();
      const c = this.recorte();
      this.detener();
      c.toBlob((blob) => this.alCapturar(blob, c.toDataURL('image/jpeg', 0.6)), 'image/jpeg', 0.92);
    }
  }

  window.CapturaCedula = CapturaCedula;
})();
