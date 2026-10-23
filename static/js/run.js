// RUN chileno: formato automático (12.345.678-K) mientras se escribe y validación del
// dígito verificador (módulo 11). Se aplica a todo <input data-run>.
// La validación definitiva la hace siempre el servidor (apps/core/run.py).
(function () {
  function limpiar(valor) {
    return valor.replace(/[^0-9kK]/g, '').toUpperCase().replace(/K(?=.)/g, '').slice(0, 9);
  }

  function formatear(valor) {
    const limpio = limpiar(valor);
    if (limpio.length < 2) return limpio;
    const cuerpo = limpio.slice(0, -1);
    const dv = limpio.slice(-1);
    return cuerpo.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + '-' + dv;
  }

  function calcularDv(cuerpo) {
    let suma = 0;
    let factor = 2;
    for (let i = cuerpo.length - 1; i >= 0; i--) {
      suma += parseInt(cuerpo[i], 10) * factor;
      factor = factor === 7 ? 2 : factor + 1;
    }
    const resto = 11 - (suma % 11);
    return resto === 11 ? '0' : resto === 10 ? 'K' : String(resto);
  }

  function esValido(valor) {
    const limpio = limpiar(valor);
    if (!/^\d{7,8}[0-9K]$/.test(limpio)) return false;
    return calcularDv(limpio.slice(0, -1)) === limpio.slice(-1);
  }

  function preparar(campo) {
    campo.setAttribute('maxlength', '12');
    campo.setAttribute('autocomplete', 'off');
    const aviso = document.createElement('p');
    aviso.className = 'text-xs mt-1';
    campo.insertAdjacentElement('afterend', aviso);

    function revisar() {
      campo.value = formatear(campo.value);
      const completo = limpiar(campo.value).length >= 8;
      if (!campo.value) {
        aviso.textContent = '';
      } else if (esValido(campo.value)) {
        aviso.textContent = '✓ RUN válido';
        aviso.className = 'text-xs mt-1 text-green-700';
      } else if (completo) {
        aviso.textContent = '✗ El dígito verificador no corresponde';
        aviso.className = 'text-xs mt-1 text-red-700';
      } else {
        aviso.textContent = '';
      }
      campo.setCustomValidity(campo.value && !esValido(campo.value) ? 'RUN inválido' : '');
    }

    campo.addEventListener('input', revisar);
    if (campo.value) revisar();
  }

  window.Run = { formatear, esValido };
  document.querySelectorAll('input[data-run]').forEach(preparar);
})();
